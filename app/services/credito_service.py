"""Inserção de crédito e contrato de devolução de troco."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from app.core.exceptions import OperacaoInvalidaError
from app.repositories.operador_repository import transacao
from app.schemas.credito import VALORES_CREDITO_ACEITOS
from app.services.maquina_service import concluir_preparo_vencido, exigir_maquina_pronta


def adicionar_credito(valor: Decimal) -> float:
    """Registra a inserção e devolve o saldo acumulado (RN01)."""
    if not valor.is_finite() or valor not in VALORES_CREDITO_ACEITOS:
        raise OperacaoInvalidaError("Valor de crédito não aceito.")
    concluir_preparo_vencido()
    with transacao() as repositorio:
        exigir_maquina_pronta(repositorio.obter_maquina().estado)
        saldo = repositorio.obter_credito() + valor
        if saldo > 50:
            raise OperacaoInvalidaError("O crédito acumulado não pode ultrapassar R$ 50,00.")
        repositorio.atualizar_credito(saldo)
        repositorio.registrar_movimento_credito("INSERCAO", valor)
        return float(saldo)


def devolver_troco() -> dict[str, Any]:
    """Devolve todo o crédito restante e zera o saldo.

    Regras envolvidas:
        RN06 – a devolução zera o crédito acumulado.

    Returns:
        Dicionário no formato aceito por
        :class:`app.schemas.credito.TrocoResponse`, com as chaves
        ``valor_devolvido`` e ``credito``.
    """
    with transacao() as repositorio:
        credito = repositorio.obter_credito()
        if credito > 0:
            repositorio.atualizar_credito(Decimal("0"))
            repositorio.registrar_movimento_credito("TROCO", credito)
    return {"valor_devolvido": float(credito), "credito": 0.0}

__all__ = ["adicionar_credito", "devolver_troco"]
