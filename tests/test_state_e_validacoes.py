"""Testes unitários do padrão State e das validações extras de entrada."""

from __future__ import annotations

from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.core.exceptions import (
    EstadoInvalidoError,
    MaquinaIndisponivelError,
    MaquinaOcupadaError,
    OperacaoInvalidaError,
)
from app.core.modelos import EstadoMaquina
from app.repositories.database import inicializar
from app.schemas.pedido import PedidoRequest
from app.services import credito_service, pedido_service
from app.services.maquina_state import obter_estado_maquina


@pytest.fixture
def banco_isolado(tmp_path, monkeypatch):
    caminho = tmp_path / "validacoes.db"
    inicializar(caminho)
    monkeypatch.setenv("DATABASE_PATH", str(caminho))
    return caminho


def test_state_pattern_pronta():
    state = obter_estado_maquina(EstadoMaquina.PRONTA)
    state.exigir_pronta()
    assert state.ao_iniciar_preparo() == EstadoMaquina.PREPARANDO
    assert state.ao_entrar_manutencao() == EstadoMaquina.MANUTENCAO
    with pytest.raises(EstadoInvalidoError):
        state.ao_sair_manutencao(0)
    with pytest.raises(EstadoInvalidoError):
        state.exigir_manutencao_para_limpeza()
    with pytest.raises(EstadoInvalidoError):
        state.exigir_manutencao_para_reabastecer()
    with pytest.raises(EstadoInvalidoError):
        state.ao_concluir_preparo(0)
    with pytest.raises(EstadoInvalidoError):
        state.ao_cancelar_preparo()


def test_state_pattern_preparando():
    state = obter_estado_maquina(EstadoMaquina.PREPARANDO)
    with pytest.raises(MaquinaOcupadaError):
        state.exigir_pronta()
    with pytest.raises(MaquinaOcupadaError):
        state.ao_iniciar_preparo()
    assert state.ao_concluir_preparo(0) == (EstadoMaquina.PRONTA, 1)
    assert state.ao_concluir_preparo(29) == (EstadoMaquina.AGUARDANDO_LIMPEZA, 30)
    assert state.ao_cancelar_preparo() == EstadoMaquina.PRONTA
    with pytest.raises(EstadoInvalidoError):
        state.ao_entrar_manutencao()


def test_state_pattern_aguardando_limpeza_e_manutencao():
    limpeza = obter_estado_maquina(EstadoMaquina.AGUARDANDO_LIMPEZA)
    with pytest.raises(MaquinaIndisponivelError):
        limpeza.exigir_pronta()
    assert limpeza.ao_entrar_manutencao() == EstadoMaquina.MANUTENCAO

    manutencao = obter_estado_maquina(EstadoMaquina.MANUTENCAO)
    with pytest.raises(MaquinaIndisponivelError):
        manutencao.exigir_pronta()
    manutencao.exigir_manutencao_para_limpeza()
    manutencao.exigir_manutencao_para_reabastecer()
    assert manutencao.ao_sair_manutencao(29) == EstadoMaquina.PRONTA
    assert manutencao.ao_sair_manutencao(30) == EstadoMaquina.AGUARDANDO_LIMPEZA
    with pytest.raises(EstadoInvalidoError):
        manutencao.ao_entrar_manutencao()


@pytest.mark.parametrize(
    "payload",
    [
        {"produto_id": True, "acucar": 0},
        {"produto_id": 1, "acucar": True},
        {"produto_id": "1", "acucar": 0},
    ],
)
def test_pedido_request_rejeita_coercao_estrita(payload):
    with pytest.raises(ValidationError):
        PedidoRequest(**payload)


@pytest.mark.parametrize("valor", [True, False, None, "abc", float("nan"), Decimal("3.00")])
def test_credito_service_rejeita_entradas_invalidas(banco_isolado, valor):
    with pytest.raises(OperacaoInvalidaError):
        credito_service.adicionar_credito(valor)


@pytest.mark.parametrize("produto_id", [True, 0, -1, "", "   ", 1.5])
def test_pedido_service_rejeita_identificadores_invalidos(banco_isolado, produto_id):
    with pytest.raises(OperacaoInvalidaError):
        pedido_service.criar_pedido(produto_id, 0)


@pytest.mark.parametrize("pedido_id", [True, 0, -1, 10**30])
def test_pedido_service_consulta_e_cancelamento_rejeitam_id_invalido(banco_isolado, pedido_id):
    with pytest.raises(OperacaoInvalidaError):
        pedido_service.consultar_pedido(pedido_id)
    with pytest.raises(OperacaoInvalidaError):
        pedido_service.cancelar_pedido(pedido_id)
