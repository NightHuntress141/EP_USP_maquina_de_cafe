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


def test_fluxo_completo_enunciado_com_status_consulta_e_troco(client, banco_cliente):
    """Cobre o fluxo completo da seção 2/5: cardápio, crédito, pedido, conclusão, status e troco."""
    assert client.get("/status").json() == {"estado": "PRONTA", "credito": 0.0}
    assert client.post("/credito", json={"valor": 10.00}).json() == {"credito": 10.0}

    criado = client.post("/pedidos", json={"produto_id": 4, "acucar": 2})
    assert criado.status_code == 201
    dados = criado.json()
    assert dados["id"] == 1
    assert dados["produto"] == "Cappuccino"
    assert dados["acucar"] == 2
    assert dados["status"] == "EM_PREPARO"
    assert dados["preco"] == 6.50
    assert dados["credito_restante"] == 3.50
    assert dados["previsao_termino"] is not None

    assert client.get("/status").json() == {"estado": "PREPARANDO", "credito": 3.5}
    ocupada = client.post("/pedidos", json={"produto_id": 1, "acucar": 0})
    assert ocupada.status_code == 409
    assert ocupada.json()["erro"] == "MAQUINA_OCUPADA"

    # Sem preparo vencido, a consulta mantém EM_PREPARO.
    assert client.get("/pedidos/1").json()["status"] == "EM_PREPARO"

    # Após o tempo previsto de preparo, consulta e status reconciliam para CONCLUIDO e PRONTA.
    with banco_cliente:
        banco_cliente.execute("UPDATE pedido SET previsao_termino = '2000-01-01T00:00:00Z'")

    consultado = client.get("/pedidos/1")
    assert consultado.status_code == 200
    assert consultado.json()["status"] == "CONCLUIDO"
    assert consultado.json()["credito_restante"] == 3.50
    assert client.get("/status").json() == {"estado": "PRONTA", "credito": 3.5}

    troco = client.post("/troco")
    assert troco.status_code == 200
    assert troco.json() == {"valor_devolvido": 3.5, "credito": 0.0}
    assert client.get("/status").json() == {"estado": "PRONTA", "credito": 0.0}

    # Segundo troco com saldo zerado devolve 0.0 e não grava movimento inválido (valor > 0).
    assert client.post("/troco").json() == {"valor_devolvido": 0.0, "credito": 0.0}
    movimentos = banco_cliente.execute(
        "SELECT tipo, valor FROM movimento_credito ORDER BY id"
    ).fetchall()
    assert movimentos == [("INSERCAO", 10), ("DEBITO_PEDIDO", 6.5), ("TROCO", 3.5)]


def test_cancelamento_em_preparo_estorna_credito_sem_repor_estoque(client, banco_cliente):
    """RN05: cancelamento em preparo devolve valor pago, retém insumos e volta a PRONTA."""
    assert client.post("/credito", json={"valor": 10.00}).status_code == 200
    criado = client.post("/pedidos", json={"produto_id": 4, "acucar": 2})
    assert criado.status_code == 201

    # Alterar o preço depois do pedido não pode alterar o valor estornado.
    h = {"Authorization": "Bearer test-token"}
    assert (
        client.put("/operador/produtos/4/preco", json={"preco": 9.00}, headers=h).status_code == 200
    )

    cancelado = client.post("/pedidos/1/cancelar")
    assert cancelado.status_code == 200
    body = cancelado.json()
    assert body == {
        "id": 1,
        "produto": "Cappuccino",
        "acucar": 2,
        "status": "CANCELADO",
        "preco": 6.5,
        "credito_restante": 10.0,
        "previsao_termino": None,
    }
    assert client.get("/pedidos/1").json() == body
    assert client.get("/status").json() == {"estado": "PRONTA", "credito": 10.0}

    # Insumos continuam consumidos (não retornam ao estoque) e contador permanece 0.
    estoque = banco_cliente.execute(
        "SELECT quantidade_atual FROM ingrediente ORDER BY id"
    ).fetchall()
    assert estoque == [(1960,), (492,), (900,), (395,), (290,), (49,)]
    assert banco_cliente.execute(
        "SELECT estado, credito, preparos_desde_limpeza FROM maquina"
    ).fetchone() == ("PRONTA", 10, 0)
    movimentos = banco_cliente.execute(
        "SELECT tipo, valor, pedido_id FROM movimento_credito ORDER BY id"
    ).fetchall()
    assert movimentos == [
        ("INSERCAO", 10, None),
        ("DEBITO_PEDIDO", 6.5, 1),
        ("ESTORNO_CANCELAMENTO", 6.5, 1),
    ]

    # Pedido já cancelado não pode ser cancelado novamente.
    repetido = client.post("/pedidos/1/cancelar")
    assert repetido.status_code == 409
    assert repetido.json()["erro"] == "PEDIDO_NAO_CANCELAVEL"


