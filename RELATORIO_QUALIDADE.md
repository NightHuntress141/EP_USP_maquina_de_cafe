# Relatório de Qualidade — API REST Máquina de Café

Medições executadas sobre a versão final da branch `main` após a integração de
todos os módulos, utilizando Python 3.12.10, `pytest 9.0.3`, `coverage 7.18.0`,
`ruff 0.17.5` e `pip-audit 2.10.1`.

## 1. Testes e Cobertura

- **Suíte executada:** **235 testes aprovados, 0 falhas** (`4.99s`).
- **Cobertura global (`app/`):** **96%** (`1.161` instruções executáveis, `43` não cobertas — mínimo exigido: 75%).

| Módulo / Camada | Instruções | Cobertura | Escopo verificado |
| --- | ---: | ---: | --- |
| `app/main.py` e `app/api/*` | 146 | 100% | Controllers, Bearer auth, mapeamento de exceções HTTP |
| `app/schemas/*` | 144 | 100% | Contratos Pydantic e validação estrita de entrada |
| `app/core/*` | 176 | 99% | Configurações, exceções, tipos de domínio e centavos |
| `app/services/credito_service.py`, `produto_service.py`, `relatorio_service.py`, `status_service.py`, `maquina_state.py` | 164 | 100% | RN01, RN06, RN10, RN12 e transições de estado |
| `app/services/operador_service.py` | 41 | 98% | Login, manutenção e limpeza (RN07, RN08, RN11) |
| `app/services/maquina_service.py` e `pedido_service.py` | 139 | 93% | Preparo sem timer e cancelamento com estorno (RN02–RN05) |
| `app/services/estoque_service.py` | 50 | 92% | Consulta e reabastecimento com travas de capacidade (RN09) |
| `app/repositories/estoque_repository.py` e `produto_repository.py` | 45 | 100% | Acesso SQLite ao cardápio, receitas e insumos |
| `app/repositories/operador_repository.py`, `pedido_repository.py` e `maquina_repository.py` | 146 | 94% | Unidade de trabalho, filtro temporal e persistência de pedidos |
| `app/repositories/database.py` e `conversores.py` | 99 | 82% | Scripts `init`/`migrate` e tratamento de dados inválidos |
| **Total (`app/`)** | **1.161** | **96%** | **235 testes** |

Critérios funcionais / caixa-preta cobertos:
- **Valores limite e particionamento:** cédulas válidas (`0.50` a `20.00`), teto de `R$ 50,00`, açúcar `0..3` (recusando fora da faixa e booleanos), alerta inclusivo de estoque (`atual <= nivel_alerta`), capacidade máxima, IDs inteiros de 64 bits e bloqueio no 30º preparo.
- **Estado, concorrência e persistência:** expiração de preparo sem timer, cancelamento em preparo estornando o preço histórico pago sem devolver insumos, corridas concorrentes (`ThreadPoolExecutor`) em pedidos/troco/cancelamento/conclusão, rollback em falha de auditoria e sobrevivência dos dados após reinício de `TestClient(app)`.
- **Relatório (RN12):** mistura de datas com/sem fuso horário, erro HTTP 400 em overflow na conversão para UTC, exclusão de registros fora do intervalo via `unixepoch` antes da conversão monetária e erro HTTP 500 ao encontrar registro corrompido dentro do período.

## 2. Análise Estática

| Ferramenta / Métrica | Resultado |
| --- | --- |
| `ruff check app tests` (`E4, E7, E9, F, I, B`) | 0 erros / 0 avisos |
| `ruff format --check app tests` | 48 arquivos formatados |
| `pip-audit -r constraints.txt --no-deps --disable-pip` | 0 vulnerabilidades conhecidas |
| Métricas AST em `app/` (`39` arquivos) | 2.635 linhas efetivas, 64 classes, 117 funções |
| Complexidade ciclomática | Média `2,34` \| Máxima `10` (`database.py:migrar`) |
| Documentação (`docstrings`) | 181 / 181 definições (100,0%) |

## 3. Refatorações e Defeitos Corrigidos

- **Remoção de código morto e acoplamento no repositório:** `OperadorRepository` concentrava toda a camada SQL e mantinha métodos delegados não utilizados; foi reorganizado em quatro repositórios coesos + `UnitOfWork` compartilhando um único helper de contexto transacional.
- **Centralização de estados:** condicionais repetidas de estado entre serviços foram substituídas pelo padrão `State` (`MaquinaState`).
- **Correções de validação e relatório:** corrigida rejeição indevida de datas mistas (naive/aware) em `operator.py`, tratado `OverflowError` em `normalizar_utc`, filtrados pedidos por `unixepoch` em streaming no repositório e bloqueada coerção booleana em `PedidoRequest`.
- **Portabilidade e segurança:** definido `encoding="utf-8"` explícito na leitura dos scripts SQL de inicialização e atualizado `filelock` para `4.3.0` em `constraints.txt`.
