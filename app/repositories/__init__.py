"""Camada de persistência SQLite no padrão Repository e unidade de trabalho."""

from app.repositories.estoque_repository import EstoqueRepository
from app.repositories.maquina_repository import MaquinaRepository
from app.repositories.operador_repository import (
    OperadorRepository,
    transacao,
    transacao_leitura,
    validar_banco,
)
from app.repositories.pedido_repository import PedidoRepository
from app.repositories.produto_repository import ProdutoRepository

# Mantém todos os submódulos visíveis para o pdoc (sem __all__ restritivo no pacote).
_EXPORTS = (
    EstoqueRepository,
    MaquinaRepository,
    OperadorRepository,
    PedidoRepository,
    ProdutoRepository,
    transacao,
    transacao_leitura,
    validar_banco,
)
