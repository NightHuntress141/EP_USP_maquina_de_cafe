"""Serviço de relatórios: consolidação de vendas concluídas (RN12)."""

from __future__ import annotations

from datetime import datetime

from app.core.exceptions import OperacaoInvalidaError, PersistenciaError
from app.core.modelos import (
    PedidoConcluido,
    ResultadoRelatorio,
    VendaPorBebida,
    normalizar_utc,
)
from app.core.valores import para_centavos
from app.repositories.operador_repository import transacao_leitura


def validar_periodo(inicio: datetime, fim: datetime) -> tuple[datetime, datetime]:
    """Normaliza ``inicio`` e ``fim`` para UTC e valida a ordem do intervalo.

    Datas sem fuso são interpretadas como UTC, permitindo intervalos que
    misturam datas com e sem fuso. Limites que causam overflow ao converter
    para UTC são rejeitados como erro de entrada (HTTP 400).
    """
    if not isinstance(inicio, datetime) or not isinstance(fim, datetime):
        raise OperacaoInvalidaError("O período deve ser informado com datas válidas.")
    try:
        inicio_utc = normalizar_utc(inicio)
        fim_utc = normalizar_utc(fim)
    except ValueError as exc:
        raise OperacaoInvalidaError(str(exc)) from exc
    if inicio_utc > fim_utc:
        raise OperacaoInvalidaError("O início do período deve ser anterior ou igual ao fim.")
    return inicio_utc, fim_utc


def gerar_relatorio(inicio: datetime, fim: datetime) -> ResultadoRelatorio:
    """Gera o relatório consolidado de vendas do período (RN12).

    Regras envolvidas:
        RN12 – considera somente pedidos ``CONCLUIDO``, com ``inicio`` e ``fim``
        inclusivos, agrupa pela identidade da bebida e usa ``preco_cobrado``
        (preço histórico) em vez do preço atual do produto.

    Decisões de contrato:
        - O instante da venda é ``pedido.criado_em`` porque o schema não possui
          ``finalizado_em``.
        - Datas sem fuso são interpretadas como UTC e todas as comparações são
          feitas em UTC. Os campos ``inicio`` e ``fim`` devolvidos preservam os
          valores recebidos.
        - Os valores são acumulados em centavos inteiros, a partir de Decimal,
          em vez de ``SUM`` de floats.
    """
    inicio_utc, fim_utc = validar_periodo(inicio, fim)

    total_centavos = 0
    total_pedidos = 0
    grupos: dict[int, dict[str, int | str]] = {}
    with transacao_leitura() as repositorio:
        for pedido in repositorio.pedidos.iterar_pedidos_concluidos_no_periodo(inicio_utc, fim_utc):
            centavos = _centavos_historicos(pedido)
            total_centavos += centavos
            total_pedidos += 1
            grupo = grupos.setdefault(
                pedido.produto_id, {"nome": pedido.nome, "quantidade": 0, "centavos": 0}
            )
            grupo["quantidade"] = int(grupo["quantidade"]) + 1
            grupo["centavos"] = int(grupo["centavos"]) + centavos

    por_bebida: list[VendaPorBebida] = [
        {
            "produto_id": produto_id,
            "nome": str(grupo["nome"]),
            "quantidade": int(grupo["quantidade"]),
            "faturamento": int(grupo["centavos"]) / 100,
        }
        for produto_id, grupo in sorted(grupos.items())
    ]
    return {
        "inicio": inicio,
        "fim": fim,
        "total_pedidos": total_pedidos,
        "faturamento_total": total_centavos / 100,
        "por_bebida": por_bebida,
    }


def _centavos_historicos(pedido: PedidoConcluido) -> int:
    """Converte o preço histórico em centavos exatos."""
    try:
        return para_centavos(pedido.preco_cobrado)
    except ValueError as exc:
        raise PersistenciaError("Valor histórico inválido encontrado no banco.") from exc


__all__ = ["gerar_relatorio", "validar_periodo"]
