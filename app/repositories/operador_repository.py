"""Unidade de trabalho transacional e fachada compatível dos repositórios SQLite."""

from __future__ import annotations

import logging
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from decimal import Decimal

from app.core.config import caminho_banco, timeout_banco
from app.core.exceptions import BancoIndisponivelError, PersistenciaError
from app.core.modelos import (
    EstadoMaquina,
    Ingrediente,
    Maquina,
    PedidoConcluido,
    PedidoPersistido,
    ProdutoAtualizado,
)
from app.repositories.conversores import converter_data
from app.repositories.estoque_repository import EstoqueRepository
from app.repositories.maquina_repository import MaquinaRepository
from app.repositories.pedido_repository import PedidoRepository
from app.repositories.produto_repository import ProdutoRepository

logger = logging.getLogger(__name__)

_converter_data = converter_data

CODIGOS_BANCO_INDISPONIVEL = {
    sqlite3.SQLITE_BUSY,
    sqlite3.SQLITE_LOCKED,
    sqlite3.SQLITE_CANTOPEN,
    sqlite3.SQLITE_IOERR,
    sqlite3.SQLITE_NOTADB,
    sqlite3.SQLITE_PROTOCOL,
}
"""Códigos de ``OperationalError`` tratados como indisponibilidade temporária."""


class OperadorRepository:
    """Unidade de trabalho que agrega os repositórios da mesma transação SQLite.

    Expõe os repositórios especializados (``maquina``, ``produtos``, ``estoque``,
    ``pedidos``) e mantém métodos delegados para compatibilidade com chamadas
    diretas.
    """

    def __init__(self, conexao: sqlite3.Connection) -> None:
        """Recebe a conexão administrada pela unidade de trabalho.

        Args:
            conexao: Conexão da transação atual.
        """
        self._conexao = conexao
        self.maquina = MaquinaRepository(conexao)
        self.produtos = ProdutoRepository(conexao)
        self.estoque = EstoqueRepository(conexao)
        self.pedidos = PedidoRepository(conexao)

    def obter_maquina(self) -> Maquina:
        """Delega para :meth:`MaquinaRepository.obter_maquina`."""
        return self.maquina.obter_maquina()

    def atualizar_estado(self, estado: EstadoMaquina) -> None:
        """Delega para :meth:`MaquinaRepository.atualizar_estado`."""
        self.maquina.atualizar_estado(estado)

    def registrar_limpeza(self) -> None:
        """Delega para :meth:`MaquinaRepository.registrar_limpeza`."""
        self.maquina.registrar_limpeza()

    def obter_produto(self, identificador: int | str) -> ProdutoAtualizado | None:
        """Delega para :meth:`ProdutoRepository.obter_produto`."""
        return self.produtos.obter_produto(identificador)

    def listar_produtos(self) -> list[ProdutoAtualizado]:
        """Delega para :meth:`ProdutoRepository.listar_produtos`."""
        return self.produtos.listar_produtos()

    def obter_receita(self, produto_id: int) -> list[tuple[int, int, int]]:
        """Delega para :meth:`ProdutoRepository.obter_receita`."""
        return self.produtos.obter_receita(produto_id)

    def obter_credito(self) -> Decimal:
        """Delega para :meth:`MaquinaRepository.obter_credito`."""
        return self.maquina.obter_credito()

    def atualizar_credito(self, credito: Decimal) -> None:
        """Delega para :meth:`MaquinaRepository.atualizar_credito`."""
        self.maquina.atualizar_credito(credito)

    def registrar_movimento_credito(
        self, tipo: str, valor: Decimal, pedido_id: int | None = None
    ) -> None:
        """Delega para :meth:`MaquinaRepository.registrar_movimento_credito`."""
        self.maquina.registrar_movimento_credito(tipo, valor, pedido_id)

    def registrar_pedido(
        self, produto_id: int, acucar: int, preco: Decimal, agora: datetime, termino: datetime
    ) -> int:
        """Delega para :meth:`PedidoRepository.registrar_pedido`."""
        return self.pedidos.registrar_pedido(produto_id, acucar, preco, agora, termino)

    def obter_preparo_atual(self) -> tuple[int, datetime] | None:
        """Delega para :meth:`PedidoRepository.obter_preparo_atual`."""
        return self.pedidos.obter_preparo_atual()

    def obter_pedido(self, pedido_id: int) -> PedidoPersistido | None:
        """Delega para :meth:`PedidoRepository.obter_pedido`."""
        return self.pedidos.obter_pedido(pedido_id)

    def registrar_conclusao(self, pedido_id: int, contador: int, estado: EstadoMaquina) -> None:
        """Delega para :meth:`PedidoRepository.registrar_conclusao`."""
        self.pedidos.registrar_conclusao(pedido_id, contador, estado)

    def registrar_cancelamento(self, pedido_id: int) -> None:
        """Delega para :meth:`PedidoRepository.registrar_cancelamento`."""
        self.pedidos.registrar_cancelamento(pedido_id)

    def listar_ingredientes(self) -> list[Ingrediente]:
        """Delega para :meth:`EstoqueRepository.listar_ingredientes`."""
        return self.estoque.listar_ingredientes()

    def obter_ingrediente(self, codigo: str) -> Ingrediente | None:
        """Delega para :meth:`EstoqueRepository.obter_ingrediente`."""
        return self.estoque.obter_ingrediente(codigo)

    def atualizar_estoque(self, ingrediente_id: int, quantidade: int) -> None:
        """Delega para :meth:`EstoqueRepository.atualizar_estoque`."""
        self.estoque.atualizar_estoque(ingrediente_id, quantidade)

    def registrar_reabastecimento(self, ingrediente_id: int, quantidade: int) -> None:
        """Delega para :meth:`EstoqueRepository.registrar_reabastecimento`."""
        self.estoque.registrar_reabastecimento(ingrediente_id, quantidade)

    def listar_pedidos_concluidos(self) -> list[PedidoConcluido]:
        """Delega para :meth:`PedidoRepository.listar_pedidos_concluidos`."""
        return self.pedidos.listar_pedidos_concluidos()

    def atualizar_preco(self, produto_id: int, centavos: int) -> None:
        """Delega para :meth:`ProdutoRepository.atualizar_preco`."""
        self.produtos.atualizar_preco(produto_id, centavos)

    def validar_schema(self) -> None:
        """Verifica as tabelas usadas pelos serviços e a migração monetária.

        Raises:
            BancoIndisponivelError: Se o banco precisar ser inicializado ou migrado.
        """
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
            # Nomes constantes definidos pela aplicação, nunca fornecidos pelo cliente.
            if (
                self._conexao.execute(
                    "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
                    (tabela,),
                ).fetchone()
                is None
            ):
                raise BancoIndisponivelError("Banco não inicializado corretamente.")


