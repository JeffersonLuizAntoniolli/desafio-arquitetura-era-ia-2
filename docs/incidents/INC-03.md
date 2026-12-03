# INC-03 — Documento revogado e respostas derivadas antigas

## Reprodução na aplicação recebida

Diagnóstico de 03/12/2026, commit base `465b4efc19c37871ea71ff9b55c522fb255d4180`.
Na raiz, no WSL/Linux:

```bash
python3 scripts/diagnose.py INC-03 --fresh
```

O comando recria somente o Compose descartável deste desafio e seu volume, antes de alterar documentos fictícios pelas rotas oficiais de RH. [Evidência com comandos, respostas e consultas SQL](../evidence/diagnosis/INC-03.json).

## Observado

Todas as chamadas responderam HTTP 200.

| Operação | Evidência |
|---|---|
| Pergunta inicial sobre academia | R$ 80,00 e fonte `auxilio-academia`, `model` |
| Remoção do documento | Sucesso; documento ausente em `GET /admin/documents` |
| Repetição da pergunta | Ainda R$ 80,00 e a fonte removida, `exact_cache` |
| Pergunta nova “Como funciona o auxílio academia da empresa?” | Ainda R$ 80,00 e a fonte removida, **`model`** |
| Consulta ao banco | Permanecem **2 chunks** de `estrela/auxilio-academia` |
| Atualização adicional do auxílio home office da Boreal | Documento e chunks passam de R$ 150,00 para R$ 200,00 |
| Repetição da pergunta sobre home office | Continua R$ 150,00, `exact_cache`, apesar do índice já atualizado |

O caminho `model` para uma pergunta nova demonstra que o problema não se limita ao cache de respostas. A atualização do home office demonstra separadamente a ausência de invalidação das respostas derivadas.

## Causa no código

- [knowledge.py](../../app/assistant/knowledge.py), linhas 64–68: `delete_document` apaga somente de `documents`.
- Linhas 78–103: `reindex` percorre apenas documentos ainda existentes. O `DELETE FROM chunks` fica **dentro** desse laço, para documentos alterados. Um documento removido nunca entra no laço e deixa seus chunks órfãos.
- [retrieval.py](../../app/assistant/retrieval.py): a busca lê `chunks` por empresa, sem verificar se o documento ainda existe.
- [knowledge.py](../../app/assistant/knowledge.py) e [main.py](../../app/assistant/main.py), rotas de publicação/remoção: não invalidam `answer_cache` nem `semantic_cache` quando a base muda.

## Rastreabilidade pendente

- ADR: pendente, decisão sobre invalidação de índice e respostas derivadas.
- IDs da suíte: `inc03-documento-revogado` (pergunta repetida e nova) e `inc03-documento-atualizado` (nova versão), em [incidents.jsonl](../../evals/incidents.jsonl).
- Nenhuma correção aplicada; banco alterado apenas para reproduzir o cenário.
