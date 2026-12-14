# Documento de Projeto — API REST Máquina de Café

## 1. Arquitetura em Camadas

O sistema segue uma arquitetura em três camadas para desacoplar o protocolo HTTP,
as regras de negócio (RN01–RN12) e a persistência em SQLite:

1. **API / Controllers (`app/api/`, `app/schemas/`, `app/main.py`):**
   - `client.py` expõe os endpoints públicos do cliente e `operator.py` os do operador protegidos por `get_current_operator` (`deps.py`).
   - Os DTOs Pydantic validam tipos e limites de entrada antes de acionar o domínio; handlers em `main.py` convertem exceções `BusinessError` e erros de validação no formato `{"erro", "mensagem"}`.
2. **Serviços / Domínio (`app/services/`):**
   - Coordenam regras de negócio, cálculos financeiros com `Decimal`, reconciliação de preparo sem timer (`maquina_service.py`) e transições de estado (`maquina_state.py`).
3. **Persistência (`app/repositories/`):**
   - Isola o SQLite em quatro repositórios (`MaquinaRepository`, `ProdutoRepository`, `EstoqueRepository`, `PedidoRepository`) compartilhando a mesma conexão através de `UnitOfWork` (`operador_repository.py`).
   - Escritas usam `BEGIN IMMEDIATE` para serializar concorrência e evitar duplicação de IDs ou débitos simultâneos; leituras usam conexão `mode=ro` em transação única de snapshot.

## 2. Decisões sobre Padrões de Projeto

### State (`app/services/maquina_state.py`)

- **Problema:** As operações da máquina dependem diretamente do estado atual (`PRONTA`, `PREPARANDO`, `AGUARDANDO_LIMPEZA`, `MANUTENCAO`). Checagens `if/elif` replicadas em múltiplos serviços dificultavam a manutenção de regras cruzadas (como retorno condicional de `MANUTENCAO` para `AGUARDANDO_LIMPEZA` quando `preparos_desde_limpeza >= 30`).
- **Solução adotada:** Criação da interface `MaquinaState` com quatro estados concretos (`ProntaState`, `PreparandoState`, `AguardandoLimpezaState`, `ManutencaoState`) e o ponto único de resolução `obter_estado_maquina(estado)`.
- **Benefícios e custos:** Centraliza as invariantes em um módulo pequeno e coeso, reduzindo risco de estados inválidos e permitindo testes unitários diretos por estado; em contrapartida, introduz quatro classes curtas e um nível extra de despacho.

### Repository + Unit of Work (`app/repositories/`)

- **Problema:** Operações como criar ou cancelar um pedido alteram múltiplas tabelas (`pedido`, `maquina`, `ingrediente`, `movimento_credito`) na mesma transação. Misturar SQL nos serviços acoplaria a lógica de domínio ao SQLite.
- **Solução adotada:** Repositórios específicos por entidade (`MaquinaRepository`, `ProdutoRepository`, `EstoqueRepository`, `PedidoRepository`) agregados pelo `UnitOfWork` (`transacao` e `transacao_leitura`).
- **Benefícios e custos:** Mantém o SQL confinado à camada de persistência, garante rollback automático em falhas e facilita testes integrados e regressões de concorrência; exige conversão explícita entre `sqlite3.Row` e modelos de domínio (`conversores.py`, `modelos.py`).

### Alternativas não aplicadas

- **Interfaces abstratas (ABCs) para cada repositório e Strategy para preços/preparo:** Como o projeto utiliza exclusivamente SQLite e todas as bebidas seguem preço unitário em centavos com variação apenas de açúcar (0–3 porções sem custo), adicionar abstrações extras ou políticas polimórficas traria complexidade sem benefício prático ao escopo da disciplina.

## 3. Diagrama de Componentes

```mermaid
flowchart TB
    User["Cliente / Operador (Swagger, Postman, curl)"] --> Main["app.main (FastAPI / Exception Handlers)"]
    Main --> ClientAPI["client.py (Rotas Cliente)"]
    Main --> OpAPI["operator.py (Rotas Operador)"]
    OpAPI --> Auth["deps.py (Bearer Auth)"]

    ClientAPI --> CredSvc["credito_service"]
    ClientAPI --> PedSvc["pedido_service"]
    ClientAPI --> ProdSvc["produto_service"]
    ClientAPI --> StatSvc["status_service"]

    OpAPI --> OpSvc["operador_service"]
    OpAPI --> EstSvc["estoque_service"]
    OpAPI --> RelSvc["relatorio_service"]
    OpAPI --> ProdSvc

    CredSvc --> MaqSvc["maquina_service"]
    PedSvc --> MaqSvc
    StatSvc --> MaqSvc
    OpSvc --> MaqSvc

    MaqSvc --> State["MaquinaState (State)\nPronta | Preparando | AguardandoLimpeza | Manutencao"]
    OpSvc --> State
    EstSvc --> State
    PedSvc --> State
    CredSvc --> State

    CredSvc --> UoW["UnitOfWork (transacao / transacao_leitura)"]
    PedSvc --> UoW
    ProdSvc --> UoW
    StatSvc --> UoW
    OpSvc --> UoW
    EstSvc --> UoW
    RelSvc --> UoW
    MaqSvc --> UoW

    UoW --> MaqRepo["MaquinaRepository"]
    UoW --> ProdRepo["ProdutoRepository"]
    UoW --> EstRepo["EstoqueRepository"]
    UoW --> PedRepo["PedidoRepository"]

    MaqRepo --> SQLite[("SQLite (maquina.db)")]
    ProdRepo --> SQLite
    EstRepo --> SQLite
    PedRepo --> SQLite
```