def test_cancelamento_apos_prazo_vencido_conclui_e_recusa_cancelamento(client, banco_cliente):
    """Se o tempo de preparo já venceu, cancelar deve concluir o preparo e retornar 409."""
    assert client.post("/credito", json={"valor": 10.00}).status_code == 200
    assert client.post("/pedidos", json={"produto_id": 1, "acucar": 0}).status_code == 201
    with banco_cliente:
        banco_cliente.execute("UPDATE pedido SET previsao_termino = '2000-01-01T00:00:00Z'")

    resposta = client.post("/pedidos/1/cancelar")
    assert resposta.status_code == 409
    assert resposta.json()["erro"] == "PEDIDO_NAO_CANCELAVEL"
    assert banco_cliente.execute("SELECT status FROM pedido WHERE id = 1").fetchone() == (
        "CONCLUIDO",
    )
    assert banco_cliente.execute(
        "SELECT estado, credito, preparos_desde_limpeza FROM maquina"
    ).fetchone() == ("PRONTA", 6, 1)


def test_falha_auditoria_cancelamento_reverte_tudo(client, banco_cliente):
    """Rollback completo caso o registro de estorno falhe ao cancelar pedido."""
    assert client.post("/credito", json={"valor": 10.00}).status_code == 200
    assert client.post("/pedidos", json={"produto_id": 1, "acucar": 0}).status_code == 201
    with banco_cliente:
        banco_cliente.execute(
            "CREATE TRIGGER falha_estorno BEFORE INSERT ON movimento_credito "
            "WHEN NEW.tipo = 'ESTORNO_CANCELAMENTO' "
            "BEGIN SELECT RAISE(ABORT, 'Falha no estorno'); END"
        )

    resposta = client.post("/pedidos/1/cancelar")
    assert resposta.status_code == 500
    assert resposta.json()["erro"] == "ERRO_INTERNO"
    assert banco_cliente.execute("SELECT status FROM pedido WHERE id = 1").fetchone() == (
        "EM_PREPARO",
    )
    assert banco_cliente.execute("SELECT estado, credito FROM maquina").fetchone() == (
        "PREPARANDO",
        6,
    )


def test_consulta_e_cancelamento_pedido_inexistente_e_invalido(client, banco_cliente):
    assert client.get("/pedidos/999").status_code == 404
    assert client.post("/pedidos/999/cancelar").status_code == 404
    assert client.get("/pedidos/0").status_code == 400
    assert client.post("/pedidos/0/cancelar").status_code == 400


def test_concorrencia_troco_conclusao_e_cancelamento(client, banco_cliente):
    """Garante atomicidade sob concorrência em troco, conclusão repetida e cancelamento."""
    assert client.post("/credito", json={"valor": 20.00}).status_code == 200
    with ThreadPoolExecutor(max_workers=2) as executor:
        trocos = list(executor.map(lambda _: client.post("/troco").json(), range(2)))
    assert sorted(item["valor_devolvido"] for item in trocos) == [0.0, 20.0]

    assert client.post("/credito", json={"valor": 20.00}).status_code == 200
    assert client.post("/pedidos", json={"produto_id": 1, "acucar": 0}).status_code == 201
    with ThreadPoolExecutor(max_workers=2) as executor:
        cancels = [executor.submit(client.post, "/pedidos/1/cancelar") for _ in range(2)]
    assert sorted(res.result().status_code for res in cancels) == [200, 409]
    assert banco_cliente.execute("SELECT credito FROM maquina").fetchone() == (20,)

    # Segundo pedido conclui apenas 1 vez mesmo sob múltiplas consultas simultâneas.
    assert client.post("/pedidos", json={"produto_id": 1, "acucar": 0}).status_code == 201
    with banco_cliente:
        banco_cliente.execute(
            "UPDATE pedido SET previsao_termino = '2000-01-01T00:00:00Z' WHERE id = 2"
        )
    with ThreadPoolExecutor(max_workers=4) as executor:
        consultas = list(executor.map(lambda _: client.get("/pedidos/2"), range(4)))
    assert all(res.status_code == 200 and res.json()["status"] == "CONCLUIDO" for res in consultas)
    assert banco_cliente.execute("SELECT preparos_desde_limpeza FROM maquina").fetchone() == (1,)


