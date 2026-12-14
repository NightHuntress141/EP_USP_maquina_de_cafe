"""Conversores seguros entre tipos SQLite e tipos de domínio."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal, InvalidOperation

from app.core.exceptions import PersistenciaError
from app.core.modelos import normalizar_utc


def converter_data(valor: object) -> datetime:
    """Converte um timestamp persistido em ``datetime``, preservando o fuso existente.

    Args:
        valor: Texto ISO 8601/UTC ou ``datetime`` devolvido pelo driver.

    Returns:
        Data/hora correspondente.

    Raises:
        PersistenciaError: Se o valor não for uma data reconhecível.
    """
    if isinstance(valor, datetime):
        return valor
    try:
        return datetime.fromisoformat(str(valor))
    except ValueError as exc:
        raise PersistenciaError("Data inválida encontrada no banco.") from exc


def normalizar_data_persistida(valor: datetime) -> datetime:
    """Converte uma data persistida para UTC, traduzindo overflow para erro de persistência.

    Args:
        valor: Data/hora lida do banco.

    Returns:
        Data/hora com fuso UTC.

    Raises:
        PersistenciaError: Se a data ultrapassar os limites suportados em UTC.
    """
    try:
        return normalizar_utc(valor)
    except ValueError as exc:
        raise PersistenciaError("Data fora dos limites encontrada no banco.") from exc


def converter_decimal(valor: object) -> Decimal:
    """Converte um valor numérico persistido para ``Decimal`` sem usar float binário.

    Args:
        valor: Valor lido de coluna numérica/monetária do SQLite.

    Returns:
        Valor decimal exato.

    Raises:
        PersistenciaError: Se o valor persistido for nulo, não finito ou inválido.
    """
    if valor is None or isinstance(valor, bool):
        raise PersistenciaError("Valor monetário inválido encontrado no banco.")
    try:
        decimal = Decimal(str(valor))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise PersistenciaError("Valor monetário inválido encontrado no banco.") from exc
    if not decimal.is_finite():
        raise PersistenciaError("Valor monetário inválido encontrado no banco.")
    return decimal


__all__ = ["converter_data", "converter_decimal", "normalizar_data_persistida"]
