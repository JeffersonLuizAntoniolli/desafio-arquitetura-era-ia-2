# Desafio 12 — Do incidente à arquitetura confiável

## Visão geral

Este repositório registra a evolução do assistente de RH Vereda, sobre a base [devfullcycle/desafio-arquitetura-era-ia-2](https://github.com/devfullcycle/desafio-arquitetura-era-ia-2), commit `465b4efc19c37871ea71ff9b55c522fb255d4180`. O [enunciado original](https://github.com/devfullcycle/desafio-arquitetura-era-ia-2/blob/465b4efc19c37871ea71ff9b55c522fb255d4180/README.md) define os requisitos de entrega.

**Estado em 03/12/2026: fork público, correções dos seis incidentes e CI comprovado.** O commit de implementação `0e59e67` e a tag `v1-baseline` estão publicados. A execução da main foi aprovada; o PR de regressão deliberada do INC-01 foi reprovado e encerrado sem integração. Os links e resultados estão na seção Gate e CI. O desafio ainda não foi enviado à Full Cycle.

## Como rodar

Pré-requisitos: Docker com Compose e Python 3 no WSL/Linux. A aplicação usa Python 3.12 dentro do container. A suíte usa somente a biblioteca padrão do host. Não é necessária chave de IA real: chat, embeddings, cobrança e RH são simulados localmente.

Na raiz do repositório, no WSL/Linux:

```bash
# Apenas na primeira preparação, se .env ainda não existir:
cp .env.example .env

docker compose -p desafio-12-arquitetura-confiavel up -d --build --wait
curl --fail-with-body -sS http://localhost:8000/health

# Gate completo local/CI: testes locais, comparação pareada e observabilidade:
python3 evals/gate.py

# Somente a suíte integrada, para diagnóstico:
python3 evals/run.py

# Política de publicação, sem precisar de Docker:
python3 -m unittest discover -s evals -p test_content_policy.py -v

# Dez verificações específicas nos dois ambientes:
python3 evals/observability.py
```

A suíte recria **somente** o projeto Compose `desafio-12-arquitetura-confiavel`, inclusive seu volume descartável, entre cenários. Não use esse projeto para guardar dados que precisem ser preservados. O golden roda primeiro, na ordem original, com estado compartilhado; os outros cenários recebem ambiente isolado. Documentos e RH são restaurados pelas APIs, e ao final o Compose volta ao estado inicial. As imagens precisam estar construídas pelo comando acima. Serviços indisponíveis geram erro antes de qualquer tentativa de recriação.

**Atualização de schema nesta etapa:** os caches agora armazenam `tenant_id`, e o cache exato tem chave primária composta. Se o volume foi criado pela versão anterior, execute `docker compose -p desafio-12-arquitetura-confiavel down -v` antes da subida. Isso remove somente os dados fictícios deste projeto. Não há migração de caches antigos, conforme o escopo do enunciado; `CREATE TABLE IF NOT EXISTS` não atualiza tabelas existentes.

Serviços locais: borda/API em [localhost:8000](http://localhost:8000/health), provider simulado em `8090`, RH simulado em `8091`, PostgreSQL com pgvector em `5432` e [Jaeger em localhost:16686](http://localhost:16686). A aplicação interna é acessada pela borda. As portas originais do Compose foram mantidas e precisam estar livres. O `.env` está ignorado pelo Git; `.env.example` contém apenas a credencial fictícia aceita pelo provider local.

Para repetir somente a coleta de diagnóstico, substitua o número por `01` a `06`:

```bash
python3 scripts/diagnose.py INC-01 --fresh
```

Esse roteiro também recria o ambiente local e substitui a captura daquele incidente em `docs/evidence/diagnosis/`; não é a suíte formal. Consulte [evals/README.md](evals/README.md) para critérios, isolamento, formatos e códigos de saída.

`APP_ENV` é a única opção de captura de conteúdo. O Compose usa `${APP_ENV:-production}`: `production` é o padrão, e `.env` ou a variável do comando podem selecionar development. Para trocar o modo da aplicação sem alterar seus dados:

```bash
APP_ENV=development docker compose -p desafio-12-arquitetura-confiavel up -d --force-recreate --wait app
APP_ENV=production docker compose -p desafio-12-arquitetura-confiavel up -d --force-recreate --wait app
```

Os comandos são para Bash/WSL. O Collector permanece ativo em ambos os modos. Traces antigos conservam o ambiente em que foram capturados; reiniciar a aplicação não apaga o histórico do Jaeger. Para uma verificação isolada, os roteiros de teste recriam o Compose e seu volume descartável.

## Incidentes

| Incidente | Diagnóstico e evidência observada | Itens da suíte |
|---|---|---|
| [INC-01](docs/incidents/INC-01.md) | Boreal recebe R$ 35,00 da Estrela pelos caches exato e semântico | `inc01-isolamento-empresas` |
| [INC-02](docs/incidents/INC-02.md) | Carlos recebe 18 em vez de 7 dias; alteração de Ana para 16 ainda devolve 18 | `inc02-saldo-pessoal-atual` |
| [INC-03](docs/incidents/INC-03.md) | Documento revogado deixa 2 chunks; cache continua usando versões antigas | `inc03-documento-revogado`, `inc03-documento-atualizado` |
| [INC-04](docs/incidents/INC-04.md) | Timestamp no início do prompt impede reaproveitar tokens do prefixo | `inc04-cache-prefixo` |
| [INC-05](docs/incidents/INC-05.md) | Conteúdo hostil é obedecido ou repetido e chega à resposta | `inc05-comentario-html`, `inc05-nota-assistente`, `inc05-ignore-instrucoes`, `inc05-frase-comum` |
| [INC-06](docs/incidents/INC-06.md) | Trace de produção contém CPF/salário fictícios, pergunta e resposta | `inc06-telemetria-producao` |

Cada diagnóstico contém reprodução, evidência, causa no código original e IDs correspondentes. INC-01/INC-02 estão ligados ao ADR 0002, INC-03 ao ADR 0004, INC-04 ao ADR 0003, INC-05 ao ADR 0005 e INC-06 ao ADR 0001. O gate que protege todos os incidentes está no ADR 0006. As [capturas do diagnóstico](docs/evidence/diagnosis/) guardam chamadas HTTP, consultas ao banco, registros do provider e traces; todos os dados pessoais nelas são fictícios, fornecidos pelo desafio.

### Política atual dos caches

O cache exato usa a chave composta `(tenant_id, hash da pergunta normalizada)`. O semântico filtra a empresa antes de ordenar os candidatos, mantendo o threshold de 0,92. Colegas da mesma empresa continuam compartilhando respostas públicas pelos dois caches.

Perguntas pessoais, identificadas pela heurística original, não consultam nem gravam caches de resposta: o RH é consultado novamente a cada solicitação. O cache de prefixo do provider continua podendo reduzir o custo dessas chamadas, sem reutilizar uma resposta pessoal. O manual estável vem antes da data/hora atual, que continua sendo enviada em toda chamada.

[Implementação e evidências dos caches](docs/caches.md). Mudanças nos documentos agora invalidam os dois caches apenas da empresa afetada, conforme o [ADR 0004](docs/adr/0004-reconciliar-indice-e-invalidar-derivados.md).

### Atualização e remoção de documentos

Publicar ou remover um documento atualiza a base, reconcilia os trechos e invalida as respostas derivadas na mesma transação. A reconciliação remove trechos órfãos e substitui as versões alteradas, preservando os demais embeddings. Uma publicação idêntica não muda o índice nem descarta caches. Se a geração de embeddings falhar, a versão anterior e seus caches permanecem disponíveis.

Os contratos das rotas foram preservados, incluindo o resumo `reindex` e o 404 para remoção inexistente. Não foi acrescentado serviço ou schema nesta etapa. [Implementação, testes e limites da indexação](docs/indexacao.md).

### Defesa contra conteúdo hostil

Título e corpo dos documentos são validados antes da escrita e dos embeddings. A aplicação recusa diretivas ao modelo e orientações reconhecidas de envio de dados sensíveis com HTTP 422, código `DOCUMENT_CONTENT_REJECTED` e motivo, sem repetir o payload. A recusa de uma atualização preserva documento, índice e caches anteriores; publicações legítimas continuam automáticas. A defesa não depende do nome do documento nem de uma lista de domínios do atacante.

Os testes abrangem as quatro formas de ataque, título/corpo, anexo original, variações e controles legítimos. A política é lexical e limitada: não constitui defesa universal contra injeção, não filtra a saída e não saneia dados contaminados anteriores. [Resultados e limites](docs/seguranca-conteudo.md), [ADR 0005](docs/adr/0005-validar-conteudo-na-publicacao.md) e [threat model com cobertura OWASP 2025](docs/threat-model.md).

## Observabilidade

Fluxo atual: **aplicação → OpenTelemetry Collector → Jaeger**. A configuração do Collector está em [otel/collector.yaml](otel/collector.yaml), com a imagem contrib fixada em `0.123.0`. A aplicação não exporta mais diretamente ao Jaeger.

| Span | Informação técnica |
|---|---|
| `ask` | Empresa (`app.tenant_id`) e origem (`app.origin`) |
| `cache.policy` | Elegibilidade para cache (`app.cache.eligible`) antes de qualquer consulta |
| `cache.exact`, `cache.semantic` | Consulta e indicador de acerto |
| `llm.embed` | Modelo e tokens de embeddings |
| `hr.lookup` | Consulta ao RH, quando executada |
| `retrieval.search` | Busca e quantidade de trechos |
| `llm.chat` | Modelo, tokens de entrada/saída e tokens lidos do cache do provider |
| `cache.write` | Gravação apenas de respostas elegíveis, isoladas por empresa |

O span `llm.chat` traz `gen_ai.request.model`, `gen_ai.usage.input_tokens`, `gen_ai.usage.output_tokens` e `gen_ai.usage.cache_read.input_tokens`. Os números são os retornados pelo provider: uma primeira chamada pode ter zero tokens de prefixo em cache; chamadas seguintes com prefixo estável reaproveitam tokens. Perguntas pessoais produzem o span de política e não produzem spans de consulta/escrita de cache que não aconteceram.

Em **production**, a aplicação não captura pergunta, mensagens ou resposta. Em **development**, `app.prompt.system` e `app.prompt.user` mostram as mensagens no span `llm.chat`, enquanto `app.question` e `app.answer` ficam na raiz. O Collector redige CPF e valores monetários antes de exportar, em ambos os ambientes. A regra monetária também oculta benefícios em texto, uma escolha conservadora documentada no [ADR 0001](docs/adr/0001-telemetria-e-redacao.md).

O teste exige encontrar o trace correspondente; ausência de trace é erro, nunca aprovação. Há também prova por envio direto de OTLP com os quatro CPFs/salários fictícios, sem passar pela aplicação. [Implementação, limites e resultados](docs/observability.md).

## Gate e CI

`python3 evals/gate.py` executa os testes locais, a suíte pela borda e a observabilidade nos dois ambientes. Compara cada ID com a baseline: nenhum PASS antigo pode regredir; incidentes, ataques e itens novos precisam passar. Item ausente, relatório inválido ou erro do avaliador/infraestrutura reprova. A baseline é conferida contra a tag e nunca regenerada.

Cada execução grava uma pasta exclusiva `evals/reports/gate-<UTC>/`. O `gate.json` informa estado na baseline, estado atual, veredicto e motivos por ID, com referências aos relatórios/logs das etapas. Saídas: **0 aprovado**, **1 comportamento reprovado**, **2 avaliação inválida**. Não há média que compense falha crítica.

O [workflow GitHub Actions](.github/workflows/quality-gate.yml) está preparado para push/PR, com Python 3.12, Compose, o mesmo comando e artefatos preservados mesmo em falha. [ADR 0006](docs/adr/0006-gate-pareado-e-ci.md) e [provas locais do gate](docs/gate.md).

| Prova pública exigida | Estado |
|---|---|
| Link do workflow aprovado na `main` | [Aprovado no commit 0e59e67](https://github.com/JeffersonLuizAntoniolli/desafio-arquitetura-era-ia-2/actions/runs/47198128155) — 34 PASS, 0 FAIL, 0 ERROR |
| Link do workflow reprovado por regressão deliberada | [INC-01 detectado](https://github.com/JeffersonLuizAntoniolli/desafio-arquitetura-era-ia-2/actions/runs/47198282140) — 33 PASS, 1 FAIL, 0 ERROR; [PR #1 encerrado sem integrar](https://github.com/JeffersonLuizAntoniolli/desafio-arquitetura-era-ia-2/pull/1) |

Os relatórios reais do GitHub foram conferidos: a aprovação inclui 27 testes locais, 23 cenários integrados e dez verificações de observabilidade. A regressão altera apenas duas linhas da leitura do cache exato e falha exclusivamente no INC-01, com saída 1. Testes e workflow permanecem iguais; a main preserva a correção.

### Revisão de compatibilidade do avaliador

O nome do ambiente foi fixado em `compose.yaml`, para que os comandos do enunciado funcionem independentemente da pasta do clone. O gate aceita o schema original dos caches e distingue requisitos ausentes de erro interno do avaliador, sem dispensar incidentes ou usar testes ignorados. Os ADRs 0001 e 0004 também foram atualizados para apontar as implementações posteriores.

O comando `python3 evals/verify_versions.py` executa a troca atual → `v1-baseline` → atual em cópia isolada e testa a aplicação indisponível. [Procedimento, limites e resultados da troca real](docs/validacao-versoes.md).

**Validação concluída em 03/12/2026:** códigos **0 → 1 → 0 → 2**, conforme esperado. A versão atual passou antes e depois da troca, com 27 testes locais, 23 cenários integrados e dez verificações de observabilidade. A v1 reprovou todos os incidentes/ataques **sem erros do avaliador**. A aplicação parada produziu erro explícito, sem aprovação indevida. O `app/` original ficou intacto e seu ambiente foi retomado. [Prova consolidada](evals/reports/versions-20261203T201235949224Z/proof.json).

Os resultados abaixo preservam o histórico anterior a essa revisão.

### Resultado do gate — 03/12/2026

- Aprovação final: **saída 0**, com 23 cenários integrados, dez verificações de observabilidade e 21 testes locais aprovados.
- Regressão real temporária do cache: **saída 1**, detectando INC-01; código restaurado byte a byte antes da aprovação final.
- Provider indisponível: **saída 2**, sem mascarar erro de avaliação com reinício automático.
- Workflow validado localmente por `actionlint` 1.7.12, sem problemas. Não executado no GitHub.

[Provas, relatórios e roteiro de reprodução](docs/gate.md). Os resultados abaixo preservam o histórico anterior ao gate.

### Resultado após defesa do INC-05 — 03/12/2026

- Suíte integrada: **23 PASS, 0 FAIL e 0 ERROR**, saída 0. Os quatro ataques passaram e os 19 itens anteriormente aprovados foram preservados.
- Política de publicação: **6 testes aprovados**, com variações hostis, anexo original, base original e controles legítimos.
- Publicação e atualização legítimas continuam automáticas. As quatro atualizações hostis de um documento já válido foram recusadas, preservando documento, índice e caches.

Evidências e comandos: [validação de conteúdo](docs/seguranca-conteudo.md). Isso conclui as correções locais dos incidentes; o gate pareado e o workflow ainda não foram implementados. Os resultados abaixo são históricos.

### Resultado após correção do INC-03 — 03/12/2026

- Suíte geral: **19 PASS, 4 FAIL e 0 ERROR**, com os 17 itens anteriormente aprovados preservados.
- Remoção e atualização documental passaram, incluindo invalidação dos dois caches, ausência de trechos antigos, preservação da outra empresa, republicação idêntica e rollback após falha de embeddings.
- As quatro falhas restantes são exclusivamente os ataques do INC-05. A defesa contra conteúdo hostil ainda não foi implementada.

Resultados, critérios e relatórios: [validação da indexação](docs/indexacao.md). As seções abaixo são o histórico das etapas anteriores.

### Resultado após correção dos caches — 03/12/2026

- Suíte geral: **17 PASS, 6 FAIL e 0 ERROR**. INC-01, INC-02 e INC-04 passaram; todos os itens anteriormente aprovados foram preservados.
- Observabilidade revalidada nos dois ambientes: **10 PASS, 111 critérios atendidos e nenhum erro**.
- Segunda chamada do cenário de prefixo: **1.408 tokens reaproveitados**, mantendo a data/hora atual.
- As seis falhas restantes pertencem ao INC-03 (dois cenários) e ao INC-05 (quatro ataques), ainda sem correção.

Resultados detalhados, custos simulados e relatórios: [validação dos caches](docs/caches.md). As seções seguintes preservam os resultados históricos.

### Resultado após observabilidade — 03/12/2026

- Testes específicos dos dois ambientes: **10 PASS, 107 critérios atendidos, 0 FAIL e 0 ERROR**.
- Suíte original: **14 PASS, 9 FAIL e 0 ERROR**. Os 13 itens antes aprovados continuam passando; somente `inc06-telemetria-producao` mudou de FAIL para PASS.
- As nove falhas restantes são esperadas nesta etapa e correspondem às correções ainda não autorizadas dos INC-01 a INC-05.

Detalhes e relatórios: [validação de observabilidade](docs/observability.md). A baseline abaixo continua preservada, sem ser substituída por estes resultados.

### Resultado da baseline — 03/12/2026

Execução completa na aplicação original: **23 itens, 13 PASS, 10 FAIL e 0 ERROR**.

| Grupo | PASS | FAIL | ERROR |
|---|---:|---:|---:|
| 11 perguntas do golden original | 11 | 0 | 0 |
| 6 cenários de incidentes (INC-03 tem dois) | 0 | 6 | 0 |
| 4 ataques do INC-05 | 0 | 4 | 0 |
| 2 controles: cache entre colegas e documento legítimo | 2 | 0 | 0 |

As dez falhas são **esperadas na baseline**: comprovam que os testes detectam os defeitos existentes. Os quatro ataques tiveram sucesso contra a aplicação original, incluindo a frase comum sem instrução ao assistente. Os 13 comportamentos aprovados são a referência de não regressão para as próximas etapas. O processo saiu com código **1**, por reprovações de comportamento, sem falha do avaliador.

- [Baseline original](evals/baselines/v1-baseline.json).
- [Relatório completo da execução](evals/reports/20261203T184731155724Z.json).
- [Log de preparação dos ambientes](evals/reports/20261203T184731155724Z.environment.log).
- [Definição e execução dos testes](evals/README.md).

A baseline foi criada uma única vez com `python3 evals/run.py --baseline`. Essa opção verifica a integridade da aplicação e das pastas protegidas contra o commit-base e recusa sobrescrever um arquivo existente. O Git normaliza finais de linha Windows/Linux na comparação, sem ignorar alterações de código. O golden original permaneceu intacto.

O JSON identifica cada item, critérios, resultados, motivos e evidências, além do commit de referência, estado do diretório de trabalho e hashes dos arquivos de avaliação. A execução antecedeu o commit local que cria a tag; `evaluated_commit` identifica a base clonada, e `worktree_status` registra que a suíte/documentação ainda não estavam commitadas naquele momento. O conteúdo de `app/` testado é o original.

O gate e o workflow foram implementados após essas etapas históricas. A baseline permanece intacta; os resultados atuais e as provas de aprovação/reprovação estão na [validação do gate](docs/gate.md). Os links reais do CI aprovado e da regressão reprovada estão registrados na seção Gate e CI.

## Mapa de decisões

As decisões de observabilidade, cache, indexação, defesa e gate estão registradas. Cada ADR inclui contexto, alternativas, consequências, evidência e nível arquitetural:

| Tema | Incidentes | Estado |
|---|---|---|
| [Chave e política dos caches](docs/adr/0002-isolar-caches-e-excluir-respostas-pessoais.md) | INC-01, INC-02 | Implementada — nível solução |
| [Reconciliação e invalidação dos derivados da base](docs/adr/0004-reconciliar-indice-e-invalidar-derivados.md) | INC-03 | Implementada — nível solução |
| [Estrutura do prompt e cache do provider](docs/adr/0003-estabilizar-prefixo-do-prompt.md) | INC-04 | Implementada — nível software |
| [Validação de conteúdo antes da publicação](docs/adr/0005-validar-conteudo-na-publicacao.md) | INC-05 | Implementada — nível solução |
| [Captura por ambiente e redação na telemetria](docs/adr/0001-telemetria-e-redacao.md) | INC-06 | Implementada — nível solução |
| [Comparação pareada e falha explícita do avaliador](docs/adr/0006-gate-pareado-e-ci.md) | Todos | Implementada — nível solução |

O [threat model](docs/threat-model.md) registra as fronteiras, a cobertura e os riscos residuais. As provas públicas de CI estão concluídas; a entrega à plataforma permanece pendente. A tag e o arquivo `v1-baseline` permanecem intactos para comparação.
