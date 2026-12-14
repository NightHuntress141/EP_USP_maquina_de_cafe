# Implementa `GET /status`, `POST /troco` e `GET /pedidos/{id}`

## Referência

- PR: https://github.com/NightHuntress141/EP_USP_maquina_de_cafe
- Branch desta implementação: `feat/fuxo-cliente-2-collumn`, criada de
  `feat/fuxo-cliente`
- Base: `feat/fuxo-cliente`
- Depende de: [#4 — Implementa serviços do operador e corrige arquitetura e segurança](https://github.com/NightHuntress141/EP_USP_maquina_de_cafe/pull/4)
  e da branch que introduziu `maquina_service.concluir_preparo_vencido`.

## Escopo

Implementa três serviços do cliente que estavam como `NotImplementedError`:

| Rota | Serviço | Regras |
| --- | --- | --- |
| `GET /status` | `status_service.obter_status` | RN04, RN07 |
| `POST /troco` | `credito_service.devolver_troco` | RN06 |
| `GET /pedidos/{id}` | `pedido_service.consultar_pedido` | RN04, RN07 |

Fora do escopo: `POST /credito`, `POST /pedidos` e `POST /pedidos/{id}/cancelar`.

Não houve alteração em `app/api/client.py`, nos schemas (`app/schemas/*`), em
`maquina_service.py` nem no `schema.sql`. Os contratos HTTP documentados no Swagger
continuam os mesmos.

## Mudanças

### M1: Tipo de domínio `PedidoPersistido` (`app/core/modelos.py`)

- O que foi feito: adicionado o `TypedDict` `PedidoPersistido`, com os campos `id`,
  `produto`, `acucar`, `status`, `preco_cobrado: Decimal` e
  `previsao_termino: datetime`.
- Motivo: o repositório devolve tipos de domínio independentes de SQLite, o mesmo
  padrão de `Maquina`, `Ingrediente` e `PedidoConcluido`.

### M2: Consulta de pedido no repositório (`app/repositories/operador_repository.py`)

- O que foi feito: adicionado o método `obter_pedido(pedido_id) -> PedidoPersistido | None`.
- Comportamento:
  - faz um `JOIN` entre `pedido` e `produto` para devolver o nome da bebida;
  - mapeia a coluna `acucar_porcoes` para o campo `acucar` do domínio;
  - lê `preco_cobrado` com `Decimal(str(...))`, sem propagar a representação binária
    que o SQLite usa para `NUMERIC`;
  - converte `previsao_termino` com `_converter_data` e depois `normalizar_utc`, para
    que a data sempre tenha fuso e possa ser comparada em UTC.
- Motivo: era o único acesso a dados que faltava para as três rotas. As demais
  operações (`obter_maquina`, `obter_credito`, `atualizar_credito`,
  `registrar_movimento_credito`, `obter_preparo_atual`, `registrar_conclusao`) já
  existiam e foram reaproveitadas.

### M3: `GET /status` (`app/services/status_service.py`)

- O que foi feito: `obter_status()` chama primeiro
  `maquina_service.concluir_preparo_vencido()`. Depois lê o estado e o crédito em uma
  única `transacao_leitura()`.
- Motivo: pela RN04, a máquina volta a `PRONTA` ao fim do preparo. Sem a conclusão
  feita durante a consulta, o estado ficaria `PREPARANDO` até alguém consultar o
  pedido. Quando o contador atinge 30, a máquina passa a `AGUARDANDO_LIMPEZA` (RN07).
  Essa regra é a que já está em `maquina_service`.
- Resposta: `{"estado": EstadoMaquina, "credito": float}`, no formato de `StatusResponse`.

### M4: `POST /troco` (`app/services/credito_service.py`)

- O que foi feito: `devolver_troco()` roda em uma `transacao()` (`BEGIN IMMEDIATE`) e
  executa três passos:
  1. lê o crédito;
  2. se o crédito for maior que zero, zera o saldo;
  3. ainda nesse caso, registra um movimento `TROCO` em `movimento_credito`.
- Comportamento:
  - aceito em qualquer estado da máquina, porque a RN06 permite o troco "a qualquer
    momento";
  - com crédito zero, devolve `0.0` e não grava movimento, pois o schema exige
    `CHECK (valor > 0)`;
  - a leitura e a escrita acontecem na mesma transação de escrita, o que impede que
    duas requisições simultâneas devolvam o mesmo saldo.
- Resposta: `{"valor_devolvido": float, "credito": 0.0}`, no formato de `TrocoResponse`.

### M5: `GET /pedidos/{id}` (`app/services/pedido_service.py`)

- O que foi feito: `consultar_pedido(pedido_id)` executa quatro passos:
  1. valida o ID com `validar_id`;
  2. conclui um preparo vencido;
  3. lê o pedido e o crédito em uma `transacao_leitura()`;
  4. lança `PedidoNaoEncontradoError` (404) se o pedido não existir.
- Comportamento:
  - o status devolvido é o que está persistido. Como a conclusão roda antes da
    leitura, um pedido cujo término previsto já passou é devolvido como `CONCLUIDO`;
  - `previsao_termino` vem `null` para pedidos `CANCELADO` e com a data prevista nos
    demais casos;
  - `credito_restante` mostra o crédito atual da máquina.
- Resposta: no formato de `PedidoResponse`.

## Decisões de contrato tomadas nesta entrega

| Tema | Decisão | Justificativa |
| --- | --- | --- |
| Conclusão do preparo | Reaproveita `maquina_service.concluir_preparo_vencido()` em vez de criar uma lógica nova | Evita duplicar a regra RN04/RN07 que o `criar_pedido` já usa |
| Transações | A conclusão roda em uma transação própria e já confirmada. A leitura usa `transacao_leitura()` (`mode=ro`) | Segue o comportamento documentado em `maquina_service` ("A conclusão é persistida mesmo quando a nova operação for recusada") e o padrão de `listar_produtos` |
| `GET /status` grava no banco | Sim, quando há um preparo vencido | Sem isso, a RN04 não é atendida. O diagrama de arquitetura deve passar a marcar `/status` como "CONSULTA / ALTERA BD" |
| Troco por estado | Sem bloqueio por estado | RN06: "a qualquer momento" |
| Auditoria do troco | Só grava movimento quando o valor é maior que zero | `movimento_credito.valor` tem `CHECK (valor > 0)` |
| `previsao_termino` em pedido cancelado | `null` | O schema define o campo como "quando aplicável" |
| Dinheiro | `Decimal` na leitura e `float` na resposta | Mesmo padrão dos demais DTOs de resposta |
| Nomes dos campos | snake_case (`valor_devolvido`, `credito_restante`) | O enunciado aceita outros nomes, desde que documentados no Swagger. Os exemplos do enunciado usam camelCase |

- **Nome do repositório.** O `OperadorRepository` passou a atender também o fluxo do
  cliente. O diagrama mostra repositórios separados (`PedidoRepository`,
  `MaquinaRepository` etc.). Antes da entrega, alinhar o diagrama ao código ou
  renomear a classe, porque o enunciado exige coerência entre os dois.

