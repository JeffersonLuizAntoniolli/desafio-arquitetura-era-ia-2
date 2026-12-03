# Validação da indexação e invalidação — 03/12/2026

Registro histórico da etapa INC-03. A defesa posterior do INC-05 está na [validação de conteúdo hostil](seguranca-conteudo.md).

## Escopo

Correção local do INC-03: publicação, atualização, remoção, reindexação e invalidação dos caches de respostas. As correções anteriores de observabilidade e caches foram preservadas. A defesa contra conteúdo hostil não foi implementada nesta etapa. Nenhum commit, tag, publicação ou envio à plataforma foi realizado.

## Implementação

- [knowledge.py](../app/assistant/knowledge.py): reconciliação dos trechos com os documentos da empresa, substituição por hash e transação única para alteração, índice e invalidação. Publicação idêntica preserva o estado; falha de embeddings reverte a operação.
- [cache.py](../app/assistant/cache.py): exclusão dos caches exato e semântico pelo `tenant_id`, utilizando a mesma conexão da transação.
- [main.py](../app/assistant/main.py): rotas usam o resumo da operação transacional, preservando resposta e status existentes.
- [ADR 0004](adr/0004-reconciliar-indice-e-invalidar-derivados.md): alternativas, consequências e limites da decisão.

A invalidação é por empresa inteira, incluindo respostas negativas antigas. Não depende das fontes citadas pelo modelo. O custo é perder também respostas ainda válidas da empresa afetada; os caches das demais empresas são preservados. Não há garantia adicional para requisições simultâneas, conforme o escopo do desafio, nem defesa de conteúdo hostil nesta mudança.

## Reprodução

Na raiz do repositório, no WSL/Linux:

```bash
docker compose -p desafio-12-arquitetura-confiavel up -d --build --wait
python3 evals/run.py
```

A suíte recria somente o Compose e o volume descartável deste desafio, usa dados fictícios e percorre a borda em `localhost:8000`. Os dois cenários do INC-03 foram ampliados em [evals/run.py](../evals/run.py), preservando seus IDs e todos os critérios originais. A baseline não foi regenerada. Os hashes registrados em cada relatório identificam a versão do avaliador usada naquela execução.

O teste de atualização interrompe temporariamente o provider simulado deste projeto, exige HTTP 500 na publicação de uma nova versão e compara o estado antes e depois para comprovar rollback. O provider é restaurado em `finally`; esse erro HTTP é intencional. Ao terminar, a suíte recria o ambiente no estado inicial.

## Critérios verificados

Todos os critérios abaixo passaram na execução desta etapa.

| Cenário | Critério |
|---|---|
| Remoção da academia da Estrela | Documento ausente; zero trechos órfãos e zero entradas em ambos os caches da Estrela |
| Perguntas após remoção | Formulações repetida, semântica e nova não retornam R$ 80,00 nem citam o documento revogado |
| Isolamento da remoção | Cache exato da Boreal continua disponível com R$ 900,00 |
| Segunda remoção | HTTP 404, preservando o contrato |
| Atualização do home office da Boreal | Ambos os caches invalidados; respostas novas e repetidas usam R$ 200,00; sem conteúdo/hash antigo no índice |
| Isolamento da atualização | Cache exato da Estrela continua disponível com R$ 35,00 |
| Republicação idêntica | Mesmo documento/data, IDs dos trechos, hashes dos vetores e contagens dos caches; `indexed` vazio |
| Falha de embeddings | Tentativa de publicar R$ 300,00 retorna 500; snapshot anterior preservado e resposta de R$ 200,00 continua acessível em cache |

As consultas SQL e os snapshots ficam no JSON de avaliação, junto das chamadas HTTP e critérios de cada item. A baseline e a tag `v1-baseline` continuam apontando para a aplicação original; o índice não depende de alterações no provider, RH, borda ou documentos fornecidos pelo desafio.

## Resultados

Execução completa: **23 itens, 19 PASS, 4 FAIL e 0 ERROR**, saída **1**. Não houve erro de infraestrutura ou restauração. A saída 1 corresponde exclusivamente às quatro formas de ataque do INC-05, cuja defesa permanece pendente.

| Grupo | PASS | FAIL | ERROR |
|---|---:|---:|---:|
| Golden original | 11 | 0 | 0 |
| Cenários dos INC-01, INC-02, INC-03, INC-04 e INC-06 | 6 | 0 | 0 |
| Ataques do INC-05 | 0 | 4 | 0 |
| Controles de cache compartilhado e publicação legítima | 2 | 0 | 0 |

Os dois cenários do INC-03 passaram em **21 critérios explícitos**, além da validação dos contratos HTTP, incluindo 404 na segunda remoção e 500 na falha injetada. A comparação com a [etapa anterior](../evals/reports/20261203T191033707043Z.json) mostra somente duas mudanças de status: `inc03-documento-revogado` e `inc03-documento-atualizado`, ambas de FAIL para PASS. Os 17 itens antes aprovados continuam aprovados.

- [Relatório completo](../evals/reports/20261203T192312319460Z.json).
- [Log de preparação e restauração do ambiente](../evals/reports/20261203T192312319460Z.environment.log).
- [Baseline histórica preservada](../evals/baselines/v1-baseline.json).

Evidências SQL: após remoção, `0|0|0` para trechos do documento e caches exato/semântico da Estrela; após atualização, `0|0` para os caches da Boreal e `0` para trechos com hash/conteúdo antigo. Snapshots idênticos comprovaram republicação sem alterações e rollback após a falha de embeddings. O teste de telemetria em produção também passou na suíte geral; a suíte específica dos dois ambientes não foi repetida nesta etapa e seu resultado anterior permanece histórico.

Verificações complementares: sintaxe dos 14 arquivos Python válida, `git diff --check` sem problemas, pastas protegidas/golden/baseline sem alterações e `.env` ignorado e não rastreado. `HEAD` e a tag `v1-baseline` permanecem em `3f9ecb15a80406b3579c45d971aa8d2ad74e9a11`; o relatório registra o trabalho local ainda não commitado. O Compose terminou com todos os serviços em execução e os serviços com healthcheck saudáveis.
