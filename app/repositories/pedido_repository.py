"""Repositório de pedidos, preparos e consultas de vendas (RN02–RN05, RN12)."""

from __future__ import annotations

import math
import sqlite3
from collections.abc import Iterator
from datetime import datetime
from decimal import Decimal

from app.core.exceptions import PersistenciaError
from app.core.modelos import EstadoMaquina, PedidoConcluido, PedidoPersistido
from app.repositories.conversores import (
    converter_data,
    converter_decimal,
    normalizar_data_persistida,
)


class PedidoRepository:
    """Operações SQLite sobre a tabela ``pedido`` e atualizações correlatas."""

    def __init__(self, conexao: sqlite3.Connection) -> None:
        """Recebe a conexão da unidade de trabalho corrente."""
        self._conexao = conexao

    def registrar_pedido(
        self, produto_id: int, acucar: int, preco: Decimal, agora: datetime, termino: datetime
    ) -> int:
        """Insere um novo pedido ``EM_PREPARO`` gerando ID sequencial na transação."""
        linha = self._conexao.execute(
            "INSERT INTO pedido (id, produto_id, acucar_porcoes, preco_cobrado, status, "
            "criado_em, previsao_termino) "
            "SELECT COALESCE(MAX(id), 0) + 1, ?, ?, ?, 'EM_PREPARO', ?, ? FROM pedido "
            "RETURNING id",
            (produto_id, acucar, str(preco), agora.isoformat(), termino.isoformat()),
        ).fetchone()
        return int(linha["id"])

    def obter_preparo_atual(self) -> tuple[int, datetime] | None:
        """Retorna o ID e a previsão de término do pedido atualmente ``EM_PREPARO``."""
        linha = self._conexao.execute(
            "SELECT id, previsao_termino FROM pedido WHERE status = 'EM_PREPARO' "
            "ORDER BY id DESC LIMIT 1"
        ).fetchone()
        if linha is None:
            return None
        return int(linha["id"]), converter_data(linha["previsao_termino"])

    def obter_pedido(self, pedido_id: int) -> PedidoPersistido | None:
        """Consulta um pedido pelo ID com o nome da bebida e tipos de domínio."""
        linha = self._conexao.execute(
            "SELECT p.id, pr.nome, p.acucar_porcoes, p.status, p.preco_cobrado, "
            "p.previsao_termino FROM pedido p JOIN produto pr ON pr.id = p.produto_id "
            "WHERE p.id = ?",
            (pedido_id,),
        ).fetchone()
        if linha is None:
            return None
        return {
            "id": int(linha["id"]),
            "produto": str(linha["nome"]),
            "acucar": int(linha["acucar_porcoes"]),
            "status": str(linha["status"]),
            "preco_cobrado": converter_decimal(linha["preco_cobrado"]),
            "previsao_termino": normalizar_data_persistida(
                converter_data(linha["previsao_termino"])
            ),
        }

    def registrar_conclusao(self, pedido_id: int, contador: int, estado: EstadoMaquina) -> None:
        """Marca o pedido ``EM_PREPARO`` como ``CONCLUIDO`` e atualiza a máquina."""
        cursor = self._conexao.execute(
            "UPDATE pedido SET status = 'CONCLUIDO' WHERE id = ? AND status = 'EM_PREPARO'",
            (pedido_id,),
        )
        if cursor.rowcount != 1:
            raise PersistenciaError("Não foi possível concluir o pedido em preparo.")
        self._conexao.execute(
            "UPDATE maquina SET preparos_desde_limpeza = ?, estado = ? WHERE id = 1",
            (contador, estado.value),
        )

    def registrar_cancelamento(self, pedido_id: int) -> None:
        """Marca o pedido ``EM_PREPARO`` como ``CANCELADO``."""
        cursor = self._conexao.execute(
            "UPDATE pedido SET status = 'CANCELADO' WHERE id = ? AND status = 'EM_PREPARO'",
            (pedido_id,),
        )
        if cursor.rowcount != 1:
            raise PersistenciaError("Não foi possível cancelar o pedido em preparo.")

    def iterar_pedidos_concluidos_no_periodo(
        self, inicio_utc: datetime, fim_utc: datetime
    ) -> Iterator[PedidoConcluido]:
        """Itera pedidos concluídos dentro do intervalo UTC inclusivo.

        Usa ``unixepoch`` no SQLite como filtro grosseiro com margem de segurança,
        evitando carregar todo o histórico em memória e convertendo ``preco_cobrado``
        somente para os registros realmente incluídos no período exato.
        """
        inicio_ts = math.floor(inicio_utc.timestamp()) - 2
        fim_ts = math.ceil(fim_utc.timestamp()) + 2
        cursor = self._conexao.execute(
            "SELECT p.id, p.produto_id, pr.nome, p.preco_cobrado, p.criado_em "
            "FROM pedido p JOIN produto pr ON pr.id = p.produto_id "
            "WHERE p.status = 'CONCLUIDO' "
            "AND (unixepoch(p.criado_em) IS NULL OR unixepoch(p.criado_em) BETWEEN ? AND ?) "
            "ORDER BY p.id",
            (inicio_ts, fim_ts),
        )
        for linha in cursor:
            criado_em = converter_data(linha["criado_em"])
            criado_em_utc = normalizar_data_persistida(criado_em)
            if not inicio_utc <= criado_em_utc <= fim_utc:
                continue
            yield PedidoConcluido(
                pedido_id=int(linha["id"]),
                produto_id=int(linha["produto_id"]),
                nome=str(linha["nome"]),
                preco_cobrado=converter_decimal(linha["preco_cobrado"]),
                criado_em=criado_em,
            )

    def listar_pedidos_concluidos(self) -> list[PedidoConcluido]:
        """Lista todos os pedidos concluídos em ordem de identificador."""
        linhas = self._conexao.execute(
            "SELECT p.id, p.produto_id, pr.nome, p.preco_cobrado, p.criado_em "
            "FROM pedido p JOIN produto pr ON pr.id = p.produto_id "
            "WHERE p.status = 'CONCLUIDO' ORDER BY p.id"
        )
        return [
            PedidoConcluido(
                pedido_id=int(linha["id"]),
                produto_id=int(linha["produto_id"]),
                nome=str(linha["nome"]),
                preco_cobrado=converter_decimal(linha["preco_cobrado"]),
                criado_em=converter_data(linha["criado_em"]),
            )
            for linha in linhas
        ]


__all__ = ["PedidoRepository"]
