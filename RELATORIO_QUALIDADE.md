# Relatório de Qualidade — API REST Máquina de Café

Este relatório consolida os resultados de testes automatizados, cobertura de código, análise estática e correções de qualidade realizadas sobre a versão final integrada na branch `main`.

## 1. Cobertura de Testes Automatizados

A suíte foi executada com **Python 3.12.10**, **pytest 9.0.3** e **coverage 7.18.0**, abrangendo testes unitários, testes de controller isolados com mocks (`TestClient`) e testes de integração caixa-preta ponta a ponta contra SQLite real (incluindo concorrência, rollback e reinicialização da API):

- **Resultado da suíte:** **235 testes aprovados, 0 falhas** (`10.09s`).
- **Cobertura total do pacote `app/`:** **94%** (`1.228` instruções executáveis, `69` não cobertas — **19 pontos percentuais acima do mínimo de 75%**).

| Camada / Módulo | Instruções | Cobertura | Observação |
| --- | ---: | ---: | --- |
| `app/main.py` e `app/api/*` (`client.py`, `operator.py`, `deps.py`, `responses.py`) | 146 | **100%** | Rotas, autenticação Bearer, validação HTTP 400 e handlers globais |
| `app/schemas/*` (`credito`, `pedido`, `produto`, `status`, `estoque`, `operador`, `relatorio`, `erro`) | 144 | **100%** | DTOs Pydantic e validadores estritos |
| `app/core/*` (`config.py`, `exceptions.py`, `modelos.py`, `valores.py`) | 176 | **99%** | Apenas 1 linha defensiva de fallback em `valores.py` |
| `app/services/credito_service.py`, `produto_service.py`, `relatorio_service.py`, `status_service.py`, `maquina_state.py` | 163 | **100%** | Regras RN01, RN06, RN10, RN12 e transições de estado |
| `app/services/operador_service.py` | 41 | **98%** | Autenticação, manutenção e limpeza (RN07, RN08, RN11) |
| `app/services/maquina_service.py` e `pedido_service.py` | 142 | **93%** | Preparo, reconciliação sem timer e cancelamento (RN02–RN05) |
| `app/services/estoque_service.py` | 50 | **92%** | Estoque e reabastecimento (RN09) |
| `app/repositories/estoque_repository.py` e `produto_repository.py` | 45 | **100%** | Consultas e atualizações de estoque e cardápio |
| `app/repositories/pedido_repository.py` e `maquina_repository.py` | 81 | **90%** | Persistência de pedidos, estornos e filtro temporal em UTC |
| `app/repositories/database.py` e `conversores.py` | 99 | **82%** | CLI `init`/`migrate` e conversões defensivas |
| `app/repositories/operador_repository.py` | 124 | **78%** | Unidade de trabalho + fachada de compatibilidade |
| **Total (`app/`)** | **1.228** | **94%** | **235 testes aprovados** |

### Critérios de Teste Funcional / Caixa-Preta Cobertos
- **Particionamento e valores limite:** denominações exatas de crédito (`0.50` a `20.00`), teto de `R$ 50,00`, açúcar `0..3` (rejeitando `<0`, `>3` e booleanos), capacidade máxima e alerta de nível baixo (`atual <= nivel_alerta`), IDs nos limites de 64 bits (`1..2^63-1`), 30º preparo bloqueando em `AGUARDANDO_LIMPEZA` e limpeza zerando contador.
- **Fluxo temporal, concorrência e integridade:** reconciliação sem timer por `previsao_termino`, estorno de cancelamento preservando preço histórico e mantendo insumos consumidos, corrida entre cancelamento/conclusão/troco sob `ThreadPoolExecutor`, rollback por triggers de falha e persistência entre reinicializações de `TestClient(app)`.
- **Limites do relatório (RN12):** mistura de datas com/sem fuso horário, overflow de `datetime` na conversão para UTC tratado como HTTP 400, exclusão em SQL via `unixepoch` antes da conversão monetária de registros fora do período e detecção de valores/datas corrompidos dentro do período como HTTP 500.

## 2. Análise Estática e Métricas de Código

As verificações estáticas foram executadas após a última alteração de código:

| Verificação / Métrica | Ferramenta | Resultado |
| --- | --- | --- |
| Lint (imports, bugs comuns, variáveis não usadas — `E4, E7, E9, F, I, B`) | `ruff check app tests` | **0 avisos / 0 erros** |
| Formatação padronizada (largura máx. 100) | `ruff format --check app tests` | **48 arquivos em conformidade** |
| Auditoria de vulnerabilidades nas dependências fixadas | `pip-audit -r constraints.txt --no-deps --disable-pip` | **0 vulnerabilidades conhecidas** (após atualização de `filelock==4.3.0`) |
| Tamanho da base (`app/`) | AST Python (`39` módulos) | **2.822 linhas efetivas**, `64` classes, `137` funções |
| Complexidade ciclomática | AST Python (`app/`) | **Média: 2,16** \| **Máxima: 10** (`database.py:migrar`) |
| Documentação em código | AST Python (`app/`) | **201 / 201 definições documentadas (100,0%)** |

## 3. Code Smells e Defeitos Corrigidos na Integração

1. **Acoplamento de persistência (God Class):** `OperadorRepository` concentrava regras SQL de máquina, produtos, estoque e pedidos. Foi refatorado em quatro repositórios coesos (`MaquinaRepository`, `ProdutoRepository`, `EstoqueRepository`, `PedidoRepository`) mantendo compatibilidade na unidade de trabalho.
2. **Condicionais repetidas de estado:** Regras de transição e guarda dos 4 estados estavam replicadas entre serviços; foram consolidadas no padrão **State** (`MaquinaState`).
3. **Bug de fuso horário e overflow no relatório:** `app/api/operator.py` rejeitava intervalos válidos misturando datas naive e aware (`TypeError`), e `normalizar_utc` lançava `OverflowError` (HTTP 500) em datas extremas; ambos unificados em `validar_periodo` retornando HTTP 400.
4. **Conversão prematura no relatório:** `listar_pedidos_concluidos` carregava todo o histórico e convertia `preco_cobrado` antes do filtro temporal; substituído por iteração em cursor com filtro SQL `unixepoch` e validação monetária apenas nos registros do período.
5. **Coerção implícita e validação de entrada:** `PedidoRequest` aceitava `True`/`False` como `1`, `credito_service.adicionar_credito` falhava com `AttributeError` ao receber `int`/`float` direto e `pedido_service.consultar_pedido` propagava `ValueError` em ID inválido em vez de `OperacaoInvalidaError`.
6. **Lint, encoding e vulnerabilidade em dependência:** Corrigidos imports desorganizados da branch `feat/fluxo-cliente-2-collumn`, definido `encoding="utf-8"` explícito na leitura dos SQLs de inicialização no Windows e atualizado `filelock` para `4.3.0` em `constraints.txt`.
