"""Fluxo HTTP do cliente usando o schema e o seed reais."""

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

import pytest

from app.repositories.database import inicializar


@pytest.fixture
def banco_cliente(tmp_path, monkeypatch):
    caminho = tmp_path / "cliente.db"
    inicializar(caminho)
    monkeypatch.setenv("DATABASE_PATH", str(caminho))
    with closing(sqlite3.connect(caminho)) as conexao:
        yield conexao


def pedir(client, produto="Cappuccino", acucar=2):
    return client.post("/pedidos", json={"produto": produto, "acucar": acucar})


def test_cardapio_credito_e_cappuccino(client, banco_cliente):
    resposta = client.get("/produtos")
    assert resposta.status_code == 200
    cardapio = resposta.json()
    assert len(cardapio) == 5
    assert cardapio[3] == {
        "id": 4,
        "nome": "Cappuccino",
        "preco": 6.5,
        "tempo_preparo": 12,
        "disponivel": True,
    }
    assert client.post("/credito", json={"valor": 5}).json() == {"credito": 5}
    assert client.post("/credito/", json={"valor": 10}).json() == {"credito": 10}

    resposta = pedir(client)
    assert resposta.status_code == 201
    assert resposta.json() == {"id": 1}
    assert banco_cliente.execute("SELECT estado, credito FROM maquina").fetchone() == (
        "PREPARANDO",
        8.5,
    )
    estoque = banco_cliente.execute(
        "SELECT quantidade_atual FROM ingrediente ORDER BY id"
    ).fetchall()
    assert estoque == [(1960,), (492,), (900,), (395,), (290,), (49,)]
    pedido = banco_cliente.execute(
        "SELECT produto_id, acucar_porcoes, preco_cobrado, status FROM pedido"
    ).fetchone()
    assert pedido == (4, 2, 6.5, "EM_PREPARO")
    assert pedir(client).json()["erro"] == "MAQUINA_OCUPADA"


def test_limite_de_credito_persiste_e_recusa_excesso(client, banco_cliente):
    for valor in (20, 20, 10):
        assert client.post("/credito/", json={"valor": valor}).status_code == 200
    assert client.post("/credito/", json={"valor": 0.5}).status_code == 400
    assert client.post("/credito/", json={"valor": 50}).status_code == 400
    assert banco_cliente.execute("SELECT credito FROM maquina").fetchone() == (50,)
    assert banco_cliente.execute("SELECT COUNT(*) FROM movimento_credito").fetchone() == (3,)


@pytest.mark.parametrize("insumo", ["ACUCAR", "COPOS", "LEITE"])
def test_estoque_insuficiente_preserva_saldo_e_pedido(client, banco_cliente, insumo):
    with banco_cliente:
        banco_cliente.execute(
            "UPDATE ingrediente SET quantidade_atual = 0 WHERE codigo = ?", (insumo,)
        )
    assert client.get("/produtos").json()[3]["disponivel"] == (insumo == "ACUCAR")
    assert pedir(client).status_code == 402
    assert client.post("/credito/", json={"valor": 10}).status_code == 200
    resposta = pedir(client)
    assert resposta.status_code == 409
    assert resposta.json()["erro"] == "ESTOQUE_INSUFICIENTE"
    assert banco_cliente.execute("SELECT credito, estado FROM maquina").fetchone() == (10, "PRONTA")
    assert banco_cliente.execute("SELECT COUNT(*) FROM pedido").fetchone() == (0,)


def test_conclusao_do_trigesimo_preparo_bloqueia_novo_pedido(client, banco_cliente):
    assert client.post("/credito/", json={"valor": 20}).status_code == 200
    assert pedir(client, "Bebida inexistente").status_code == 404
    assert pedir(client).status_code == 201
    with banco_cliente:
        banco_cliente.execute("UPDATE pedido SET previsao_termino = '2000-01-01T00:00:00Z'")
        banco_cliente.execute("UPDATE maquina SET preparos_desde_limpeza = 29")
    assert pedir(client).status_code == 503
    assert banco_cliente.execute("SELECT status FROM pedido").fetchall() == [("CONCLUIDO",)]
    assert banco_cliente.execute(
        "SELECT estado, preparos_desde_limpeza FROM maquina"
    ).fetchone() == (
        "AGUARDANDO_LIMPEZA",
        30,
    )


def test_falha_na_auditoria_reverte_criacao_e_debitos(client, banco_cliente):
    assert client.post("/credito/", json={"valor": 10}).status_code == 200
    with banco_cliente:
        banco_cliente.execute(
            "CREATE TRIGGER falha BEFORE INSERT ON movimento_credito "
            "BEGIN SELECT RAISE(ABORT, 'Falha de auditoria'); END"
        )
    assert pedir(client).status_code == 500
    assert banco_cliente.execute("SELECT COUNT(*) FROM pedido").fetchone() == (0,)
    assert banco_cliente.execute("SELECT credito, estado FROM maquina").fetchone() == (10, "PRONTA")
    assert banco_cliente.execute(
        "SELECT COUNT(*) FROM ingrediente WHERE quantidade_atual < capacidade_maxima"
    ).fetchone() == (0,)


def test_pedidos_concorrentes_nao_debitam_duas_vezes(client, banco_cliente):
    assert client.post("/credito/", json={"valor": 20}).status_code == 200
    with ThreadPoolExecutor(max_workers=2) as executor:
        pedidos = [executor.submit(pedir, client) for _ in range(2)]
    assert sorted(pedido.result().status_code for pedido in pedidos) == [201, 409]
    assert banco_cliente.execute("SELECT credito FROM maquina").fetchone() == (13.5,)
    assert banco_cliente.execute("SELECT COUNT(*) FROM pedido").fetchone() == (1,)


def test_novo_pedido_usa_saldo_restante_apos_termino(client, banco_cliente):
    assert client.post("/credito/", json={"valor": 20}).status_code == 200
    assert pedir(client).json() == {"id": 1}
    with banco_cliente:
        banco_cliente.execute("UPDATE pedido SET previsao_termino = '2000-01-01T00:00:00Z'")
    assert pedir(client, "Café expresso", 0).json() == {"id": 2}
    assert banco_cliente.execute("SELECT status FROM pedido ORDER BY id").fetchall() == [
        ("CONCLUIDO",),
        ("EM_PREPARO",),
    ]
    assert banco_cliente.execute("SELECT credito FROM maquina").fetchone() == (9.5,)
