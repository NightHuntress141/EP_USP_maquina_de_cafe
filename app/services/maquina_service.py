"""Estado operacional compartilhado pelas operações do cliente e do operador."""

from __future__ import annotations

from datetime import UTC, datetime

from app.core.exceptions import PersistenciaError
from app.core.modelos import EstadoMaquina, normalizar_utc
from app.repositories.operador_repository import OperadorRepository, transacao
from app.services.maquina_state import obter_estado_maquina


def concluir_preparo_na_transacao(
    repositorio: OperadorRepository, agora: datetime | None = None
) -> bool:
    """Conclui um preparo vencido dentro de uma transação de escrita aberta.

    Returns:
        ``True`` se um preparo vencido foi concluído; ``False`` caso contrário.

    Raises:
        PersistenciaError: Se a data persistida do preparo ultrapassar os limites UTC.
    """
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
    """Reconcilia um preparo vencido antes de avaliar uma nova operação.

    A conclusão é persistida mesmo quando a nova operação for recusada.
    """
    with transacao() as repositorio:
        concluir_preparo_na_transacao(repositorio)


def exigir_maquina_pronta(estado: EstadoMaquina) -> None:
    """Aplica os erros públicos dos estados que bloqueiam a operação."""
    obter_estado_maquina(estado).exigir_pronta()


__all__ = [
    "concluir_preparo_na_transacao",
    "concluir_preparo_vencido",
    "exigir_maquina_pronta",
]