@contextmanager
def transacao() -> Iterator[OperadorRepository]:
    """Abre uma unidade de trabalho com commit, rollback e fechamento garantidos.

    Returns:
        Contexto com os repositórios ligados à transação de escrita atual.

    Raises:
        BancoIndisponivelError: Se o banco estiver ausente, bloqueado ou inacessível.
        PersistenciaError: Se uma gravação falhar por integridade ou erro interno.
    """
    conexao: sqlite3.Connection | None = None
    try:
        # mode=rw impede criar silenciosamente um banco vazio em um caminho incorreto.
        conexao = sqlite3.connect(
            caminho_banco().as_uri() + "?mode=rw", uri=True, timeout=timeout_banco()
        )
        conexao.row_factory = sqlite3.Row
        conexao.execute("PRAGMA foreign_keys = ON")
        conexao.execute("BEGIN IMMEDIATE")
        yield OperadorRepository(conexao)
        conexao.commit()
    except sqlite3.OperationalError as exc:
        if getattr(exc, "sqlite_errorcode", None) in CODIGOS_BANCO_INDISPONIVEL:
            logger.exception("Banco indisponível durante operação de escrita.")
            raise BancoIndisponivelError("Banco temporariamente indisponível.") from exc
        logger.exception("Falha interna de persistência durante escrita.")
        raise PersistenciaError("Não foi possível concluir a operação.") from exc
    except sqlite3.DatabaseError as exc:
        logger.exception("Falha interna de persistência durante escrita.")
        raise PersistenciaError("Não foi possível concluir a operação.") from exc
    finally:
        if conexao is not None:
            try:
                if conexao.in_transaction:
                    conexao.rollback()
            finally:
                conexao.close()


@contextmanager
def transacao_leitura() -> Iterator[OperadorRepository]:
    """Abre uma unidade de leitura sem adquirir o lock de escrita.

    Todas as consultas feitas dentro do contexto compartilham o mesmo snapshot,
    o que mantém totais e agrupamentos coerentes sem serializar escritores.

    Returns:
        Contexto com os repositórios ligados à transação de leitura atual.

    Raises:
        BancoIndisponivelError: Se o banco estiver ausente, bloqueado ou inacessível.
        PersistenciaError: Se uma consulta falhar por erro interno.
    """
    conexao: sqlite3.Connection | None = None
    try:
        conexao = sqlite3.connect(
            caminho_banco().as_uri() + "?mode=ro", uri=True, timeout=timeout_banco()
        )
        conexao.row_factory = sqlite3.Row
        conexao.execute("BEGIN")
        yield OperadorRepository(conexao)
    except sqlite3.OperationalError as exc:
        if getattr(exc, "sqlite_errorcode", None) in CODIGOS_BANCO_INDISPONIVEL:
            logger.exception("Banco indisponível durante operação de leitura.")
            raise BancoIndisponivelError("Banco temporariamente indisponível.") from exc
        logger.exception("Falha interna de leitura no banco.")
        raise PersistenciaError("Não foi possível concluir a consulta.") from exc
    except sqlite3.DatabaseError as exc:
        logger.exception("Falha interna de leitura no banco.")
        raise PersistenciaError("Não foi possível concluir a consulta.") from exc
    finally:
        if conexao is not None:
            try:
                if conexao.in_transaction:
                    conexao.rollback()
            finally:
                conexao.close()


def validar_banco() -> None:
    """Valida o banco sem alterar dados, durante a inicialização da API."""
    with transacao_leitura() as repositorio:
        repositorio.validar_schema()


__all__ = [
    "CODIGOS_BANCO_INDISPONIVEL",
    "OperadorRepository",
    "transacao",
    "transacao_leitura",
    "validar_banco",
]
