"""Repositório de estado, crédito e limpeza da máquina (RN01, RN06, RN07, RN08)."""

from __future__ import annotations

import sqlite3
from decimal import Decimal

from app.core.exceptions import BancoIndisponivelError, PersistenciaError
from app.core.modelos import EstadoMaquina, Maquina
from app.repositories.conversores import converter_decimal


class MaquinaRepository:
    """Operações SQLite sobre as tabelas ``maquina``, ``movimento_credito`` e ``limpeza``."""

    def __init__(self, conexao: sqlite3.Connection) -> None:
        """Recebe a conexão da unidade de trabalho corrente."""
        self._conexao = conexao

    def obter_maquina(self) -> Maquina:
        """Consulta o estado e contador da máquina única.

        Returns:
            Estado de domínio independente de SQLite.

        Raises:
            BancoIndisponivelError: Se o seed não tiver sido carregado.
            PersistenciaError: Se o estado persistido for inválido.
        """
        linha = self._conexao.execute(
            "SELECT estado, preparos_desde_limpeza FROM maquina WHERE id = 1"
        ).fetchone()
        if linha is None:
            raise BancoIndisponivelError("Banco não inicializado corretamente.")
        try:
            estado = EstadoMaquina(linha["estado"])
        except ValueError as exc:
            raise PersistenciaError("Estado da máquina inválido no banco.") from exc
        return Maquina(estado, linha["preparos_desde_limpeza"])

    def atualizar_estado(self, estado: EstadoMaquina) -> None:
        """Persiste uma transição de estado já validada pelo domínio."""
        self._conexao.execute("UPDATE maquina SET estado = ? WHERE id = 1", (estado.value,))

    def obter_credito(self) -> Decimal:
        """Lê o saldo em reais como ``Decimal`` exato."""
        linha = self._conexao.execute("SELECT credito FROM maquina WHERE id = 1").fetchone()
        if linha is None:
            raise BancoIndisponivelError("Banco não inicializado corretamente.")
        return converter_decimal(linha["credito"])

    def atualizar_credito(self, credito: Decimal) -> None:
        """Persiste o novo saldo acumulado da máquina."""
        self._conexao.execute("UPDATE maquina SET credito = ? WHERE id = 1", (str(credito),))

    def registrar_movimento_credito(
        self, tipo: str, valor: Decimal, pedido_id: int | None = None
    ) -> None:
        """Registra um evento de auditoria de crédito na transação corrente."""
        self._conexao.execute(
            "INSERT INTO movimento_credito (id, pedido_id, tipo, valor, criado_em) "
            "SELECT COALESCE(MAX(id), 0) + 1, ?, ?, ?, CURRENT_TIMESTAMP FROM movimento_credito",
            (pedido_id, tipo, str(valor)),
        )

    def registrar_limpeza(self) -> None:
        """Registra a auditoria da limpeza e zera o contador na mesma transação."""
        self._conexao.execute(
            "INSERT INTO limpeza (id, realizada_em) "
            "SELECT COALESCE(MAX(id), 0) + 1, CURRENT_TIMESTAMP FROM limpeza"
        )
        self._conexao.execute("UPDATE maquina SET preparos_desde_limpeza = 0 WHERE id = 1")


__all__ = ["MaquinaRepository"]
