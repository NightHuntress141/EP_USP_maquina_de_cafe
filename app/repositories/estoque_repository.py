"""Repositório dos reservatórios de ingredientes e reabastecimentos (RN09)."""

from __future__ import annotations

import sqlite3

from app.core.modelos import Ingrediente


class EstoqueRepository:
    """Operações SQLite sobre as tabelas ``ingrediente`` e ``reabastecimento``."""

    def __init__(self, conexao: sqlite3.Connection) -> None:
        """Recebe a conexão da unidade de trabalho corrente."""
        self._conexao = conexao

    def listar_ingredientes(self) -> list[Ingrediente]:
        """Lista os reservatórios e insumos em ordem determinística por ID."""
        linhas = self._conexao.execute(
            "SELECT id, codigo, unidade, quantidade_atual, capacidade_maxima, nivel_alerta "
            "FROM ingrediente ORDER BY id"
        ).fetchall()
        return [self._ingrediente(linha) for linha in linhas]

    def obter_ingrediente(self, codigo: str) -> Ingrediente | None:
        """Consulta um ingrediente pelo código interno do banco."""
        linha = self._conexao.execute(
            "SELECT id, codigo, unidade, quantidade_atual, capacidade_maxima, nivel_alerta "
            "FROM ingrediente WHERE codigo = ?",
            (codigo,),
        ).fetchone()
        return None if linha is None else self._ingrediente(linha)

    def atualizar_estoque(self, ingrediente_id: int, quantidade: int) -> None:
        """Persiste a quantidade inteira atualizada de um reservatório."""
        self._conexao.execute(
            "UPDATE ingrediente SET quantidade_atual = ? WHERE id = ?",
            (quantidade, ingrediente_id),
        )

    def registrar_reabastecimento(self, ingrediente_id: int, quantidade: int) -> None:
        """Insere a auditoria do reabastecimento na transação corrente."""
        self._conexao.execute(
            "INSERT INTO reabastecimento (id, ingrediente_id, quantidade, criado_em) "
            "SELECT COALESCE(MAX(id), 0) + 1, ?, ?, CURRENT_TIMESTAMP FROM reabastecimento",
            (ingrediente_id, quantidade),
        )

    @staticmethod
    def _ingrediente(linha: sqlite3.Row) -> Ingrediente:
        """Converte uma linha de ``ingrediente`` para o modelo de domínio."""
        return Ingrediente(
            id=linha["id"],
            codigo=linha["codigo"],
            unidade=linha["unidade"],
            quantidade_atual=linha["quantidade_atual"],
            capacidade_maxima=linha["capacidade_maxima"],
            nivel_alerta=linha["nivel_alerta"],
        )


__all__ = ["EstoqueRepository"]
