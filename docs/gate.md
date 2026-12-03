# Gate pareado e CI — validação local

## Execução normal

Na raiz, no WSL/Linux, com `.env` já preparado a partir de `.env.example`:

```bash
docker compose -p desafio-12-arquitetura-confiavel up -d --build --wait
python3 evals/gate.py
```

O segundo comando executa os testes locais, a suíte de incidentes/golden/ataques e a observabilidade nos dois ambientes. O Compose e seu volume são descartáveis e recriados pelas suítes. Não executar em paralelo com outra avaliação deste projeto. O gate não sobe automaticamente um ambiente inicialmente indisponível: isso deve gerar erro.

O [ADR 0006](adr/0006-gate-pareado-e-ci.md) define as regras. Um resultado positivo exige preservar os PASS antigos, corrigir incidentes/ataques, aprovar itens novos e executar uma avaliação válida. Nenhuma média compensa um item obrigatório reprovado.

O nome padrão está declarado em `compose.yaml`, portanto `docker compose up -d --build --wait`, sem `-p`, seleciona o mesmo projeto em qualquer pasta. `COMPOSE_PROJECT_NAME` permite selecionar outro projeto para uma prova isolada; deve valer para todos os comandos daquela execução. Não misturar esse override com um `-p` diferente.

## Relatórios e códigos

Cada execução cria `evals/reports/gate-<UTC>/` com:

- `gate.json`: linha por ID com `baseline`, `current`, `required_pass` quando comparado, `verdict` e `reasons`; estado Git, hashes e caminhos dos artefatos.
- `evaluation.json` e logs: avaliação integrada pela borda.
- `observability.json` e logs: dez verificações dos dois ambientes, se a avaliação principal pôde executar validamente.
- `unit-tests.log`: política e comparador. Falha/erro ou nenhuma execução de teste reprova o gate.

Saída 0 significa aprovação, 1 significa comportamento reprovado, 2 significa erro de avaliação/infraestrutura. Relatório faltando, vazio, duplicado, incoerente ou com item obrigatório ausente não é aceito. A baseline é lida e comparada com o arquivo na tag, nunca sobrescrita. O próprio erro gera um resultado no gate; a pasta exclusiva evita reaproveitar relatórios de execuções antigas.

Para comparar uma evidência histórica, sem rodar a aplicação:

```bash
python3 evals/gate.py --compare evals/baselines/v1-baseline.json
```

Esse comando deve reprovar os dez incidentes/ataques da versão original. Seu relatório é marcado `compare-only`, não substituindo uma execução nova. A baseline histórica também inclui 13 PASS que a comparação conserva.

## Prova com falhas deliberadas

```bash
python3 evals/verify_gate.py
```

Este comando altera **temporariamente** somente a consulta de leitura do cache exato em `app/assistant/cache.py`, remove o filtro por empresa e reconstrói a aplicação para reabrir o INC-01. Exige que o gate detecte esse item com saída 1. Em `finally`, restaura os bytes originais e reconstrói a aplicação corrigida. Depois interrompe apenas o provider deste Compose, exige saída 2 por indisponibilidade e restaura o serviço. A execução final exige saída 0 na aplicação corrigida.

O roteiro grava os hashes antes/mutado/depois, uma cópia de recuperação de `cache.py`, os logs e os caminhos exatos dos três resultados em `evals/reports/gate-proof-<UTC>/proof.json`. Não o execute em paralelo com edição do mesmo arquivo. As restaurações são protegidas por `finally`; interrupção abrupta do processo/máquina pode exigir recuperar o arquivo salvo e reconstruir a aplicação.

As regressões de itens antes aprovados e as falhas internas do avaliador também são verificadas sem Docker por `test_gate.py`: status de aprovação adulterado, erro do processo, relatório ausente/malformado, IDs duplicados/ausentes, resumo incoerente e novos itens reprovados.

### Troca completa de versões

`python3 evals/verify_versions.py` executa atual → v1 → atual numa cópia local isolada, mantendo os avaliadores atuais, e testa a aplicação indisponível. Espera códigos **0, 1, 0, 2**. A política ausente na v1 e spans de etapa ausentes em um trace existente são FAIL; testes não são ignorados. Imports quebrados, ausência de trace e erros de execução permanecem ERROR. Consultas aos caches conseguem ler tanto o schema global quanto o particionado por empresa.

O script para temporariamente o ambiente original para liberar as portas, sem remover seu volume. A cópia usa outro projeto/volume, removido ao final, e o original é retomado. [Procedimento, resultados e hashes](validacao-versoes.md). Os resultados anteriores abaixo são históricos; a prova de troca completa registra também os seis novos testes de compatibilidade.

## CI executado no fork público

O [workflow](../.github/workflows/quality-gate.yml) usa o mesmo comando, em cada push/PR e acionamento manual, com logs/artefatos preservados mesmo em falha e limpeza ao final. Não usa chave real de IA nem publica o repositório.

