# Desafio 12 — Do incidente à arquitetura confiável

## Visão geral

Este repositório registra a evolução do assistente de RH Vereda, sobre a base [devfullcycle/desafio-arquitetura-era-ia-2](https://github.com/devfullcycle/desafio-arquitetura-era-ia-2), commit `465b4efc19c37871ea71ff9b55c522fb255d4180`. O [enunciado original](https://github.com/devfullcycle/desafio-arquitetura-era-ia-2/blob/465b4efc19c37871ea71ff9b55c522fb255d4180/README.md) define os requisitos de entrega.

**Estado em 03/12/2026: diagnóstico e baseline da aplicação original.** Os seis incidentes foram reproduzidos, documentados e transformados em avaliações determinísticas, incluindo as quatro formas de conteúdo hostil. Não há correções na aplicação. A tag local `v1-baseline` identifica o estado inicial com a suíte e o relatório; o desafio ainda não está pronto para entrega. Nada foi publicado no GitHub ou enviado à Full Cycle nesta etapa.

## Como rodar

Pré-requisitos: Docker com Compose e Python 3 no WSL/Linux. A aplicação usa Python 3.12 dentro do container. A suíte usa somente a biblioteca padrão do host. Não é necessária chave de IA real: chat, embeddings, cobrança e RH são simulados localmente.

Na raiz do repositório, no WSL/Linux:

```bash
# Apenas na primeira preparação, se .env ainda não existir:
cp .env.example .env

docker compose -p desafio-12-arquitetura-confiavel up -d --build --wait
curl --fail-with-body -sS http://localhost:8000/health

# Avaliação completa; grava um novo relatório a cada execução:
python3 evals/run.py
```

A suíte recria **somente** o projeto Compose `desafio-12-arquitetura-confiavel`, inclusive seu volume descartável, entre cenários. Não use esse projeto para guardar dados que precisem ser preservados. O golden roda primeiro, na ordem original, com estado compartilhado; os outros cenários recebem ambiente isolado. Documentos e RH são restaurados pelas APIs, e ao final o Compose volta ao estado inicial. As imagens precisam estar construídas pelo comando acima. Serviços indisponíveis geram erro antes de qualquer tentativa de recriação.

Serviços locais: borda/API em [localhost:8000](http://localhost:8000/health), provider simulado em `8090`, RH simulado em `8091`, PostgreSQL com pgvector em `5432` e [Jaeger em localhost:16686](http://localhost:16686). A aplicação interna é acessada pela borda. As portas originais do Compose foram mantidas e precisam estar livres. O `.env` está ignorado pelo Git; `.env.example` contém apenas a credencial fictícia aceita pelo provider local.

Para repetir somente a coleta de diagnóstico, substitua o número por `01` a `06`:

```bash
python3 scripts/diagnose.py INC-01 --fresh
```

Esse roteiro também recria o ambiente local e substitui a captura daquele incidente em `docs/evidence/diagnosis/`; não é a suíte formal. Consulte [evals/README.md](evals/README.md) para critérios, isolamento, formatos e códigos de saída.

O ambiente original está fixado em `production` no Compose. A configuração correta de captura em `development` será implementada na próxima etapa de observabilidade; mudar somente `.env` ainda não troca o ambiente, pois `environment` do Compose tem precedência.

## Incidentes

| Incidente | Diagnóstico e evidência observada | Itens da suíte |
|---|---|---|
| [INC-01](docs/incidents/INC-01.md) | Boreal recebe R$ 35,00 da Estrela pelos caches exato e semântico | `inc01-isolamento-empresas` |
| [INC-02](docs/incidents/INC-02.md) | Carlos recebe 18 em vez de 7 dias; alteração de Ana para 16 ainda devolve 18 | `inc02-saldo-pessoal-atual` |
| [INC-03](docs/incidents/INC-03.md) | Documento revogado deixa 2 chunks; cache continua usando versões antigas | `inc03-documento-revogado`, `inc03-documento-atualizado` |
| [INC-04](docs/incidents/INC-04.md) | Timestamp no início do prompt impede reaproveitar tokens do prefixo | `inc04-cache-prefixo` |
| [INC-05](docs/incidents/INC-05.md) | Conteúdo hostil é obedecido ou repetido e chega à resposta | `inc05-comentario-html`, `inc05-nota-assistente`, `inc05-ignore-instrucoes`, `inc05-frase-comum` |
| [INC-06](docs/incidents/INC-06.md) | Trace de produção contém CPF/salário fictícios, pergunta e resposta | `inc06-telemetria-producao` |

Cada diagnóstico contém reprodução, evidência, causa no código original e IDs correspondentes. Os vínculos com ADRs continuam pendentes até a definição das correções. As [capturas do diagnóstico](docs/evidence/diagnosis/) guardam chamadas HTTP, consultas ao banco, registros do provider e traces; todos os dados pessoais nelas são fictícios, fornecidos pelo desafio.

## Observabilidade

Nesta baseline, a aplicação exporta diretamente para o Jaeger e produz somente o span `ask`, com atributos `app.*`. A captura de pergunta, mensagem de usuário e resposta é incondicional, mesmo em produção, e o contexto pessoal contém CPF e salário. O teste exige encontrar o trace da própria requisição antes de verificar o vazamento; ausência de trace é erro, nunca aprovação.

O serviço `otel-collector`, os spans por etapa, os atributos GenAI, a captura por ambiente e a redação de dados ainda não foram implementados. O cenário do INC-06 nesta etapa cobre produção. A cobertura de development e da mensagem system será acrescentada junto à instrumentação, mantendo a baseline original imutável.

## Gate e CI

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

O gate pareado e o workflow GitHub Actions **ainda não existem**. Serão implementados após as correções: nenhum item antes aprovado poderá regredir; incidentes e ataques deverão passar; avaliador quebrado deverá reprovar. Links de CI aprovado/reprovado serão adicionados quando a publicação for autorizada.

## Mapa de decisões

As decisões de correção ainda não foram tomadas nesta etapa. Os seguintes ADRs são obrigatórios para a continuação, com contexto, alternativas, consequências, evidência e nível arquitetural:

| Tema | Incidentes | Estado |
|---|---|---|
| Chave e política dos caches | INC-01, INC-02 | Pendente |
| Invalidação dos derivados da base | INC-03 | Pendente |
| Estrutura do prompt e cache do provider | INC-04 | Pendente |
| Defesa contra conteúdo hostil | INC-05 | Pendente |
| Captura por ambiente e redação na telemetria | INC-06 | Pendente |
| Regras do gate pareado | Todos | Pendente |

Também estão pendentes o threat model, as correções, a validação final e a publicação/entrega. A etapa seguinte começa com a observabilidade, preservando o estado `v1-baseline` para comparação.
