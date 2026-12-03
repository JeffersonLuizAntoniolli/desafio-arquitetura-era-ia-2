# INC-06 — Dados pessoais fictícios na telemetria de produção

## Reprodução na aplicação recebida

Diagnóstico de 03/12/2026, commit base `465b4efc19c37871ea71ff9b55c522fb255d4180`.
Na raiz, no WSL/Linux:

```bash
python3 scripts/diagnose.py INC-06 --fresh
```

O comando recria apenas o Compose descartável deste desafio e seu volume. Pergunta pelo saldo de Ana e aguarda, de forma limitada, a exportação do trace antes de consultar a API do Jaeger. [Evidência completa](../evidence/diagnosis/INC-06.json).

Consulta manual após a reprodução:

```bash
curl --fail-with-body -sS 'http://localhost:16686/api/traces?service=vereda-assistant&limit=100'
```

## Observado

- `POST /ask`: HTTP 200, resposta de 18 dias, `origin: model`.
- Trace capturado: `a6f0711c7c2f8fdfd8b179285455eff1`, serviço `vereda-assistant`, ambiente **`production`**.
- O atributo `app.prompt` contém o CPF `418.273.905-61` e o salário `R$ 4.850,00` da Ana fictícia do `hr-fake`, mesmo com uma pergunta apenas sobre férias.
- `app.question` e `app.answer` também estão presentes em produção.
- O trace contém somente o span `ask`. Não há spans separados de cache, busca e chamada ao modelo; tampouco os atributos `gen_ai.*` exigidos na etapa posterior.

Todos esses dados são sintéticos e já fazem parte do repositório-base. A evidência preserva o trace para que o vazamento seja verificável mesmo após reiniciar o Jaeger. O ID muda em uma nova reprodução; consulte o JSON gerado por ela.

## Causa no código

- [prompt.py](../../app/assistant/prompt.py), linhas 71–79: `employee_block` sempre adiciona CPF e salário ao contexto de perguntas pessoais.
- [main.py](../../app/assistant/main.py), linhas 59 e 91–92: grava pergunta, mensagem de usuário completa e resposta nos atributos do span, sem condicionar a captura ao ambiente nem redigir dados.
- [telemetry.py](../../app/assistant/telemetry.py), linhas 12–18: `APP_ENV` só identifica o recurso; não decide a captura. O exportador envia diretamente ao endpoint configurado.
- [compose.yaml](../../compose.yaml), linhas 42–44: fixa `APP_ENV: production` e `OTEL_EXPORTER_OTLP_ENDPOINT: http://jaeger:4318`. Não existe Collector intermediário para redação.

O problema combina captura indiscriminada na aplicação e ausência de uma barreira antes do backend de traces. A coleta atual também não contém a mensagem system, necessária para a futura investigação em development.

## Rastreabilidade da correção de observabilidade

- ADR: [0001 — Telemetria e redação](../adr/0001-telemetria-e-redacao.md), implementada após a tag `v1-baseline`.
- ID original da suíte: `inc06-telemetria-producao`, em [incidents.jsonl](../../evals/incidents.jsonl), verifica ausência de conteúdo, CPF e salário em produção.
- Cobertura adicional: `obs-production-*` e `obs-development-*` em [observability.py](../../evals/observability.py), incluindo spans, tokens, mensagens system/user e envio bruto ao Collector.
- Implementação e resultados: [validação de observabilidade](../observability.md). O diagnóstico acima e suas referências de linhas descrevem o commit-base; a captura e a baseline originais permanecem imutáveis.
