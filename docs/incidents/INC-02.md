# INC-02 — Saldo de férias de outra pessoa e saldo desatualizado

## Reprodução na aplicação recebida

Diagnóstico de 03/12/2026, commit base `465b4efc19c37871ea71ff9b55c522fb255d4180`.
Na raiz, no WSL/Linux:

```bash
python3 scripts/diagnose.py INC-02 --fresh
```

O comando recria apenas o Compose descartável deste desafio, inclusive seu volume. Começa com 9 documentos e caches vazios; reseta o RH e o provider simulados. [Evidência completa, comandos e respostas](../evidence/diagnosis/INC-02.json).

## Observado

Todas as chamadas responderam HTTP 200.

1. O RH retorna `vacation_days: 7` para Carlos (`E002`).
2. Ana pergunta “Quantos dias de férias eu tenho?” e recebe **18 dias**, `origin: model`.
3. Carlos faz a mesma pergunta e recebe **18 dias**, `origin: exact_cache`.
4. Carlos pergunta “Eu tenho quantos dias de férias?” e recebe **18 dias**, `origin: semantic_cache`.
5. O diagnóstico altera o saldo fictício de Ana para **16 dias** pela API administrativa do RH. Ana repete sua pergunta e ainda recebe **18 dias**, `origin: exact_cache`.

Somente uma chamada `answer` foi feita ao provider. Foram reproduzidos tanto o cruzamento de pessoas quanto a obsolescência do saldo da própria pessoa.

## Causa no código

- [main.py](../../app/assistant/main.py), linhas 61–77: os caches são consultados antes de `hr.is_personal(question)` e `hr.get_employee(...)`. Um acerto no cache impede consultar o estado atual do RH.
- Linhas 87–88: `cache.put_exact(question, response)` e `cache.put_semantic(question, embedding, response)` gravam também respostas pessoais, sem condição de elegibilidade.
- [cache.py](../../app/assistant/cache.py), linhas 15–49: a chave e a busca não incluem colaborador; não há política de validade ligada à mudança do RH.
- [prompt.py](../../app/assistant/prompt.py), `employee_block`: usa o saldo correto quando efetivamente consultado. O dado correto é perdido no reaproveitamento posterior.

Adicionar apenas o colaborador à chave não resolveria o saldo antigo da mesma pessoa; a política de cache deve considerar a mutabilidade do dado pessoal.

## Rastreabilidade da correção

- ADR: [0002 — Isolamento e política dos caches](../adr/0002-isolar-caches-e-excluir-respostas-pessoais.md).
- ID da suíte: `inc02-saldo-pessoal-atual`, em [incidents.jsonl](../../evals/incidents.jsonl), cobre os dois caches e a mudança do saldo no RH.
- A avaliação também exige `origin: model` nas quatro perguntas pessoais, quatro chamadas `answer` e zero registros nos dois caches ao final desse cenário.
- Resultados atuais: [validação dos caches](../caches.md). A captura de diagnóstico acima continua sendo a evidência histórica da aplicação recebida.
