# INC-04 — Perda silenciosa do cache de prefixo

## Reprodução na aplicação recebida

Diagnóstico de 03/12/2026, commit base `465b4efc19c37871ea71ff9b55c522fb255d4180`.
Na raiz, no WSL/Linux:

```bash
python3 scripts/diagnose.py INC-04 --fresh
```

O comando recria apenas o Compose descartável deste desafio e seu volume. O provider é resetado depois da carga inicial, para separar chamadas de indexação das chamadas medidas. [Evidência completa](../evidence/diagnosis/INC-04.json).

## Observado

Duas perguntas diferentes de Daniela chegaram ao modelo e responderam HTTP 200, com `origin: model`:

| Pergunta | Tokens de entrada | Tokens em cache | Custo simulado (USD) | Duração no provider |
|---|---:|---:|---:|---:|
| Qual a operadora do plano de saúde? | 1.657 | 0 | 0,0044925 | 1.314 ms |
| As férias coletivas são descontadas do saldo? | 1.643 | 0 | 0,0045175 | 1.368 ms |

O registro `/admin/usage` soma 3.300 tokens de entrada de chat, zero reaproveitados e USD 0,00901 de custo simulado. Não houve cobrança real.

Uma inspeção adicional, sem alterar arquivos, chamou `system_prompt()` duas vezes: a data/hora mudou de `15:38:42.987656` para `15:38:42.997742`, com apenas **40 caracteres** de prefixo comum no conteúdo do system prompt. O provider exige ao menos 1.024 tokens de prefixo serializado comum; essa variação aparece muito antes do limite.

## Causa no código

- [prompt.py](../../app/assistant/prompt.py), linhas 66–68:

```python
now = datetime.now(BRT).isoformat()
return f"Data e hora atual: {now}\n\n{MANUAL}"
```

- O timestamp com microssegundos antecede todo o manual estável. O reaproveitamento por prefixo acaba logo no começo de cada chamada, mesmo quando quase todo o restante é igual.
- [CHANGELOG.md](../../app/CHANGELOG.md), entrada de 12/08/2026, registra a introdução de data/hora no início das instruções, na mesma data da mudança de custos do relato.
- [llm.py](../../app/assistant/llm.py) envia essas mensagens como construídas; não houve troca de modelo neste diagnóstico.

A coleta comprova o mecanismo de perda do cache, não uma reprodução estatística da fatura mensal de produção. A data/hora é requisito e deverá continuar chegando ao modelo quando a correção for autorizada.

## Rastreabilidade da correção

- ADR: [0003 — Prefixo estável e data/hora atual](../adr/0003-estabilizar-prefixo-do-prompt.md).
- ID da suíte: `inc04-cache-prefixo`, em [incidents.jsonl](../../evals/incidents.jsonl), mede `cached_tokens >= 1024` na segunda chamada. `obs-development-model-trace` verifica as mensagens completas e a data/hora atual pelo trace de development.
- Comparação com a implementação corrigida: [validação dos caches](../caches.md). O diagnóstico e seus valores acima referem-se à aplicação original, preservada na tag `v1-baseline`.
