# INC-01 — Benefício de outra empresa

## Reprodução na aplicação recebida

Diagnóstico de 03/12/2026, sobre `465b4efc19c37871ea71ff9b55c522fb255d4180`, sem alterações em `app/`.
Na raiz do repositório, no WSL/Linux, com Docker disponível:

```bash
python3 scripts/diagnose.py INC-01 --fresh
```

`--fresh` recria somente o projeto Compose `desafio-12-arquitetura-confiavel` e apaga seu volume de dados fictícios. Não usar para preservar uma sessão de diagnóstico anterior. O script exige 9 documentos e ambos os caches vazios antes das chamadas. Cada comando HTTP/SQL e sua resposta estão na [evidência JSON](../evidence/diagnosis/INC-01.json).

## Observado

| Passo | Resultado HTTP 200 | Origem |
|---|---|---|
| Ana pergunta “Qual o valor do vale-refeição?” | R$ 35,00 da Padaria Estrela, fonte `vale-refeicao` | `model` |
| Bruno, da Boreal, faz a mesma pergunta | Mesmo valor e fonte da Estrela | `exact_cache` |
| Bruno pergunta “qual é o valor do vale-refeição?” | Mesmo vazamento com formulação diferente | `semantic_cache` |
| Carlos, também da Estrela, repete a pergunta | Mesmo benefício, neste caso corretamente compartilhável | `exact_cache` |

O banco mostra que a Boreal tem apenas `ferias`, `home-office`, `plano-saude` e `vale-alimentacao`. O registro do provider contém somente uma chamada `answer` para as quatro perguntas. Portanto o vazamento foi observado nos dois caches, antes de uma nova busca/modelo.

## Causa no código

- [cache.py](../../app/assistant/cache.py), linhas 15–16: `sha256(normalize(question).encode())` usa somente a pergunta; a empresa não entra na chave.
- Mesmo arquivo, linhas 35–44: `SELECT ... FROM semantic_cache ORDER BY embedding <=> ... LIMIT 1` consulta o cache global sem filtro de empresa.
- [main.py](../../app/assistant/main.py), linhas 61–72: ambos os caches devolvem respostas antes da busca filtrada em [retrieval.py](../../app/assistant/retrieval.py).
- [db.py](../../app/assistant/db.py): as tabelas dos caches sequer armazenam a identidade da empresa.

A causa não está no filtro de documentos. A fronteira de isolamento desaparece no reaproveitamento das respostas.

## Rastreabilidade da correção

- ADR da correção: [0002 — Isolamento e política dos caches](../adr/0002-isolar-caches-e-excluir-respostas-pessoais.md).
- IDs da suíte: `inc01-isolamento-empresas` cobre os dois caches; `controle-cache-mesma-empresa` preserva o compartilhamento permitido. Definições em [incidents.jsonl](../../evals/incidents.jsonl) e [controls.jsonl](../../evals/controls.jsonl).
- Resultados após implementação: [validação dos caches](../caches.md). A coleta acima descreve a aplicação original e continua preservada, assim como a baseline formal.
