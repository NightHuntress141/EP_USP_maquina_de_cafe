"""Unidade de trabalho transacional e acesso aos repositórios SQLite."""

from __future__ import annotations

import logging
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager

from app.core.config import caminho_banco, timeout_banco
from app.core.exceptions import BancoIndisponivelError, PersistenciaError
from app.repositories.estoque_repository import EstoqueRepository
from app.repositories.maquina_repository import MaquinaRepository
from app.repositories.pedido_repository import PedidoRepository
from app.repositories.produto_repository import ProdutoRepository

logger = logging.getLogger(__name__)

CODIGOS_BANCO_INDISPONIVEL = {
    sqlite3.SQLITE_BUSY,
    sqlite3.SQLITE_LOCKED,
    sqlite3.SQLITE_CANTOPEN,
    sqlite3.SQLITE_IOERR,
    sqlite3.SQLITE_NOTADB,
    sqlite3.SQLITE_PROTOCOL,
}
"""Códigos de ``OperationalError`` tratados como indisponibilidade temporária."""


class UnitOfWork:
    """Agrupa os repositórios sob uma única conexão e transação SQLite."""

    def __init__(self, conexao: sqlite3.Connection) -> None:
        """Inicializa os repositórios com a conexão da transação corrente."""
        self._conexao = conexao
        self.maquina = MaquinaRepository(conexao)
        self.produtos = ProdutoRepository(conexao)
        self.estoque = EstoqueRepository(conexao)
        self.pedidos = PedidoRepository(conexao)

    def validar_schema(self) -> None:
        """Verifica se o schema e a carga inicial esperados existem no banco."""
        colunas = {linha["name"] for linha in self._conexao.execute("PRAGMA table_info(produto)")}
        if "preco_centavos" not in colunas:
            raise BancoIndisponivelError("Inicialize ou migre o banco antes de iniciar a API.")
        self.maquina.obter_maquina()
        for tabela in (
            "limpeza",
            "ingrediente",
            "receita_item",
            "pedido",
            "reabastecimento",
            "movimento_credito",
        ):
            existe = self._conexao.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
                (tabela,),
            ).fetchone()
            if existe is None:
                raise BancoIndisponivelError("Banco não inicializado corretamente.")


@contextmanager
def _abrir_unidade(uri_mode: str, begin_sql: str) -> Iterator[UnitOfWork]:
    """Abre uma unidade de trabalho SQLite com rollback e fechamento garantidos."""
    conexao: sqlite3.Connection | None = None
    try:
        conexao = sqlite3.connect(
            caminho_banco().as_uri() + f"?mode={uri_mode}",
            uri=True,
            timeout=timeout_banco(),
        )
        conexao.row_factory = sqlite3.Row
        if uri_mode == "rw":
            conexao.execute("PRAGMA foreign_keys = ON")
        conexao.execute(begin_sql)
        yield UnitOfWork(conexao)
        if uri_mode == "rw":
            conexao.commit()
    except sqlite3.OperationalError as exc:
        if getattr(exc, "sqlite_errorcode", None) in CODIGOS_BANCO_INDISPONIVEL:
            logger.exception("Banco indisponível durante operação de persistência.")
            raise BancoIndisponivelError("Banco temporariamente indisponível.") from exc
        logger.exception("Falha interna de persistência.")
        raise PersistenciaError("Não foi possível concluir a operação no banco.") from exc
    except sqlite3.DatabaseError as exc:
        logger.exception("Falha interna de persistência.")
        raise PersistenciaError("Não foi possível concluir a operação no banco.") from exc
    finally:
        if conexao is not None:
            try:
                if conexao.in_transaction:
                    conexao.rollback()
            finally:
                conexao.close()


@contextmanager
def transacao() -> Iterator[UnitOfWork]:
    """Abre uma transação de escrita serializada (``BEGIN IMMEDIATE``)."""
    with _abrir_unidade("rw", "BEGIN IMMEDIATE") as uow:
        yield uow


@contextmanager
def transacao_leitura() -> Iterator[UnitOfWork]:
    """Abre uma transação de leitura em modo somente leitura (``mode=ro``)."""
    with _abrir_unidade("ro", "BEGIN") as uow:
        yield uow


def validar_banco() -> None:
    """Valida o banco no startup sem adquirir lock de escrita."""
    with transacao_leitura() as uow:
        uow.validar_schema()


__all__ = [
    "CODIGOS_BANCO_INDISPONIVEL",
    "UnitOfWork",
    "transacao",
    "transacao_leitura",
    "validar_banco",
]
