"""Reconciliação de preparos vencidos compartilhada entre cliente e operador."""

from __future__ import annotations

from datetime import UTC, datetime

from app.core.exceptions import PersistenciaError
from app.core.modelos import EstadoMaquina, normalizar_utc
from app.repositories.operador_repository import UnitOfWork, transacao
from app.services.maquina_state import obter_estado_maquina


def concluir_preparo_na_transacao(repositorio: UnitOfWork, agora: datetime | None = None) -> bool:
    """Conclui um preparo vencido dentro de uma transação de escrita aberta."""
    maquina = repositorio.maquina.obter_maquina()
    if maquina.estado != EstadoMaquina.PREPARANDO:
        return False
    preparo = repositorio.pedidos.obter_preparo_atual()
    if preparo is None:
        return False
    pedido_id, termino = preparo
    try:
        termino_utc = normalizar_utc(termino)
    except ValueError as exc:
        raise PersistenciaError("Previsão de término inválida encontrada no banco.") from exc
    instante = datetime.now(UTC) if agora is None else agora
    if termino_utc <= instante:
        proximo_estado, contador = obter_estado_maquina(maquina.estado).ao_concluir_preparo(
            maquina.preparos_desde_limpeza
        )
        repositorio.pedidos.registrar_conclusao(pedido_id, contador, proximo_estado)
        return True
    return False


def concluir_preparo_vencido() -> None:
    """Persiste a conclusão de um preparo vencido antes da próxima operação."""
    with transacao() as repositorio:
        concluir_preparo_na_transacao(repositorio)


__all__ = ["concluir_preparo_na_transacao", "concluir_preparo_vencido"]
