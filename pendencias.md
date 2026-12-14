# Pendências e Checklist de Entrega

Atualizado após o merge de todas as branches de integração, implementação de
`cancelar_pedido`, adoção dos padrões **State** e **Repository**, correções do
relatório e validação ponta a ponta com SQLite real.

## 1. Serviços do cliente e do operador — Concluído

- [x] **Cardápio:** `produto_service.listar_produtos()` com preços em centavos, tempos de preparo e disponibilidade por receita/copo.
- [x] **Estado da máquina:** `status_service.obter_status()` retornando estado operacional e crédito persistidos, reconciliando preparos vencidos.
- [x] **Inserção de crédito:** `credito_service.adicionar_credito()` validando denominações exatas e limite de R$ 50,00.
- [x] **Troco:** `credito_service.devolver_troco()` zerando saldo e auditando `TROCO` na mesma transação.
- [x] **Criação de pedidos:** `pedido_service.criar_pedido()` debitando crédito e insumos atomicamente.
- [x] **Consulta de pedidos:** `pedido_service.consultar_pedido()` calculando conclusão por `previsao_termino` sem timer.
- [x] **Cancelamento:** `pedido_service.cancelar_pedido()` (RN05) estornando crédito, auditando `ESTORNO_CANCELAMENTO`, preservando insumos consumidos e retornando a `PRONTA`.
- [x] **Operador:** login, estoque, reabastecimento, alteração de preço, manutenção, limpeza e relatório implementados.

## 2. Integração de pedidos ao estado da máquina e limpeza — Concluído

- [x] Padrão **State** (`MaquinaState`) centralizando transições entre `PRONTA`, `PREPARANDO`, `AGUARDANDO_LIMPEZA` e `MANUTENCAO`.
- [x] Incremento único do contador até 30 preparos e bloqueio automático em `AGUARDANDO_LIMPEZA`.
- [x] Atomicidade sob concorrência em criação, conclusão repetida, troco e cancelamento (inclusive corrida no instante de vencimento).

## 3. Correções do relatório — Concluído

- [x] Normalização unificada entre `operator.py` e `relatorio_service.py` (datas sem fuso em UTC e intervalos mistos válidos aceitos).
- [x] Tratamento de `OverflowError` na conversão para UTC como erro de entrada (`HTTP 400`).
- [x] Filtro SQL por `unixepoch` com streaming de cursor e validação monetária apenas para vendas dentro do período (`PersistenciaError` em registros inválidos incluídos).
- [x] Testes HTTP adicionados para fusos mistos, extremos de `datetime` e registros inválidos dentro/fora do período.

## 4. Decisões de dados mantidas na entrega

- [x] Operações financeiras em `Decimal` e preços do cardápio em centavos inteiros (`preco_centavos`), sem cálculos em `float`.
- [x] Geração concorrente segura de IDs via `BEGIN IMMEDIATE` + `COALESCE(MAX(id), 0) + 1`.
- [x] Mantidos contratos acordados pelo grupo: alerta inclusivo (`quantidade_atual <= nivel_alerta`), quantidades inteiras no estoque e `pedido.criado_em` como referência temporal de vendas (sem migração histórica de `preco_cobrado`/`finalizado_em`, preservando compatibilidade com o schema e testes existentes).

## 5. Validação do sistema completo — Concluído

- [x] Fluxo completo ponta a ponta com SQLite real, concorrência, rollback, persistência entre reinicializações e relatório (235 testes aprovados, 94% de cobertura).
- [x] `README.md`, `DOCUMENTO_DE_PROJETO.md`, `RELATORIO_QUALIDADE.md`, docstrings (100%) e documentação `pdoc` atualizados.
- [x] `ruff check`, `ruff format --check` e `pip-audit` sem pendências.

## 6. Recomendações operacionais para implantação fora do ambiente local

- [ ] Inicializar um banco novo (`python -m app.repositories.database init`) ou migrar banco legado (`migrate`), sem reaplicar seed em banco populado.
- [ ] Configurar `DATABASE_PATH`, `OPERATOR_USER`, `OPERATOR_PASSWORD` e `OPERATOR_TOKEN` com segredos privados em produção.
- [ ] Configurar `CORS_ORIGINS` se houver front-end em outra origem e publicar atrás de proxy reverso com HTTPS e *rate limiting* em `/operador/login`.
