"""Contrato do serviço de estado da máquina.

A implementação real das regras de negócio é de responsabilidade dos demais
integrantes. Este módulo define apenas a interface consumida pela API.
"""

from __future__ import annotations

from typing import Any

from app.repositories.operador_repository import transacao_leitura
from app.services.maquina_service import concluir_preparo_vencido

def obter_status() -> dict[str, Any]:
    """Retorna o estado operacional atual da máquina e o crédito acumulado.

    Returns:
        Dicionário no formato aceito por
        :class:`app.schemas.status.StatusResponse`, com as chaves ``estado`` e
        ``credito``.
    """
    concluir_preparo_vencido()
    with transacao_leitura() as repositorio:
        estado = repositorio.obter_maquina().estado
        credito = repositorio.obter_credito()
    return {"estado": estado, "credito": float(credito)}

__all__ = ["obter_status"]
