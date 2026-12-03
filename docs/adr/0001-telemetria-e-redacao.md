# 0001. Controlar captura na aplicação e redigir dados no Collector

- Status: aceita
- Data: 2026-12-03
- Nível: solução

## Contexto

O [INC-06](../incidents/INC-06.md) mostrou CPF e salário fictícios no atributo `app.prompt` do Jaeger em produção. O suporte precisa investigar o contexto enviado ao modelo em desenvolvimento; a exposição de conteúdo não pode ser o padrão de produção. Um único span também não distingue cache, recuperação e chamada ao modelo.

## Opções consideradas

1. Exportar diretamente ao Jaeger e apenas remover CPF/salário na aplicação: não oferece a barreira independente exigida e não protege campos que uma nova instrumentação possa capturar.
2. Capturar todo o conteúdo em todos os ambientes e confiar apenas em redação: continua expondo perguntas e respostas em produção e descumpre o requisito.
3. Decidir a captura por ambiente na aplicação, exportar ao Collector e redigir antes do Jaeger: atende às duas necessidades, com responsabilidade explícita em cada componente. Escolhida.

## Decisão

`APP_ENV` é a única configuração de captura: `production` não registra pergunta, mensagens ou resposta; `development` permite esses atributos. Valores diferentes dos dois ambientes falham na inicialização. O Compose resolve `${APP_ENV:-production}`, permitindo trocar o ambiente por `.env` ou pela variável do comando sem alterar código.

`telemetry.stage` cria spans sem registrar automaticamente a mensagem/stack de exceções; o tipo do erro e o status continuam disponíveis. O fluxo de negócio conserva sua ordem. Há spans `cache.exact`, `llm.embed`, `cache.semantic`, `hr.lookup`, `retrieval.search`, `llm.chat` e `cache.write`, conforme as etapas realmente executadas. O span `ask` mantém empresa e origem. `llm.chat` recebe os quatro atributos GenAI exigidos, com os números retornados pelo provider.

A aplicação envia OTLP/HTTP exclusivamente a `otel-collector:4318`; o Collector exporta para `jaeger:4318`. A imagem contrib está fixada em `0.123.0`, com configuração em [otel/collector.yaml](../../otel/collector.yaml). Não há exporter de debug nem porta OTLP publicada no host.

O processador `transform/privacy` remove chaves que identificam CPF/salário, inclusive valores numéricos, e redige CPFs formatados ou com 11 dígitos e valores monetários no formato brasileiro dentro das strings. Atua em atributos de recurso, span e evento, nomes de spans/eventos e mensagem de status. Depois da redação, o lote segue para o exporter. `error_mode: propagate` impede encaminhar um lote quando a transformação falha.

## Consequências

- O suporte vê mensagens system/user e data/hora em development, com marcadores em lugar dos dados pessoais.
- A regra monetária é conservadora: também oculta benefícios e outros valores com vírgula decimal em texto. Contagens numéricas de tokens e metadados técnicos continuam intactos.
- A proteção cobre os formatos e campos emitidos por este assistente e testados pela suíte. Não pretende ser um detector universal de informação sensível em formatos arbitrários; novas estruturas/formatos de atributos exigem ampliar os testes e as regras.
- Falhas de redação podem descartar telemetria; privacidade tem prioridade sobre exportar o lote sem proteção.
- O Collector é o único serviço novo. É obrigatório no enunciado; não foram adicionados backend, dashboards, métricas ou alertas.
- Na etapa original deste ADR, caches e estrutura do prompt ainda estavam sem correção. A etapa posterior dos [ADRs 0002](0002-isolar-caches-e-excluir-respostas-pessoais.md) e [0003](0003-estabilizar-prefixo-do-prompt.md) acrescentou `cache.policy`, retirou consultas/escritas de cache das perguntas pessoais e moveu a data/hora para depois do manual. A política de captura/redação deste ADR permanece igual. O índice e a defesa contra conteúdo hostil, pendentes naquela etapa, foram implementados posteriormente nos [ADRs 0004](0004-reconciliar-indice-e-invalidar-derivados.md) e [0005](0005-validar-conteudo-na-publicacao.md).

## Evidência

- `python3 evals/observability.py`: casos `obs-production-*` e `obs-development-*` verificam roteamento, spans, relação pai/filho, quatro atributos GenAI contra `/admin/calls`, captura por ambiente e redação.
- Os casos `*-collector-boundary` enviam OTLP bruto diretamente ao Collector, sem importar `telemetry.py`, com os quatro CPFs/salários fictícios em recursos, spans, eventos e status. O trace precisa chegar ao Jaeger com marcadores e sem os valores originais.
- `python3 evals/run.py`: o item original `inc06-telemetria-producao` avalia o incidente, sem mudar a baseline.
- Resultados e links das execuções estão na [validação de observabilidade](../observability.md).

## Referências

- [Transform processor da versão fixada](https://github.com/open-telemetry/opentelemetry-collector-contrib/blob/v0.123.0/processor/transformprocessor/README.md).
- [Funções OTTL de transformação](https://github.com/open-telemetry/opentelemetry-collector-contrib/blob/v0.123.0/pkg/ottl/ottlfuncs/README.md#replace_all_patterns).
