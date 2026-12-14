# Documento de Projeto — API REST Máquina de Café

## 1. Visão Geral da Arquitetura

A aplicação foi estruturada em **três camadas** com separação explícita de responsabilidades, atendendo aos requisitos de engenharia da disciplina e mantendo a lógica de negócio desacoplada de HTTP e SQLite:

1. **Camada de API / Controllers (`app/api/`, `app/schemas/`, `app/main.py`):**
   - Recebe requisições HTTP, valida DTOs com Pydantic (`strict=True` e validadores específicos), exige autenticação Bearer via dependência `get_current_operator` (`app/api/deps.py`) nas rotas administrativas e traduz exceções de domínio (`BusinessError`) em códigos HTTP padronizados (`{"erro", "mensagem"}`).
   - Nenhuma regra de negócio ou consulta SQL reside nos controllers (`client.py` e `operator.py`).
2. **Camada de Serviços / Domínio (`app/services/`):**
   - Coordena as regras **RN01–RN12** entre cliente e operador (`credito_service`, `pedido_service`, `produto_service`, `status_service`, `operador_service`, `estoque_service`, `relatorio_service` e `maquina_service`).
   - Aplica a máquina de estados operacional por meio do padrão **State** (`app/services/maquina_state.py`) e mantém todas as operações financeiras em `Decimal`/centavos inteiros.
3. **Camada de Persistência / Repositórios (`app/repositories/`):**
   - Isola comandos SQLite em repositórios por agregado (`MaquinaRepository`, `ProdutoRepository`, `EstoqueRepository` e `PedidoRepository`), coordenados por uma unidade de trabalho (`OperadorRepository` / `transacao` / `transacao_leitura` em `operador_repository.py`).
   - Escritas usam `BEGIN IMMEDIATE` com geração segura de IDs e rollback automático; leituras usam conexão `mode=ro` em transação única de snapshot.

---

## 2. Decisões sobre Padrões de Projeto

### 2.1 Padrão State (`app/services/maquina_state.py`)

- **Problema identificado:** Os quatro estados da máquina (`PRONTA`, `PREPARANDO`, `AGUARDANDO_LIMPEZA` e `MANUTENCAO`) impõem restrições diferentes para crédito, criação e cancelamento de pedidos, entrada/saída de manutenção, limpeza e reabastecimento. Com condicionais `if/elif` espalhadas pelos serviços, adicionar ou revisar transições aumenta o acoplamento e o risco de divergência entre regras (por exemplo, esquecer que `SAIR` da manutenção deve retornar `AGUARDANDO_LIMPEZA` quando `preparos_desde_limpeza >= 30`).
- **Padrão aplicado:** **State**, composto pela classe abstrata `MaquinaState`, quatro estados concretos (`ProntaState`, `PreparandoState`, `AguardandoLimpezaState`, `ManutencaoState`) e o despachante `obter_estado_maquina(estado)`. Cada estado define explicitamente quais operações aceita e quais erros lança (`MaquinaOcupadaError` 409, `MaquinaIndisponivelError` 503 ou `EstadoInvalidoError` 409).
- **Benefícios:** Centraliza todas as transições e invariantes em um módulo coeso (54 linhas efetivas), facilita testes unitários exaustivos por estado (100% de cobertura) e evita duplicação entre `maquina_service`, `operador_service`, `estoque_service` e `pedido_service`.
- **Custos e complexidades:** Introduz quatro pequenas classes concretas e um nível adicional de indireção para consultar o comportamento do estado atual.

### 2.2 Padrão Repository + Unidade de Trabalho (`app/repositories/`)

- **Problema identificado:** Misturar SQL diretamente nos serviços acoplaria as regras de negócio ao SQLite e dificultaria transações atômicas envolvendo múltiplas tabelas (como criar um pedido debitando crédito, reduzindo estoque, inserindo `pedido` e registrando `movimento_credito` juntos, ou cancelar um pedido estornando crédito e mantendo insumos consumidos).
- **Padrão aplicado:** **Repository** especializado por domínio (`MaquinaRepository`, `ProdutoRepository`, `EstoqueRepository`, `PedidoRepository`) combinado com **Unit of Work** (`transacao` e `transacao_leitura` em `OperadorRepository`).
- **Benefícios:** Isola SQL, conversões de `Decimal`/UTC (`conversores.py`) e tratamento de indisponibilidade/erros internos (`BancoIndisponivelError` 503 e `PersistenciaError` 500); garante atomicidade e serialização de escritas sob concorrência (`BEGIN IMMEDIATE`).
- **Custos e complexidades:** Exige manutenção de classes de repositório e modelos intermediários (`Maquina`, `Ingrediente`, `PedidoPersistido`, `PedidoConcluido`), além da fachada `OperadorRepository` para compatibilidade com chamadas legadas.

### 2.3 Padrões considerados e não aplicados (justificativa de escopo)

- **Strategy para cálculo de preço/preparo e Interfaces ABC para todos os repositórios:** Não há múltiplas políticas de cobrança (descontos dinâmicos, taxas variáveis ou receitas customizáveis fora as 0–3 porções de açúcar sem custo) nem previsão de múltiplos bancos simultâneos no escopo do projeto. Criar hierarquias abstratas extras para cada repositório ou política adicionaria complexidade acidental sem ganho prático; a separação atual em funções/serviços e repositórios concretos já atende aos testes e à manutenibilidade exigidos.

---

## 3. Diagrama de Componentes e Classes

```mermaid
flowchart TB
    Client["Cliente / Operador (Swagger / Postman / curl)"] --> Main["app.main (FastAPI, CORS, Exception Handlers)"]
    Main --> CC["client.py (Rotas Públicas)"]
    Main --> OC["operator.py (Rotas /operador/*)"]
    OC --> Auth["deps.py (get_current_operator — Bearer)"]

    CC --> CS["credito_service"]
    CC --> PS["pedido_service"]
    CC --> PrS["produto_service"]
    CC --> SS["status_service"]

    OC --> OS["operador_service"]
    OC --> ES["estoque_service"]
    OC --> RS["relatorio_service"]
    OC --> PrS

    CS --> MS["maquina_service"]
    PS --> MS
    SS --> MS
    OS --> MS

    MS --> State["MaquinaState (State Pattern)\nProntaState | PreparandoState\nAguardandoLimpezaState | ManutencaoState"]
    OS --> State
    ES --> State
    PS --> State

    CS --> UoW["OperadorRepository (Unit of Work: transacao / transacao_leitura)"]
    PS --> UoW
    PrS --> UoW
    SS --> UoW
    OS --> UoW
    ES --> UoW
    RS --> UoW
    MS --> UoW

    UoW --> MR["MaquinaRepository"]
    UoW --> PR["ProdutoRepository"]
    UoW --> ER["EstoqueRepository"]
    UoW --> PeR["PedidoRepository"]

    MR --> DB[("SQLite (maquina.db)")]
    PR --> DB
    ER --> DB
    PeR --> DB
```
