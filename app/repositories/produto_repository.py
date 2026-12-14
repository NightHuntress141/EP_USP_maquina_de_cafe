"""Repositório do cardápio, receitas e preços das bebidas (RN10)."""

from __future__ import annotations

import sqlite3

from app.core.modelos import ProdutoAtualizado


class ProdutoRepository:
    """Operações SQLite sobre as tabelas ``produto`` e ``receita_item``."""

    def __init__(self, conexao: sqlite3.Connection) -> None:
        """Recebe a conexão da unidade de trabalho corrente."""
        self._conexao = conexao

    def obter_produto(self, identificador: int | str) -> ProdutoAtualizado | None:
        """Consulta uma bebida pelo ID ou pelo nome cadastrado."""
        filtro = "nome = ?" if isinstance(identificador, str) else "id = ?"
        linha = self._conexao.execute(
            "SELECT id, nome, preco_centavos, tempo_preparo_s FROM produto WHERE " + filtro,
            (identificador,),
        ).fetchone()
        return None if linha is None else self._produto(linha)

    def obter_preco_centavos(self, produto_id: int) -> int | None:
        """Consulta o preço exato em centavos de uma bebida."""
        linha = self._conexao.execute(
            "SELECT preco_centavos FROM produto WHERE id = ?", (produto_id,)
        ).fetchone()
        return None if linha is None else int(linha["preco_centavos"])

    def listar_produtos(self) -> list[ProdutoAtualizado]:
        """Lista o cardápio pela ordem dos identificadores."""
        linhas = self._conexao.execute(
            "SELECT id, nome, preco_centavos, tempo_preparo_s FROM produto ORDER BY id"
        ).fetchall()
        return [self._produto(linha) for linha in linhas]

    def obter_receita(self, produto_id: int) -> list[tuple[int, int, int]]:
        """Retorna ``(ingrediente_id, quantidade_atual, quantidade_necessaria)`` da receita."""
        linhas = self._conexao.execute(
            "SELECT i.id, i.quantidade_atual, r.quantidade FROM receita_item r "
            "JOIN ingrediente i ON i.id = r.ingrediente_id WHERE r.produto_id = ?",
            (produto_id,),
        )
        return [tuple(linha) for linha in linhas]

    def atualizar_preco(self, produto_id: int, centavos: int) -> None:
        """Armazena o preço validado em centavos inteiros."""
        self._conexao.execute(
            "UPDATE produto SET preco_centavos = ? WHERE id = ?", (centavos, produto_id)
        )

    def _produto(self, linha: sqlite3.Row) -> ProdutoAtualizado:
        """Monta o produto com preço em reais e disponibilidade calculada pela receita."""
        receita = self.obter_receita(linha["id"])
        return {
            "id": linha["id"],
            "nome": linha["nome"],
            "preco": linha["preco_centavos"] / 100,
            "tempo_preparo": linha["tempo_preparo_s"],
            "disponivel": bool(receita)
            and all(atual >= necessario for _, atual, necessario in receita),
        }


__all__ = ["ProdutoRepository"]