def test_ciclo_operador_limpeza_reabastecimento_relatorio_e_reinicio(client, banco_cliente):
    """Integra 30º preparo -> limpeza -> manutenção -> reabastecimento -> relatório -> reinício API."""
    from fastapi.testclient import TestClient

    from app.main import app

    assert client.post("/credito", json={"valor": 20.00}).status_code == 200
    assert client.post("/pedidos", json={"produto_id": 1, "acucar": 0}).status_code == 201
    assert client.post("/pedidos", json={"produto_id": 1, "acucar": 0}).status_code == 409

    # Cancela o 1º pedido (não deve contar como concluído no relatório nem no contador).
    assert client.post("/pedidos/1/cancelar").status_code == 200

    # Simula 29 preparos anteriores e faz o 30º preparo concluir.
    with banco_cliente:
        banco_cliente.execute("UPDATE maquina SET preparos_desde_limpeza = 29")
    assert client.post("/pedidos", json={"produto_id": 4, "acucar": 1}).status_code == 201
    with banco_cliente:
        banco_cliente.execute(
            "UPDATE pedido SET previsao_termino = '2000-01-01T00:00:00Z' WHERE id = 2"
        )

    assert client.get("/status").json()["estado"] == "AGUARDANDO_LIMPEZA"
    assert client.post("/credito", json={"valor": 5.00}).status_code == 503
    assert client.post("/pedidos", json={"produto_id": 1, "acucar": 0}).status_code == 503

    # Login operador e fluxo com token Bearer.
    login = client.post("/operador/login", json={"usuario": "operador", "senha": "senha-teste"})
    assert login.status_code == 200
    headers = {"Authorization": f"Bearer {login.json()['token']}"}

    assert (
        client.post("/operador/manutencao", json={"acao": "ENTRAR"}, headers=headers).json()[
            "estado"
        ]
        == "MANUTENCAO"
    )
    # Sair sem limpar devolve AGUARDANDO_LIMPEZA.
    assert (
        client.post("/operador/manutencao", json={"acao": "SAIR"}, headers=headers).json()["estado"]
        == "AGUARDANDO_LIMPEZA"
    )
    assert (
        client.post("/operador/manutencao", json={"acao": "ENTRAR"}, headers=headers).status_code
        == 200
    )

    # Reabastecimento acima da capacidade retorna 422; dentro do limite repõe.
    assert (
        client.post(
            "/operador/estoque/reabastecer",
            json={"item": "agua", "quantidade": 500},
            headers=headers,
        ).status_code
        == 422
    )
    repor = client.post(
        "/operador/estoque/reabastecer",
        json={"item": "agua", "quantidade": 40},
        headers=headers,
    )
    assert repor.status_code == 200
    assert repor.json()["item"]["atual"] == 1960

    assert client.post("/operador/limpeza", headers=headers).json() == {
        "estado": "MANUTENCAO",
        "preparos_desde_limpeza": 0,
    }
    assert (
        client.post("/operador/manutencao", json={"acao": "SAIR"}, headers=headers).json()["estado"]
        == "PRONTA"
    )

    # Relatório exclui o pedido cancelado e preserva preço histórico mesmo após reajuste.
    assert (
        client.put("/operador/produtos/4/preco", json={"preco": 12.00}, headers=headers).status_code
        == 200
    )
    relatorio = client.get(
        "/operador/relatorio",
        params={"inicio": "2000-01-01T00:00:00Z", "fim": "2099-12-31T23:59:59Z"},
        headers=headers,
    )
    assert relatorio.status_code == 200
    assert relatorio.json()["total_pedidos"] == 1
    assert relatorio.json()["faturamento_total"] == 6.5

    # Simula reinicialização da API criando novo TestClient sobre o mesmo SQLite.
    with TestClient(app) as novo_cliente:
        assert novo_cliente.get("/status").json() == {"estado": "PRONTA", "credito": 13.5}
        assert novo_cliente.get("/pedidos/2").json()["status"] == "CONCLUIDO"
        assert (
            novo_cliente.get("/operador/estoque", headers=headers).json()["reservatorios"][0][
                "atual"
            ]
            == 1960
        )
