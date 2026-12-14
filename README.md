# API REST de uma Máquina de Café

[![CI](https://github.com/NightHuntress141/EP_USP_maquina_de_cafe/actions/workflows/ci.yml/badge.svg)](https://github.com/NightHuntress141/EP_USP_maquina_de_cafe/actions/workflows/ci.yml)

Back-end de uma máquina de café automática desenvolvido em **Python + FastAPI**,
para a disciplina **ESI — Engenharia de Sistemas de Informação (EACH-USP)**.
A máquina física é apenas um cliente: toda a inteligência (cardápio, estoque,
pagamento, preparo, cancelamento, limpeza e manutenção) reside nesta API.

> **Escopo entregue:** todas as regras de negócio (**RN01–RN12**) e todas as
> rotas do cliente e do operador estão implementadas com persistência em SQLite,
> padrão **State** para transições operacionais, padrão **Repository** com
> unidade de trabalho transacional e **235 testes automatizados (94% de cobertura)**.

## Arquitetura em camadas

```text
app/
├── main.py                         # FastAPI, CORS, lifespan e handlers globais de erro
├── api/
│   ├── deps.py                     # Dependência de autenticação Bearer do operador (RN11)
│   ├── responses.py                # Documentação padronizada de erros no OpenAPI
│   ├── client.py                   # Controller do fluxo do cliente (público)
│   └── operator.py                 # Controller do fluxo do operador (autenticado)
├── schemas/                        # DTOs Pydantic de entrada e saída
│   ├── credito.py
│   ├── erro.py
│   ├── estoque.py
│   ├── operador.py
│   ├── pedido.py
│   ├── produto.py
│   ├── relatorio.py
│   └── status.py
├── services/                       # Camada de domínio e regras de negócio (RN01–RN12)
│   ├── maquina_state.py            # Padrão State (Pronta, Preparando, AguardandoLimpeza, Manutencao)
│   ├── maquina_service.py          # Reconciliação de preparos vencidos e proteção de estado
│   ├── credito_service.py          # Inserção de crédito e devolução de troco (RN01, RN06)
│   ├── pedido_service.py           # Criação, consulta e cancelamento de pedidos (RN02–RN05)
│   ├── produto_service.py          # Cardápio e alteração de preço (RN10)
│   ├── status_service.py           # Consulta de estado e crédito atual
│   ├── operador_service.py         # Login, manutenção e limpeza (RN07, RN08, RN11)
│   ├── estoque_service.py          # Consulta e reabastecimento de reservatórios (RN09)
│   └── relatorio_service.py        # Consolidação de vendas por período (RN12)
├── repositories/                   # Padrão Repository e unidade de trabalho SQLite
│   ├── database.py                 # Inicialização (init) e migração explícita (migrate)
│   ├── conversores.py              # Conversão segura de datas UTC e Decimal
│   ├── maquina_repository.py       # MaquinaRepository (estado, crédito, movimentos, limpeza)
│   ├── produto_repository.py       # ProdutoRepository (cardápio, receitas, preços)
│   ├── estoque_repository.py       # EstoqueRepository (reservatórios e reabastecimentos)
│   ├── pedido_repository.py        # PedidoRepository (pedidos, preparos e vendas)
│   └── operador_repository.py      # Unidade de trabalho (transacao/transacao_leitura) e fachada
└── core/
    ├── config.py                   # Variáveis de ambiente obrigatórias e CORS
    ├── exceptions.py               # Exceções de domínio mapeadas para HTTP
    ├── modelos.py                  # Enums, dataclasses, TypedDicts e normalização UTC
    └── valores.py                  # Validação de IDs e conversão exata em centavos
tests/
├── conftest.py
├── test_api_client.py              # Testes isolados do controller do cliente
├── test_api_operator.py            # Testes isolados do controller do operador
├── test_fluxo_cliente.py           # Integração completa HTTP + SQLite (RN01–RN12 e concorrência)
├── test_services_operador.py       # Integração dos serviços de operador com SQLite
├── test_servicos_estoque_relatorio.py # Estoque, relatório (timezones/overflow/erros) e login
├── test_state_e_validacoes.py      # Padrão State e validações estritas de entrada
└── test_regressoes.py              # Regressões de segurança, migração, locks e precisão
```

A camada de **API** apenas valida entradas (Pydantic), delega aos **serviços** e
traduz as exceções de negócio em códigos HTTP. Nenhuma regra de negócio fica nos
controllers e nenhum SQL fica nos serviços.

Para detalhes arquiteturais, decisões de padrões de projeto e métricas de qualidade, consulte:
- [Documento de Projeto e Diagrama](DOCUMENTO_DE_PROJETO.md)
- [Relatório de Qualidade](RELATORIO_QUALIDADE.md)

## Endpoints do cliente

| Método | Rota | Descrição | Sucesso |
|---|---|---|---|
| GET | `/produtos` | Cardápio (preço, tempo, disponibilidade) | 200 |
| GET | `/status` | Estado da máquina e crédito atual | 200 |
| POST | `/credito/` | Insere crédito e confirma o valor inserido (RN01) | 200 |
| POST | `/credito` | Insere crédito e retorna o saldo acumulado (RN01) | 200 |
| POST | `/troco` | Devolve todo o crédito restante e zera o saldo (RN06) | 200 |
| POST | `/pedidos` | Cria um pedido por `produto_id` ou `produto` (RN02–RN04) | 201 |
| GET | `/pedidos/{pedido_id}` | Consulta o pedido e seu status calculado sem timer (RN04) | 200 |
| POST | `/pedidos/{pedido_id}/cancelar` | Cancela pedido `EM_PREPARO`, estorna valor e retém insumos (RN05) | 200 |

Para pedir um cappuccino, consulte `GET /produtos`, envie `{"valor": 10.00}`
para `POST /credito` (ou `POST /credito/`) e envie `{"produto_id": 4, "acucar": 2}`
(detalhes completos do pedido) ou `{"produto": "Cappuccino", "acucar": 2}`
(retorno resumido `{"id": 1}`) para `POST /pedidos`.

A disponibilidade do cardápio considera os insumos da receita, inclusive o copo.
A quantidade de açúcar escolhida é verificada ao criar o pedido. O preparo
vencido é reconciliado automaticamente em consultas (`GET /status`, `GET /pedidos/{id}`)
e antes de crédito, pedido, cancelamento ou entrada em manutenção. Ao concluir
o 30º preparo, a máquina entra em `AGUARDANDO_LIMPEZA` (RN07).

## Endpoints do operador

Exceto o login, todas as rotas exigem `Authorization: Bearer <token>`.

| Método | Rota | Autenticação | Descrição | Sucesso |
|---|---|---|---|---|
| POST | `/operador/login` | pública | Autentica o operador e devolve o token (RN11) | 200 |
| GET | `/operador/estoque` | Bearer | Consulta níveis, capacidades e alertas de nível baixo (RN09) | 200 |
| POST | `/operador/estoque/reabastecer` | Bearer | Reabastece um reservatório em manutenção (RN09) | 200 |
| PUT | `/operador/produtos/{produto_id}/preco` | Bearer | Altera o preço de uma bebida (RN10) | 200 |
| POST | `/operador/manutencao` | Bearer | Entra ou sai do modo de manutenção (RN08) | 200 |
| POST | `/operador/limpeza` | Bearer | Registra a limpeza e zera o contador (RN07) | 200 |
| GET | `/operador/relatorio` | Bearer | Relatório de vendas por período em UTC (RN12) | 200 |

O relatório recebe `inicio` e `fim` como *query parameters* no formato ISO 8601;
datas sem fuso são tratadas como UTC, intervalos mistos válidos são normalizados
e períodos inválidos (`inicio > fim` ou overflow de fuso) retornam HTTP 400.

## Tratamento padronizado de erros

O corpo de erro segue o formato `{"erro": SLUG, "mensagem": "..."}`:

| Situação | HTTP | `erro` |
|---|---|---|
| Dados inválidos (valor de crédito, açúcar fora de 0–3, ID ou período inválido) | 400 | `DADOS_INVALIDOS` |
| Crédito insuficiente | 402 | `CREDITO_INSUFICIENTE` |
| Bebida/pedido inexistente | 404 | `BEBIDA_NAO_ENCONTRADA` / `PEDIDO_NAO_ENCONTRADO` |
| Estoque/copo insuficiente ou máquina ocupada | 409 | `ESTOQUE_INSUFICIENTE` / `MAQUINA_OCUPADA` |
| Pedido que não está mais em preparo | 409 | `PEDIDO_NAO_CANCELAVEL` |
| Operação incompatível com o estado da máquina | 409 | `ESTADO_INVALIDO` |
| Reabastecimento acima da capacidade | 422 | `CAPACIDADE_EXCEDIDA` |
| Máquina em manutenção ou aguardando limpeza | 503 | `MAQUINA_INDISPONIVEL` |
| Operador sem token válido ou credenciais inválidas | 401 | `NAO_AUTORIZADO` |
| Autenticação do operador não configurada | 503 | `SERVICO_INDISPONIVEL` |
| Banco ausente, não inicializado ou temporariamente bloqueado | 503 | `BANCO_INDISPONIVEL` |
| Falha interna de persistência | 500 | `ERRO_INTERNO` |

O mapeamento é centralizado nos *exception handlers* de `app/main.py`.

## Como rodar

```bash
# 1. Criar e ativar o ambiente virtual (Python 3.12)
python3 -m venv .venv
source .venv/bin/activate   # No Windows: .venv\Scripts\Activate.ps1

# 2. Instalar as dependências
pip install -r requirements.txt

# 3. Configurar autenticação e inicializar um banco novo
export OPERATOR_USER="operador"
export OPERATOR_PASSWORD="$(python -c 'import secrets; print(secrets.token_urlsafe(24))')"
export OPERATOR_TOKEN="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
python -m app.repositories.database init

# 4. Subir a API
uvicorn app.main:app --reload
```

- Documentação interativa (Swagger UI): http://127.0.0.1:8000/docs
- OpenAPI JSON: http://127.0.0.1:8000/openapi.json

## Como testar e verificar qualidade

```bash
source .venv/bin/activate
pip install -r requirements-dev.txt
ruff check app tests
ruff format --check app tests
pytest -q
pip-audit -r constraints.txt --no-deps --disable-pip
```

Os testes cobrem controllers isolados (`unittest.mock.patch`), unidade de estado
e validações, regressões de migração/segurança/locks e fluxo completo ponta a ponta
com SQLite real (incluindo cancelamento, concorrência, rollback e reinicialização).

## CI/CD (GitHub Actions)

O workflow [`.github/workflows/ci.yml`](.github/workflows/ci.yml) roda a cada
**push na `main`** e a cada **pull request** direcionado à `main`, executando
`ruff check app tests`, `pip-audit -r constraints.txt --no-deps --disable-pip` e `pytest -q`.

## Documentação (Swagger + pdoc)

- **Swagger/OpenAPI**: gerado automaticamente pelo FastAPI em `/docs`.
- **pdoc**: as docstrings de classes e métodos são publicadas em [`docs/index.html`](docs/index.html).

```bash
rm -rf docs
pdoc -o docs --docformat google app
cp docs/app.html docs/index.html
```

## Autenticação do operador (RN11)

O contrato do `POST /operador/login` é **público**: recebe `usuario` e `senha`,
compara com `OPERATOR_USER` e `OPERATOR_PASSWORD` via `secrets.compare_digest`
e devolve `OPERATOR_TOKEN` no corpo `{"token": "...", "tipo": "bearer"}`.

Todos os demais endpoints de `/operador` exigem `Authorization: Bearer <token>`.
A API recusa iniciar sem as três variáveis de autenticação (`OPERATOR_USER`,
`OPERATOR_PASSWORD`, `OPERATOR_TOKEN`) ou com banco não inicializado/migrado.

## Decisões técnicas e persistência

- **FastAPI + Pydantic**: tipagem estática, validação estrita e OpenAPI nativo.
- **Padrão State (`MaquinaState`)**: encapsula regras e transições dos quatro
  estados (`PRONTA`, `PREPARANDO`, `AGUARDANDO_LIMPEZA`, `MANUTENCAO`).
- **Padrão Repository (`MaquinaRepository`, `ProdutoRepository`, `EstoqueRepository`, `PedidoRepository`)**:
  isola SQL/ORM do domínio dentro de uma unidade de trabalho (`BEGIN IMMEDIATE`
  para escritas e `mode=ro` para leituras).
- **Aritmética monetária exata**: preços em centavos inteiros (`preco_centavos`),
  saldo e históricos manipulados com `Decimal` (sem `float` para cálculos financeiros).
- **Consulte [database/README.md](database/README.md)** para inicialização,
  migração de bancos legados e configurações (`DATABASE_PATH`,
  `DATABASE_TIMEOUT_SECONDS`, `CORS_ORIGINS`).
