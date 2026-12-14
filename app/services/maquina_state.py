"""Implementação do padrão de projeto State para o ciclo operacional da máquina.

Cada estado concreto encapsula as permissões de operação e as transições
válidas descritas nas regras de negócio (RN01–RN09).
"""

from __future__ import annotations

from abc import ABC

from app.core.exceptions import (
    EstadoInvalidoError,
    MaquinaIndisponivelError,
    MaquinaOcupadaError,
)
from app.core.modelos import EstadoMaquina

LIMITE_PREPAROS_LIMPEZA = 30
"""Quantidade máxima de preparos concluídos antes da limpeza obrigatória (RN07)."""


class MaquinaState(ABC):
    """Contrato base dos estados operacionais da máquina."""

    estado: EstadoMaquina

    def exigir_pronta(self) -> None:
        """Garante que a máquina pode aceitar crédito ou novos pedidos."""
        raise MaquinaIndisponivelError("A máquina está em manutenção ou aguardando limpeza.")

    def ao_iniciar_preparo(self) -> EstadoMaquina:
        """Retorna o estado resultante ao iniciar um preparo (RN04)."""
        self.exigir_pronta()
        return EstadoMaquina.PREPARANDO

    def ao_concluir_preparo(self, preparos_desde_limpeza: int) -> tuple[EstadoMaquina, int]:
        """Calcula o próximo estado e contador após concluir um preparo (RN04/RN07)."""
        raise EstadoInvalidoError("A máquina não está preparando uma bebida.")

    def ao_cancelar_preparo(self) -> EstadoMaquina:
        """Retorna o estado resultante ao cancelar o preparo atual (RN05)."""
        raise EstadoInvalidoError("Não há preparo ativo para cancelar.")

    def ao_entrar_manutencao(self) -> EstadoMaquina:
        """Valida e devolve o estado após entrar em manutenção (RN08)."""
        raise EstadoInvalidoError("A máquina não pode entrar em manutenção agora.")

    def ao_sair_manutencao(self, preparos_desde_limpeza: int) -> EstadoMaquina:
        """Valida e devolve o estado ao sair da manutenção (RN08)."""
        raise EstadoInvalidoError("A máquina não está em manutenção.")

    def exigir_manutencao_para_limpeza(self) -> None:
        """Valida se a limpeza pode ser registrada no estado atual (RN07)."""
        raise EstadoInvalidoError("A limpeza exige a máquina em manutenção.")

    def exigir_manutencao_para_reabastecer(self) -> None:
        """Valida se o reabastecimento pode ocorrer no estado atual (RN09)."""
        raise EstadoInvalidoError("O reabastecimento exige a máquina em manutenção.")


class ProntaState(MaquinaState):
    """Estado PRONTA: aceita crédito, pedidos e entrada em manutenção."""

    estado = EstadoMaquina.PRONTA

    def exigir_pronta(self) -> None:
        """Máquina pronta aceita operações do cliente sem bloqueio."""

    def ao_entrar_manutencao(self) -> EstadoMaquina:
        """Permite transição PRONTA -> MANUTENCAO (RN08)."""
        return EstadoMaquina.MANUTENCAO


class PreparandoState(MaquinaState):
    """Estado PREPARANDO: bloqueia novos pedidos/crédito e permite conclusão ou cancelamento."""

    estado = EstadoMaquina.PREPARANDO

    def exigir_pronta(self) -> None:
        """Recusa novas operações de preparo ou crédito com HTTP 409."""
        raise MaquinaOcupadaError("A máquina está preparando outra bebida.")

    def ao_concluir_preparo(self, preparos_desde_limpeza: int) -> tuple[EstadoMaquina, int]:
        """Incrementa o contador e exige limpeza ao atingir 30 preparos (RN04/RN07)."""
        novo_contador = preparos_desde_limpeza + 1
        proximo = (
            EstadoMaquina.AGUARDANDO_LIMPEZA
            if novo_contador >= LIMITE_PREPAROS_LIMPEZA
            else EstadoMaquina.PRONTA
        )
        return proximo, novo_contador

    def ao_cancelar_preparo(self) -> EstadoMaquina:
        """Retorna a máquina a PRONTA quando o pedido em preparo é cancelado (RN05)."""
        return EstadoMaquina.PRONTA


class AguardandoLimpezaState(MaquinaState):
    """Estado AGUARDANDO_LIMPEZA: bloqueia cliente e permite entrada em manutenção."""

    estado = EstadoMaquina.AGUARDANDO_LIMPEZA

    def ao_entrar_manutencao(self) -> EstadoMaquina:
        """Permite transição AGUARDANDO_LIMPEZA -> MANUTENCAO (RN08)."""
        return EstadoMaquina.MANUTENCAO


class ManutencaoState(MaquinaState):
    """Estado MANUTENCAO: permite limpeza, reabastecimento e saída controlada."""

    estado = EstadoMaquina.MANUTENCAO

    def ao_sair_manutencao(self, preparos_desde_limpeza: int) -> EstadoMaquina:
        """Retorna a AGUARDANDO_LIMPEZA se houver limpeza pendente, senão PRONTA (RN08)."""
        return (
            EstadoMaquina.AGUARDANDO_LIMPEZA
            if preparos_desde_limpeza >= LIMITE_PREPAROS_LIMPEZA
            else EstadoMaquina.PRONTA
        )

    def exigir_manutencao_para_limpeza(self) -> None:
        """Limpeza permitida em manutenção (RN07)."""

    def exigir_manutencao_para_reabastecer(self) -> None:
        """Reabastecimento permitido em manutenção (RN09)."""


_ESTADOS_MAQUINA: dict[EstadoMaquina, MaquinaState] = {
    EstadoMaquina.PRONTA: ProntaState(),
    EstadoMaquina.PREPARANDO: PreparandoState(),
    EstadoMaquina.AGUARDANDO_LIMPEZA: AguardandoLimpezaState(),
    EstadoMaquina.MANUTENCAO: ManutencaoState(),
}


def obter_estado_maquina(estado: EstadoMaquina) -> MaquinaState:
    """Resolve o objeto de estado concreto correspondente ao enum persistido.

    Args:
        estado: Estado operacional lido do banco.

    Returns:
        Instância de :class:`MaquinaState` com as regras daquele estado.
    """
    return _ESTADOS_MAQUINA[estado]


__all__ = [
    "LIMITE_PREPAROS_LIMPEZA",
    "AguardandoLimpezaState",
    "ManutencaoState",
    "MaquinaState",
    "PreparandoState",
    "ProntaState",
    "obter_estado_maquina",
]
