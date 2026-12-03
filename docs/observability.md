# Validação da observabilidade — 03/12/2026

Este é o registro histórico da etapa de observabilidade, anterior às correções de cache. Os resultados posteriores, com `cache.policy` e bypass de perguntas pessoais, estão na [validação dos caches](caches.md). Os relatórios JSON desta etapa foram preservados.

## Escopo implementado

Somente observabilidade/INC-06, após a tag local `v1-baseline` (`3f9ecb15a80406b3579c45d971aa8d2ad74e9a11`). Não houve correção de política de cache, índice, estrutura do prompt de negócio ou defesa contra conteúdo hostil. Não houve publicação, entrega ou alteração da baseline.

- [Collector](../otel/collector.yaml): recebe OTLP/HTTP interno, redige dados e exporta ao Jaeger.
- [Configuração da aplicação](../app/assistant/config.py) e [Compose](../compose.yaml): `APP_ENV` controla a captura; endpoint aponta ao Collector.
- [Instrumentação das etapas](../app/assistant/main.py) e [chamadas ao provider](../app/assistant/llm.py): spans e atributos GenAI.
- [Política de captura](../app/assistant/telemetry.py): conteúdo somente em development; erros técnicos sem mensagem/stack automático.
- [ADR 0001](adr/0001-telemetria-e-redacao.md): alternativas, decisão, consequências e limites.

## Execução reproduzível

Na raiz, no WSL/Linux:

```bash
docker compose -p desafio-12-arquitetura-confiavel up -d --build --wait
docker compose -p desafio-12-arquitetura-confiavel exec -T otel-collector \
  /otelcol-contrib validate --config=/etc/otelcol-contrib/config.yaml
python3 evals/observability.py
python3 evals/run.py
```

O comando de validação do Collector terminou com saída 0. Os dois roteiros recriam o Compose descartável deste projeto, inclusive seu volume. Não alteram `evals/baselines/v1-baseline.json`. As imagens já devem estar construídas; nenhum serviço externo de IA é usado.

Para investigação manual sem limpar os dados:

```bash
APP_ENV=development docker compose -p desafio-12-arquitetura-confiavel up -d --force-recreate --wait app
# Fazer uma pergunta que chegue ao modelo e consultar http://localhost:16686.
APP_ENV=production docker compose -p desafio-12-arquitetura-confiavel up -d --force-recreate --wait app
```

A aplicação volta a production ao final do teste específico. Traces antigos conservam seu ambiente de captura; a suíte geral recria o ambiente ao terminar e deixa o banco/Jaeger no estado inicial.

## Resultado dos testes específicos

[Relatório JSON](../evals/reports/observability-20261203T185906348389Z.json) e [log dos ambientes](../evals/reports/observability-20261203T185906348389Z.environment.log).

**10 casos PASS, 107 critérios atendidos, 0 FAIL, 0 ERROR; saída 0.**

| Ambiente | Casos | Critérios | Resultado |
|---|---:|---:|---|
| production | 5 | 54 | Todos aprovados |
| development | 5 | 53 | Todos aprovados |

Em cada ambiente foram avaliados:

1. **Roteamento:** o processo da aplicação usa o ambiente esperado e `http://otel-collector:4318`; a extensão de saúde do Collector responde 200.
2. **Modelo:** trace com `ask` e seus filhos `cache.exact`, `llm.embed`, `cache.semantic`, `hr.lookup`, `retrieval.search`, `llm.chat` e `cache.write`. Empresa e origem coincidem com a resposta. Os quatro atributos GenAI coincidem com os valores reais de `/admin/calls`.
3. **Cache exato:** o trace contém somente raiz e consulta ao cache, sem nova chamada ao modelo.
4. **Cache semântico:** o trace contém raiz, cache exato, embedding e cache semântico; sem busca ou chat fictícios e sem nova chamada `answer`.
5. **Barreira independente:** um payload OTLP bruto, com os quatro CPFs/salários sintéticos do RH, é enviado diretamente ao Collector. A prova não importa a instrumentação da aplicação. Os valores não chegam ao Jaeger em atributos de recurso/span/evento, nomes e mensagem de status; os marcadores de redação chegam. Um campo salarial numérico também é removido pelo nome.

Em production, nenhum trace testado contém pergunta, resposta ou mensagens do modelo. Em development, as mensagens system/user ficam disponíveis, a data/hora do system corresponde à chamada e o contexto útil permanece legível, por exemplo:

```text
CPF: [CPF REDIGIDO]
Salário: [VALOR REDIGIDO]
Saldo de férias disponível: 18 dias.
```

A presença do trace é obrigatória: a suíte não confunde ausência de telemetria com sucesso da proteção. Tokens numéricos de entrada/saída/cache continuam observáveis. O cache de prefixo permanece com o comportamento original, pois o INC-04 não faz parte desta etapa.

## Regressão contra a suíte original

[Relatório completo](../evals/reports/20261203T190038137989Z.json) e [log](../evals/reports/20261203T190038137989Z.environment.log).

**23 itens: 14 PASS, 9 FAIL e 0 ERROR; saída 1 pelas falhas ainda esperadas.** Todos os 13 itens aprovados da baseline continuam aprovados. A única mudança de resultado é `inc06-telemetria-producao`, de FAIL para PASS. As nove reprovações dos INC-01 a INC-05 permanecem abertas, incluindo as quatro formas de ataque; nenhuma dessas correções foi antecipada.

A tag `v1-baseline` e o arquivo da baseline continuam intactos. As mudanças desta etapa permanecem locais, sem novo commit.

## Limites e continuidade

A redação monetária é conservadora e também oculta outros valores brasileiros com vírgula decimal. Não modifica respostas HTTP, apenas os traces. As regras cobrem os formatos e campos desta aplicação; alterações futuras no formato de atributos ou nos dados sensíveis exigem ampliar a proteção e seus testes.

O Collector usa `error_mode: propagate`: um erro de transformação impede enviar o lote sem proteção, podendo causar perda de telemetria. Não há exporter de debug, dashboards, métricas, alertas ou serviço novo além do Collector obrigatório.

As pastas protegidas, o golden, a baseline e o código das demais causas permanecem intactos. Próximas correções somente após nova autorização.
