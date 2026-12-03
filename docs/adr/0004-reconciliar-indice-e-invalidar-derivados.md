# 0004. Reconciliar o índice e invalidar derivados por empresa

- Status: aceita
- Data: 2026-12-03
- Nível: solução

## Contexto

O [INC-03](../incidents/INC-03.md) mostrou dois problemas: documentos revogados deixavam trechos recuperáveis e alterações nos documentos não removiam respostas antigas dos caches. A publicação precisa tornar documento, índice e respostas derivadas coerentes, mantendo o isolamento entre empresas e os contratos HTTP existentes.

## Opções consideradas

1. Reconstruir todo o índice e limpar todos os caches em cada publicação: simples, mas recalcula embeddings desnecessariamente e afeta outras empresas.
2. Invalidar apenas respostas que citam o documento alterado: exige rastrear dependências e não cobre respostas negativas em cache que passam a ter resposta após uma publicação.
3. Reconciliar os trechos por empresa e hash, invalidando os dois caches da empresa quando a base muda: escolhida. Mantém embeddings de documentos inalterados e abrange também respostas negativas.

## Decisão

`knowledge.upsert_document` e `knowledge.delete_document` executam a alteração do documento, a reconciliação do índice e a invalidação na mesma transação PostgreSQL. As rotas usam o resumo dessa operação, sem uma segunda reindexação fora da transação.

A reconciliação remove trechos sem documento correspondente na empresa, substitui os trechos de documentos cujo hash mudou e preserva os demais. O hash considera título e conteúdo. Uma publicação idêntica não altera `updated_at`, IDs, vetores ou caches. Documentos sem trechos úteis não geram chamadas de embeddings com lista vazia; sua alteração ainda invalida as respostas da empresa.

`cache.invalidate` recebe a conexão da transação e remove `answer_cache` e `semantic_cache` somente para o `tenant_id` afetado. A invalidação acontece após uma mudança documental, remoção de órfãos ou substituição de trechos. A reconciliação sem mudanças preserva os caches. O cache de prefixo do provider permanece independente: ele reaproveita processamento, não respostas antigas.

Falhas de embeddings ou de persistência provocam rollback do documento, dos trechos e dos caches. A quantidade de vetores precisa corresponder à quantidade de trechos. O resumo HTTP continua contendo `indexed` e `unchanged`; remover documento inexistente continua retornando 404.

## Consequências

- Após a operação bem-sucedida, perguntas repetidas e novas usam a base atual e não citam documentos revogados.
- Uma mudança descarta também respostas ainda válidas da empresa afetada; aceita-se esse custo em troca de uma política completa e simples. Caches de outra empresa são preservados.
- Embeddings são calculados durante a transação. Isso prolonga sua duração e permite rollback integral sem serviços adicionais. Concorrência entre publicação e perguntas simultâneas não é garantida por esta decisão e está fora do escopo do desafio; não foram introduzidos locks distribuídos ou filas.
- A reindexação é incremental e idempotente; não há novo schema, migração ou serviço.
- Esta decisão não filtra conteúdo hostil. O INC-05 foi tratado posteriormente no [ADR 0005](0005-validar-conteudo-na-publicacao.md), mantendo a validação antes de qualquer alteração documental.

## Evidência

- Implementação: [knowledge.py](../../app/assistant/knowledge.py), [cache.py](../../app/assistant/cache.py) e [main.py](../../app/assistant/main.py).
- `inc03-documento-revogado`: remoção de trechos e dos dois caches, perguntas repetida/semântica/nova, preservação da outra empresa e segunda remoção com 404.
- `inc03-documento-atualizado`: versão atual, ausência de trechos antigos, republicação idêntica e rollback após indisponibilidade deliberada do provider.
- Resultados e reprodução: [validação da indexação](../indexacao.md).
- Referência: [contextos de transação do Psycopg](https://www.psycopg.org/psycopg3/docs/basic/transactions.html#transaction-contexts), usados sobre a conexão originalmente configurada com autocommit.
