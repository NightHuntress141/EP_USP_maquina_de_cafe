# API REST de uma Máquina de Café

[![CI](https://github.com/NightHuntress141/EP_USP_maquina_de_cafe/actions/workflows/ci.yml/badge.svg)](https://github.com/NightHuntress141/EP_USP_maquina_de_cafe/actions/workflows/ci.yml)

Back-end de uma máquina de café automática desenvolvido em **Python + FastAPI**
para a disciplina **ESI — Engenharia de Sistemas de Informação (EACH-USP)**.
Toda a lógica da máquina (cardápio, estoque, pagamento, preparo, cancelamento,
limpeza e manutenção) reside na API e persiste em SQLite.

## Arquitetura em camadas

```text
app/
├── main.py                         # FastAPI, CORS, lifespan e handlers de erro
├── api/
│   ├── deps.py                     # Autenticação Bearer do operador (RN11)
│   ├── responses.py                # Schemas de erro para OpenAPI
│   ├── client.py                   # Rotas públicas do cliente
│   └── operator.py                 # Rotas autenticadas do operador
├── schemas/                        # DTOs Pydantic de entrada e saída
├── services/                       # Regras de negócio (RN01–RN12)
│   ├── maquina_state.py            # Padrão State (estados e transições)
│   ├── maquina_service.py          # Reconciliação de preparos vencidos
│   ├── credito_service.py          # Crédito e troco (RN01, RN06)
│   ├── pedido_service.py           # Criação, consulta e cancelamento (RN02–RN05)
│   ├── produto_service.py          # Cardápio e preço (RN10)
│   ├── status_service.py           # Estado e crédito atual
│   ├── operador_service.py         # Login, manutenção e limpeza (RN07, RN08, RN11)
│   ├── estoque_service.py          # Reservatórios e reposição (RN09)
│   └── relatorio_service.py        # Relatório de vendas por período (RN12)
├── repositories/                   # Padrão Repository e Unit of Work (SQLite)
│   ├── database.py                 # CLI de inicialização (init) e migração (migrate)
│   ├── conversores.py              # Conversão segura de datas UTC e Decimal
│   ├── maquina_repository.py       # Estado, crédito, movimentos e limpeza
│   ├── produto_repository.py       # Cardápio, receitas e preços
│   ├── estoque_repository.py       # Ingredientes e reabastecimentos
│   ├── pedido_repository.py        # Pedidos, preparos e vendas
│   └── operador_repository.py      # UnitOfWork e contexto transacional
└── core/
    ├── config.py                   # Variáveis de ambiente e CORS
    ├── exceptions.py               # Exceções de domínio mapeadas para HTTP
    ├── modelos.py                  # Enums, modelos de domínio e normalização UTC
    └── valores.py                  # Validação de IDs e conversão em centavos
tests/
├── conftest.py
├── test_api_client.py
├── test_api_operator.py
├── test_fluxo_cliente.py
├── test_services_operador.py
├── test_servicos_estoque_relatorio.py
├── test_state_e_validacoes.py
└── test_regressoes.py
```

Os controllers validam a entrada via Pydantic, delegam para os serviços e
contam com handlers globais em `app/main.py` para traduzir `BusinessError` em
respostas HTTP padronizadas (`{"erro", "mensagem"}`).

Documentação complementar:
- [Documento de Projeto](DOCUMENTO_DE_PROJETO.md)
- [Relatório de Qualidade](RELATORIO_QUALIDADE.md)
- [Persistência e Migração](database/README.md)

## Endpoints

### Cliente (rotas públicas)

| Método | Rota | Descrição | Sucesso |
|---|---|---|---|
| GET | `/produtos` | Cardápio (preço, tempo de preparo e disponibilidade) | 200 |
| GET | `/status` | Estado atual da máquina e crédito acumulado | 200 |
| POST | `/credito` | Insere crédito e retorna o saldo acumulado (RN01) | 200 |
| POST | `/credito/` | Insere crédito e confirma o valor inserido (RN01) | 200 |
| POST | `/troco` | Devolve todo o crédito restante e zera o saldo (RN06) | 200 |
| POST | `/pedidos` | Cria pedido por `produto_id` ou `produto` (RN02–RN04) | 201 |
| GET | `/pedidos/{pedido_id}` | Consulta o pedido e atualiza preparo vencido (RN04) | 200 |
| POST | `/pedidos/{pedido_id}/cancelar` | Cancela pedido `EM_PREPARO` e estorna crédito (RN05) | 200 |

### Operador (`POST /operador/login` público; demais exigem Bearer Token)

| Método | Rota | Descrição | Sucesso |
|---|---|---|---|
| POST | `/operador/login` | Autentica contra variáveis de ambiente e devolve token (RN11) | 200 |
| GET | `/operador/estoque` | Níveis atuais, capacidades e alertas de nível baixo (RN09) | 200 |
| POST | `/operador/estoque/reabastecer` | Repõe insumo em manutenção respeitando capacidade (RN09) | 200 |
| PUT | `/operador/produtos/{produto_id}/preco` | Altera o preço de uma bebida (RN10) | 200 |
| POST | `/operador/manutencao` | Entra (`ENTRAR`) ou sai (`SAIR`) da manutenção (RN08) | 200 |
| POST | `/operador/limpeza` | Registra a limpeza e zera o contador de 30 preparos (RN07) | 200 |
| GET | `/operador/relatorio` | Vendas concluídas e faturamento no período ISO 8601 (RN12) | 200 |

## Tratamento de erros

Todas as falhas retornam JSON no formato `{"erro": SLUG, "mensagem": "..."}`:

| Situação | HTTP | `erro` |
|---|---|---|
| Entrada inválida (crédito fora das cédulas, açúcar fora de 0–3, ID/período inválido) | 400 | `DADOS_INVALIDOS` |
| Credenciais inválidas ou token ausente/inválido | 401 | `NAO_AUTORIZADO` |
| Crédito insuficiente para o pedido | 402 | `CREDITO_INSUFICIENTE` |
| Bebida ou pedido inexistente | 404 | `BEBIDA_NAO_ENCONTRADA` / `PEDIDO_NAO_ENCONTRADO` |
| Estoque insuficiente, máquina ocupada, pedido não cancelável ou transição inválida | 409 | `ESTOQUE_INSUFICIENTE` / `MAQUINA_OCUPADA` / `PEDIDO_NAO_CANCELAVEL` / `ESTADO_INVALIDO` |
| Reabastecimento acima da capacidade máxima | 422 | `CAPACIDADE_EXCEDIDA` |
| Máquina em manutenção/aguardando limpeza, configuração ausente ou banco indisponível | 503 | `MAQUINA_INDISPONIVEL` / `SERVICO_INDISPONIVEL` / `BANCO_INDISPONIVEL` |
| Falha interna de persistência | 500 | `ERRO_INTERNO` |

## Como rodar

```bash
# 1. Criar e ativar o ambiente virtual (Python 3.12)
python3 -m venv .venv
source .venv/bin/activate   # No Windows: .venv\Scripts\Activate.ps1

# 2. Instalar dependências
pip install -r requirements.txt

# 3. Definir variáveis obrigatórias do operador e inicializar o banco
export OPERATOR_USER="operador"
export OPERATOR_PASSWORD="$(python -c 'import secrets; print(secrets.token_urlsafe(24))')"
export OPERATOR_TOKEN="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
python -m app.repositories.database init

# 4. Iniciar a API
uvicorn app.main:app --reload
```

- Swagger UI: http://127.0.0.1:8000/docs
- OpenAPI JSON: http://127.0.0.1:8000/openapi.json

## Como testar e verificar qualidade

```bash
pip install -r requirements-dev.txt
ruff check app tests
ruff format --check app tests
pytest -q
pip-audit -r constraints.txt --no-deps --disable-pip
```

O workflow [`.github/workflows/ci.yml`](.github/workflows/ci.yml) executa essas
mesmas verificações em todo push e pull request para `main`.

## Documentação gerada (`pdoc`)

As docstrings do pacote `app` estão publicadas em [`docs/index.html`](docs/index.html).
Para regenerar:

```bash
rm -rf docs
pdoc -o docs --docformat google app
cp docs/app.html docs/index.html
```

## Decisões técnicas

- **Padrão State (`MaquinaState`)**: concentra regras de permissão e transições entre `PRONTA`, `PREPARANDO`, `AGUARDANDO_LIMPEZA` e `MANUTENCAO`.
- **Padrão Repository + `UnitOfWork`**: isola SQL por entidade (`MaquinaRepository`, `ProdutoRepository`, `EstoqueRepository`, `PedidoRepository`) e garante transações atômicas (`BEGIN IMMEDIATE` para escrita e `mode=ro` para leitura).
- **Aritmética monetária exata**: preços em centavos inteiros (`preco_centavos`) e operações de saldo/faturamento com `Decimal`, evitando erros de ponto flutuante.
- **Conclusão sem timer (RN04)**: pedidos guardam `previsao_termino` em UTC; consultas e novas operações reconciliam preparos vencidos sob lock transacional.
- **Variáveis de ambiente opcionais**: `DATABASE_PATH` (padrão `maquina.db`), `DATABASE_TIMEOUT_SECONDS` (0 a 30, padrão 5) e `CORS_ORIGINS` (origens explícitas separadas por vírgula).
