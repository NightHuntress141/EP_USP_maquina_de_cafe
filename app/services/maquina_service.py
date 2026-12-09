"""Estado operacional compartilhado pelas operações do cliente."""

from datetime import UTC, datetime

from app.core.exceptions import MaquinaIndisponivelError, MaquinaOcupadaError
from app.core.modelos import EstadoMaquina, normalizar_utc
from app.repositories.operador_repository import transacao


def concluir_preparo_vencido() -> None:
    """Reconcilia um preparo vencido antes de avaliar uma nova operação.

    A conclusão é persistida mesmo quando a nova operação for recusada.
    """
    with transacao() as repositorio:
        maquina = repositorio.obter_maquina()
        if maquina.estado != EstadoMaquina.PREPARANDO:
            return
        preparo = repositorio.obter_preparo_atual()
        if preparo is None:
            return
        pedido_id, termino = preparo
        if normalizar_utc(termino) <= datetime.now(UTC):
            contador = maquina.preparos_desde_limpeza + 1
            estado = EstadoMaquina.AGUARDANDO_LIMPEZA if contador >= 30 else EstadoMaquina.PRONTA
            repositorio.registrar_conclusao(pedido_id, contador, estado)


def exigir_maquina_pronta(estado: EstadoMaquina) -> None:
    """Aplica os erros públicos dos estados que bloqueiam a operação."""
    if estado == EstadoMaquina.PREPARANDO:
        raise MaquinaOcupadaError("A máquina está preparando outra bebida.")
    if estado != EstadoMaquina.PRONTA:
        raise MaquinaIndisponivelError("A máquina está em manutenção ou aguardando limpeza.")
