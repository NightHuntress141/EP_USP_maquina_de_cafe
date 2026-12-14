"""Criação de pedidos e contratos de consulta e cancelamento."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

from app.core.exceptions import (
    BebidaNaoEncontradaError,
    CreditoInsuficienteError,
    EstoqueInsuficienteError,
    OperacaoInvalidaError,
)
from app.core.modelos import EstadoMaquina
from app.repositories.operador_repository import transacao
from app.schemas.pedido import StatusPedido
from app.core.exceptions import PedidoNaoEncontradoError
from app.core.valores import validar_id
from app.repositories.operador_repository import transacao_leitura
from app.services.maquina_service import concluir_preparo_vencido, exigir_maquina_pronta



def criar_pedido(produto_id: int | str, acucar: int) -> dict[str, Any]:
    """Valida o pedido e persiste preparo, cobrança e consumo juntos (RN02–RN04)."""
    if type(acucar) is not int or not 0 <= acucar <= 3:
        raise OperacaoInvalidaError("Açúcar deve estar entre 0 e 3.")
    concluir_preparo_vencido()
    with transacao() as repositorio:
        exigir_maquina_pronta(repositorio.obter_maquina().estado)
        produto = repositorio.obter_produto(produto_id)
        if produto is None:
            raise BebidaNaoEncontradaError("Bebida não encontrada no cardápio.")

        preco = Decimal(str(produto["preco"]))
        saldo = repositorio.obter_credito() - preco
        if saldo < 0:
            raise CreditoInsuficienteError("Crédito não cobre o preço da bebida.")
        if not produto["disponivel"]:
            raise EstoqueInsuficienteError("Estoque insuficiente para a receita da bebida.")

        receita = repositorio.obter_receita(produto["id"])
        consumos = {ingrediente: (atual, quantidade) for ingrediente, atual, quantidade in receita}
        if acucar:
            reservatorio = repositorio.obter_ingrediente("ACUCAR")
            if reservatorio is None:
                raise EstoqueInsuficienteError("Reservatório de açúcar indisponível.")
            _, quantidade_base = consumos.get(reservatorio.id, (0, 0))
            quantidade = quantidade_base + acucar * 5
            if reservatorio.quantidade_atual < quantidade:
                raise EstoqueInsuficienteError("Estoque insuficiente de açúcar.")
            consumos[reservatorio.id] = (reservatorio.quantidade_atual, quantidade)

        agora = datetime.now(UTC)
        termino = agora + timedelta(seconds=produto["tempo_preparo"])
        pedido_id = repositorio.registrar_pedido(produto["id"], acucar, preco, agora, termino)
        for ingrediente_id, (atual, quantidade) in consumos.items():
            repositorio.atualizar_estoque(ingrediente_id, atual - quantidade)
        repositorio.atualizar_credito(saldo)
        repositorio.registrar_movimento_credito("DEBITO_PEDIDO", preco, pedido_id)
        repositorio.atualizar_estado(EstadoMaquina.PREPARANDO)
        return {
            "id": pedido_id,
            "produto": produto["nome"],
            "acucar": acucar,
            "status": StatusPedido.EM_PREPARO,
            "preco": produto["preco"],
            "credito_restante": float(saldo),
            "previsao_termino": termino,
        }


def consultar_pedido(pedido_id: int) -> dict[str, Any]:
    """Consulta um pedido e calcula seu status atual.

    Regras envolvidas:
        RN04 – o status é calculado no momento da consulta (sem timer):
        EM_PREPARO até o horário previsto de término, depois CONCLUIDO.

    Args:
        pedido_id: Identificador do pedido.

    Returns:
        Dicionário no formato aceito por
        :class:`app.schemas.pedido.PedidoResponse`.
    """
    validar_id(pedido_id)
    concluir_preparo_vencido()
    with transacao_leitura() as repositorio:
        pedido = repositorio.obter_pedido(pedido_id)
        if pedido is None:
            raise PedidoNaoEncontradoError("Pedido não encontrado.")
        credito = repositorio.obter_credito()
    status = StatusPedido(pedido["status"])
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
    """Cancela um pedido que esteja EM_PREPARO.

    Regras envolvidas:
        RN05 – permitido apenas com o pedido EM_PREPARO; o valor é devolvido ao
        crédito, os ingredientes já consumidos não retornam ao estoque e a
        máquina volta a PRONTA.

    Args:
        pedido_id: Identificador do pedido.

    Returns:
        Dicionário no formato aceito por
        :class:`app.schemas.pedido.PedidoResponse`, com status CANCELADO.

    Raises:
        PedidoNaoEncontradoError: Se o pedido não existir.
        PedidoNaoCancelavelError: Se o pedido não estiver EM_PREPARO.
        NotImplementedError: Enquanto a regra de negócio não for implementada.
    """
    raise NotImplementedError("pedido_service.cancelar_pedido ainda não foi implementado.")


__all__ = ["cancelar_pedido", "consultar_pedido", "criar_pedido"]
