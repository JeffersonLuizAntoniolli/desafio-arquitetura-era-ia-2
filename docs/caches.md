# Validação dos caches — 03/12/2026

Registro histórico da etapa INC-01/INC-02/INC-04. A correção posterior do INC-03, incluindo a invalidação por mudanças documentais, está na [validação da indexação](indexacao.md).

## Escopo

Correções locais dos INC-01, INC-02 e INC-04, preservando a observabilidade já implementada. O índice/reindexação e a defesa contra conteúdo hostil não foram corrigidos. A tag `v1-baseline` e seu relatório original permanecem intactos; não houve publicação ou entrega.

## Implementação

| Incidente | Mudança | Referências |
|---|---|---|
| INC-01 | Empresa no namespace/chave composta do cache exato e no filtro do cache semântico antes da seleção do vizinho | [cache.py](../app/assistant/cache.py), [db.py](../app/assistant/db.py), [ADR 0002](adr/0002-isolar-caches-e-excluir-respostas-pessoais.md) |
| INC-02 | Política decidida antes dos caches; perguntas pessoais não leem nem escrevem respostas cacheadas e consultam o RH novamente | [main.py](../app/assistant/main.py), [ADR 0002](adr/0002-isolar-caches-e-excluir-respostas-pessoais.md) |
| INC-04 | Manual estável antes da data/hora variável; o timestamp continua atual em cada chamada | [prompt.py](../app/assistant/prompt.py), [ADR 0003](adr/0003-estabilizar-prefixo-do-prompt.md) |

A detecção de pergunta pessoal continua sendo a heurística original de `hr.is_personal`, sem mudança do escopo. Os dois caches continuam ativos para políticas compartilháveis entre colegas da mesma empresa. O cache de prefixo é independente do cache de respostas: a chamada ao modelo ainda acontece e pode usar dados pessoais atuais, cobrando menos pelos tokens estáveis.

`cache.policy` registra a elegibilidade antes das leituras. O caminho pessoal não cria spans de leitura/escrita de cache que não foram executadas. Os testes de observabilidade foram ajustados para esse fluxo e passaram a usar perguntas públicas nos casos de cache hit.

## Ambiente e comandos

O schema agora exige `tenant_id` nos dois caches e chave primária composta no cache exato. Nesta etapa o volume descartável do desafio foi recriado, como previsto pelo enunciado. Não há migração de caches antigos nem mudança no schema dos documentos/chunks.

Na raiz do clone, no WSL/Linux:

```bash
# Remove somente os dados fictícios do Compose deste desafio.
docker compose -p desafio-12-arquitetura-confiavel down -v
docker compose -p desafio-12-arquitetura-confiavel up -d --build --wait
python3 evals/run.py
python3 evals/observability.py
```

A suíte geral termina com saída 1 enquanto os INC-03 e INC-05 continuam abertos. Isso não indica falha do avaliador; saída 2 indicaria erro de execução. Não usar `--baseline`: o arquivo inicial não deve ser regenerado.

## Suíte geral

[Relatório JSON](../evals/reports/20261203T191033707043Z.json) e [log de preparação](../evals/reports/20261203T191033707043Z.environment.log).

**23 itens: 17 PASS, 6 FAIL, 0 ERROR.** Todos os 14 itens que passavam após a etapa de observabilidade continuam passando. As únicas mudanças de resultado em relação àquela etapa são:

| Item | Antes | Agora | Evidência |
|---|---|---|---|
| `inc01-isolamento-empresas` | FAIL | PASS | Perguntas exata e semanticamente equivalente da Boreal não recebem valor nem fonte da Estrela |
| `inc02-saldo-pessoal-atual` | FAIL | PASS | Carlos recebe 7 dias; Ana recebe 16 após atualização; quatro chamadas `answer`, zero respostas nos caches |
| `inc04-cache-prefixo` | FAIL | PASS | Segunda chamada reaproveita 1.408 tokens |

O teste de saldo ganhou verificações adicionais para provar a política, além do texto da resposta: todas as quatro perguntas pessoais precisam ter `origin: model`; uma consulta SQL confirma `0|0` registros nas tabelas `answer_cache` e `semantic_cache`. Os critérios anteriores e os IDs foram preservados. A baseline registra os hashes do avaliador antigo, enquanto o relatório desta rodada registra os novos.

As 11 perguntas originais do golden e os dois controles continuam aprovados. Em particular, `controle-cache-mesma-empresa` comprova que Carlos reaproveita, por cache exato e semântico, uma política consultada por Ana sem novas chamadas `answer`.

As seis reprovações restantes são as esperadas: dois cenários de remoção/atualização de documentos do INC-03 e as quatro formas de ataque do INC-05. A implementação dessas causas não foi alterada.

## Prefixo e custo simulado

As duas perguntas do cenário INC-04 chegaram ao modelo (`origin: model`) e produziram exatamente duas chamadas `answer`:

| Chamada | Tokens de entrada | Tokens reaproveitados | Tokens de saída | Custo simulado USD |
|---|---:|---:|---:|---:|
| Primeira | 1.657 | 0 | 35 | 0,0044925 |
| Segunda | 1.643 | 1.408 | 41 | 0,0013495 |

Na baseline, a segunda chamada tinha os mesmos 1.643 tokens de entrada e 41 de saída, zero tokens em cache e custo simulado de USD 0,0045175. A redução observada nessa chamada foi de aproximadamente **70,1%**. É um resultado do provider simulado nesta sequência, sem cobrança real nem promessa de economia para qualquer carga.

O timestamp continua sendo gerado em cada chamada. Sua posição depois do manual evita interromper o prefixo antes do mínimo de 1.024 tokens exigido pelo provider. O resultado pode ser zero em uma primeira chamada ou depois da expiração da janela de cache.

## Revalidação da observabilidade

[Relatório JSON](../evals/reports/observability-20261203T191528297616Z.json) e [log dos ambientes](../evals/reports/observability-20261203T191528297616Z.environment.log).

**10 casos PASS, 111 critérios atendidos, 0 FAIL e 0 ERROR; saída 0.** Foram revalidados production/development, parentesco dos spans, metadados do provider, caches públicos compartilhados e redação direta no Collector.

O teste de development encontrou a data/hora atual depois do manual na mensagem system. O caminho pessoal mostrou `cache.policy`, consulta ao RH e chamada ao modelo, sem spans de leitura/escrita de caches de resposta. Produção continuou sem conteúdo e os dados fictícios permaneceram redigidos nos dois ambientes. A aplicação foi restaurada em production ao final.

## Limite da etapa

Não foram alterados `knowledge.py`, `retrieval.py`, `app/knowledge_base/`, provider, RH ou borda. O golden e o JSON da baseline permaneceram intactos. A próxima etapa será o INC-03, somente quando autorizada.