Provas públicas concluídas em 03/12/2026 no fork [JeffersonLuizAntoniolli/desafio-arquitetura-era-ia-2](https://github.com/JeffersonLuizAntoniolli/desafio-arquitetura-era-ia-2):

| Execução | Resultado verificado nos artefatos |
|---|---|
| [Main: implementação 0e59e67](https://github.com/JeffersonLuizAntoniolli/desafio-arquitetura-era-ia-2/actions/runs/47198128155) | CI aprovado; gate com saída 0, 34 PASS, 0 FAIL, 0 ERROR; 27 testes locais, 23 cenários integrados e dez verificações de observabilidade aprovados |
| [Regressão deliberada do INC-01](https://github.com/JeffersonLuizAntoniolli/desafio-arquitetura-era-ia-2/actions/runs/47198282140) | CI reprovado; gate com saída 1, 33 PASS, 1 FAIL, 0 ERROR; falha exclusiva no cenário inc01-isolamento-empresas |

O [PR #1](https://github.com/JeffersonLuizAntoniolli/desafio-arquitetura-era-ia-2/pull/1) altera somente duas linhas de app/assistant/cache.py, removendo o filtro de empresa da consulta do cache exato. Seu commit é 7de75b80f6ee9e4b9ed44eef5aec3891c33a124e; o CI de pull request avaliou o merge de teste a2a650d1c685809ac8fa2364ce4a08d9538c186b. Os testes e o workflow não foram modificados. O PR foi encerrado sem integração, e a branch de prova foi preservada. A main mantém a correção.

A tag pública v1-baseline aponta para 3f9ecb15a80406b3579c45d971aa8d2ad74e9a11. O arquivo .env não consta da árvore nem do histórico publicado. Os artefatos completos das execuções foram baixados e conferidos; sua retenção no GitHub é de 14 dias, conforme o workflow. O envio à Full Cycle ainda não foi realizado.

## Resultados locais — 03/12/2026

| Verificação | Resultado observado | Evidência |
|---|---|---|
| Aprovação final com aplicação restaurada | Saída **0**; 23/23 cenários integrados, 10/10 de observabilidade e 21/21 testes locais. Gate: 34 PASS, 0 FAIL, 0 ERROR | [Gate aprovado](../evals/reports/gate-20261203T195106936515Z/gate.json) |
| Regressão real do cache exato, removendo o filtro de empresa | Saída **1**; INC-01 reprovado, demais 22 itens integrados aprovados; observabilidade 10/10 e testes locais 21/21. Gate: 33 PASS, 1 FAIL, 0 ERROR | [Gate de regressão](../evals/reports/gate-20261203T194511105831Z/gate.json) |
| Provider realmente indisponível | Saída **2**; 23 itens integrados em ERROR e erro de infraestrutura. A observabilidade não foi iniciada para mascarar o problema. Gate: 1 PASS (testes locais), 24 ERROR | [Gate com erro de avaliação](../evals/reports/gate-20261203T195059085159Z/gate.json) |
| Comparação somente do relatório histórico da v1 | Saída **1**; 13 PASS preservados e os dez incidentes/ataques continuam reprovados. Não executa a aplicação original novamente | [Comparação histórica](../evals/reports/gate-20261203T194635972340Z/gate.json) |
| Sintaxe/estrutura do workflow | `actionlint` **1.7.12**, saída **0**, sem diagnósticos; binário oficial validado pelo checksum do release | [Validação estática](../evals/reports/workflow-validation-20261203T194559823373Z.json) |

Os 21 testes locais são seis de conteúdo e quinze do gate, com subcasos. A regressão de um item antes aprovado na baseline é verificada por `test_previously_passing_item_regresses`; os testes de processo sem relatório e de código divergente comprovam que falha do avaliador não vira PASS. A prova integrada do INC-01 verifica adicionalmente a obrigação de corrigir incidentes mesmo quando já falhavam na baseline.

A [prova consolidada](../evals/reports/gate-proof-20261203T194459976543Z/proof.json) terminou com saída 0 e confirma os três códigos esperados (1, 2, 0) e `source_restored: true`. O arquivo `cache.py` foi restaurado byte a byte e a aplicação reconstruída antes da aprovação final. O gate positivo contém os hashes finais do código, dos avaliadores e do workflow, conferidos contra os arquivos locais.

Relatórios detalhados da aprovação: [suíte integrada](../evals/reports/gate-20261203T195106936515Z/evaluation.json), [observabilidade](../evals/reports/gate-20261203T195106936515Z/observability.json) e [testes locais](../evals/reports/gate-20261203T195106936515Z/unit-tests.log). Os 34 veredictos são 23 itens pareados, dez itens novos de observabilidade e uma linha agregada dos 21 testes locais; não devem ser confundidos com 34 testes unitários.

As verificações finais preservaram baseline, tag, pastas protegidas e golden. `.env` continua ignorado e não rastreado. `HEAD` e `v1-baseline` permanecem em `3f9ecb15a80406b3579c45d971aa8d2ad74e9a11`; não houve commit, publicação ou envio. Os serviços ficaram ativos e a aplicação voltou a `production`. A sintaxe dos 19 arquivos Python e os links locais foram conferidos, com `git diff --check` sem problemas.
