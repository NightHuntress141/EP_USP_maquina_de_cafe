"""Serviço de crédito e devolução de troco (RN01 e RN06)."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation
from typing import Any

from app.core.exceptions import OperacaoInvalidaError
from app.repositories.operador_repository import transacao
from app.schemas.credito import VALORES_CREDITO_ACEITOS
from app.services.maquina_service import concluir_preparo_vencido, exigir_maquina_pronta

LIMITE_CREDITO_MAXIMO = Decimal("50.00")


def _para_valor_credito(valor: object) -> Decimal:
    """Valida e converte o valor informado para uma denominação aceita pela RN01."""
    if isinstance(valor, bool):
        raise OperacaoInvalidaError("Valor de crédito não aceito.")
    try:
        decimal = valor if isinstance(valor, Decimal) else Decimal(str(valor))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise OperacaoInvalidaError("Valor de crédito não aceito.") from exc
    if not decimal.is_finite() or decimal not in VALORES_CREDITO_ACEITOS:
        raise OperacaoInvalidaError("Valor de crédito não aceito.")
    return decimal


def adicionar_credito(valor: Decimal) -> float:
    """Registra a inserção e devolve o saldo acumulado (RN01)."""
    valor_decimal = _para_valor_credito(valor)
    concluir_preparo_vencido()
    with transacao() as repositorio:
        exigir_maquina_pronta(repositorio.maquina.obter_maquina().estado)
        saldo = repositorio.maquina.obter_credito() + valor_decimal
        if saldo > LIMITE_CREDITO_MAXIMO:
            raise OperacaoInvalidaError("O crédito acumulado não pode ultrapassar R$ 50,00.")
        repositorio.maquina.atualizar_credito(saldo)
        repositorio.maquina.registrar_movimento_credito("INSERCAO", valor_decimal)
        return float(saldo)


def devolver_troco() -> dict[str, Any]:
    """Devolve todo o crédito restante e zera o saldo (RN06).

    Returns:
        Dicionário no formato aceito por
        :class:`app.schemas.credito.TrocoResponse`, com as chaves
        ``valor_devolvido`` e ``credito``.
    """
    with transacao() as repositorio:
        credito = repositorio.maquina.obter_credito()
        if credito > 0:
            repositorio.maquina.atualizar_credito(Decimal("0"))
            repositorio.maquina.registrar_movimento_credito("TROCO", credito)
    return {"valor_devolvido": float(credito), "credito": 0.0}


__all__ = ["LIMITE_CREDITO_MAXIMO", "adicionar_credito", "devolver_troco"]
