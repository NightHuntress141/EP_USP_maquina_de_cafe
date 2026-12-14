"""Serviço de pedidos: criação, consulta e cancelamento (RN02–RN05)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from app.core.exceptions import (
    BebidaNaoEncontradaError,
    CreditoInsuficienteError,
    EstoqueInsuficienteError,
    OperacaoInvalidaError,
    PedidoNaoCancelavelError,
    PedidoNaoEncontradoError,
    PersistenciaError,
)
from app.core.valores import validar_id
from app.repositories.operador_repository import transacao, transacao_leitura
from app.schemas.pedido import StatusPedido
from app.services.maquina_service import (
    concluir_preparo_na_transacao,
    concluir_preparo_vencido,
)
from app.services.maquina_state import obter_estado_maquina


def _validar_id_pedido(pedido_id: int) -> None:
    """Valida o identificador do pedido e converte erro de faixa para ``OperacaoInvalidaError``."""
    try:
        validar_id(pedido_id)
    except ValueError as exc:
        raise OperacaoInvalidaError(str(exc)) from exc


def _validar_identificador_produto(produto_id: int | str) -> int | str:
    """Valida e normaliza o identificador de bebida (ID positivo ou nome não vazio)."""
    if isinstance(produto_id, bool):
        raise OperacaoInvalidaError("Identificador do produto inválido.")
    if isinstance(produto_id, int):
        try:
            validar_id(produto_id)
        except ValueError as exc:
            raise OperacaoInvalidaError(str(exc)) from exc
        return produto_id
    if isinstance(produto_id, str):
        nome = produto_id.strip()
        if not nome or len(nome) > 50:
            raise OperacaoInvalidaError("Nome do produto inválido.")
        return nome
    raise OperacaoInvalidaError("Identificador do produto inválido.")


def _calcular_consumos_pedido(
    repositorio: Any, produto_id: int, acucar: int
) -> dict[int, tuple[int, int]]:
    """Monta o mapa de consumo por ingrediente, incluindo as porções extras de açúcar."""
    receita = repositorio.produtos.obter_receita(produto_id)
    consumos = {ingrediente: (atual, quantidade) for ingrediente, atual, quantidade in receita}
    if acucar:
        reservatorio = repositorio.estoque.obter_ingrediente("ACUCAR")
        if reservatorio is None:
            raise EstoqueInsuficienteError("Reservatório de açúcar indisponível.")
        _, quantidade_base = consumos.get(reservatorio.id, (0, 0))
        quantidade = quantidade_base + acucar * 5
        if reservatorio.quantidade_atual < quantidade:
            raise EstoqueInsuficienteError("Estoque insuficiente de açúcar.")
        consumos[reservatorio.id] = (reservatorio.quantidade_atual, quantidade)
    return consumos


def criar_pedido(produto_id: int | str, acucar: int) -> dict[str, Any]:
    """Valida o pedido e persiste preparo, cobrança e consumo juntos (RN02–RN04)."""
    if type(acucar) is not int or not 0 <= acucar <= 3:
        raise OperacaoInvalidaError("Açúcar deve estar entre 0 e 3.")
    identificador = _validar_identificador_produto(produto_id)

    concluir_preparo_vencido()
    with transacao() as repositorio:
        maquina = repositorio.maquina.obter_maquina()
        novo_estado = obter_estado_maquina(maquina.estado).ao_iniciar_preparo()
        produto = repositorio.produtos.obter_produto(identificador)
        if produto is None:
            raise BebidaNaoEncontradaError("Bebida não encontrada no cardápio.")

        preco_centavos = repositorio.produtos.obter_preco_centavos(produto["id"])
        if preco_centavos is None:
            raise BebidaNaoEncontradaError("Bebida não encontrada no cardápio.")
        preco = Decimal(preco_centavos) / Decimal(100)
        saldo = repositorio.maquina.obter_credito() - preco
        if saldo < 0:
            raise CreditoInsuficienteError("Crédito não cobre o preço da bebida.")
        if not produto["disponivel"]:
            raise EstoqueInsuficienteError("Estoque insuficiente para a receita da bebida.")

        consumos = _calcular_consumos_pedido(repositorio, produto["id"], acucar)
        agora = datetime.now(UTC)
        termino = agora + timedelta(seconds=produto["tempo_preparo"])
        pedido_id = repositorio.pedidos.registrar_pedido(
            produto["id"], acucar, preco, agora, termino
        )
        for ingrediente_id, (atual, quantidade) in consumos.items():
            repositorio.estoque.atualizar_estoque(ingrediente_id, atual - quantidade)
        repositorio.maquina.atualizar_credito(saldo)
        repositorio.maquina.registrar_movimento_credito("DEBITO_PEDIDO", preco, pedido_id)
        repositorio.maquina.atualizar_estado(novo_estado)
        return {
            "id": pedido_id,
            "produto": produto["nome"],
            "acucar": acucar,
            "status": StatusPedido.EM_PREPARO,
            "preco": float(preco),
            "credito_restante": float(saldo),
            "previsao_termino": termino,
        }


def consultar_pedido(pedido_id: int) -> dict[str, Any]:
    """Consulta um pedido e calcula seu status atual (RN04).

    Args:
        pedido_id: Identificador do pedido.

    Returns:
        Dicionário no formato aceito por
        :class:`app.schemas.pedido.PedidoResponse`.

    Raises:
        OperacaoInvalidaError: Se ``pedido_id`` for inválido.
        PedidoNaoEncontradoError: Se o pedido não existir.
    """
    _validar_id_pedido(pedido_id)
    concluir_preparo_vencido()
    with transacao_leitura() as repositorio:
        pedido = repositorio.pedidos.obter_pedido(pedido_id)
        if pedido is None:
            raise PedidoNaoEncontradoError("Pedido não encontrado.")
        credito = repositorio.maquina.obter_credito()
    try:
        status = StatusPedido(pedido["status"])
    except ValueError as exc:
        raise PersistenciaError("Status de pedido inválido encontrado no banco.") from exc
    return {
        "id": pedido["id"],
        "produto": pedido["produto"],
        "acucar": pedido["acucar"],
        "status": status,
        "preco": float(pedido["preco_cobrado"]),
        "credito_restante": float(credito),
        "previsao_termino": (
            None if status is StatusPedido.CANCELADO else pedido["previsao_termino"]
        ),
    }


def cancelar_pedido(pedido_id: int) -> dict[str, Any]:
    """Cancela um pedido que esteja EM_PREPARO (RN05).

    O valor cobrado é devolvido ao crédito acumulado, o movimento de estorno é
    auditado, os ingredientes já consumidos permanecem descontados e a máquina
    retorna a ``PRONTA``. Se o prazo de preparo já tiver expirado, conclui o
    preparo antes de recusar o cancelamento.

    Args:
        pedido_id: Identificador do pedido.

    Returns:
        Dicionário no formato aceito por
        :class:`app.schemas.pedido.PedidoResponse`, com status ``CANCELADO``.

    Raises:
        OperacaoInvalidaError: Se ``pedido_id`` for inválido.
        PedidoNaoEncontradoError: Se o pedido não existir.
        PedidoNaoCancelavelError: Se o pedido não estiver ``EM_PREPARO``.
    """
    _validar_id_pedido(pedido_id)
    concluir_preparo_vencido()

    expirado_no_ato = False
    with transacao() as repositorio:
        pedido = repositorio.pedidos.obter_pedido(pedido_id)
        if pedido is None:
            raise PedidoNaoEncontradoError("Pedido não encontrado.")
        if pedido["status"] != StatusPedido.EM_PREPARO.value:
            raise PedidoNaoCancelavelError("Apenas pedidos em preparo podem ser cancelados.")

        agora = datetime.now(UTC)
        if pedido["previsao_termino"] <= agora:
            concluir_preparo_na_transacao(repositorio, agora)
            expirado_no_ato = True
        else:
            maquina = repositorio.maquina.obter_maquina()
            novo_estado = obter_estado_maquina(maquina.estado).ao_cancelar_preparo()
            novo_credito = repositorio.maquina.obter_credito() + pedido["preco_cobrado"]
            repositorio.pedidos.registrar_cancelamento(pedido_id)
            repositorio.maquina.atualizar_credito(novo_credito)
            repositorio.maquina.atualizar_estado(novo_estado)
            repositorio.maquina.registrar_movimento_credito(
                "ESTORNO_CANCELAMENTO", pedido["preco_cobrado"], pedido_id
            )
            resultado = {
                "id": pedido["id"],
                "produto": pedido["produto"],
                "acucar": pedido["acucar"],
                "status": StatusPedido.CANCELADO,
                "preco": float(pedido["preco_cobrado"]),
                "credito_restante": float(novo_credito),
                "previsao_termino": None,
            }

    if expirado_no_ato:
        raise PedidoNaoCancelavelError("Apenas pedidos em preparo podem ser cancelados.")
    return resultado


__all__ = ["cancelar_pedido", "consultar_pedido", "criar_pedido"]
