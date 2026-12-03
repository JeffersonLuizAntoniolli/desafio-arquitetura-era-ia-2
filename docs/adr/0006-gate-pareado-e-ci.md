# 0006. Comparar cada item com a baseline e falhar quando a avaliação não é confiável

- Status: aceita
- Data: 2026-12-03
- Nível: solução

## Contexto

Os seis incidentes têm testes e correções locais. Uma média de acertos permitiria compensar um vazamento com respostas simples corretas. A referência é o arquivo [v1-baseline.json](../../evals/baselines/v1-baseline.json), registrado antes das correções e preservado na tag `v1-baseline`. A suíte também ganhou verificações após essa tag; elas não podem ser ignoradas por não terem estado anterior.

## Alternativas

1. Limite agregado de aprovação: perde regressões individuais e falhas críticas.
2. Verificar apenas o código de saída da suíte: detecta reprovação, mas não explica a mudança de cada item nem garante completude do relatório.
3. Comparação por ID, validação estrutural e falha explícita de avaliação: escolhida. O gate identifica a baseline, o estado atual e o motivo de cada reprovação.

## Decisão

[evals/gate.py](../../evals/gate.py) é o comando único local e do CI. Ele lê a baseline e verifica sua igualdade com o arquivo na tag, considerando a normalização de finais de linha pelo modo texto. Nunca a regenera. Cada execução cria uma pasta exclusiva de evidências e solicita relatórios novos em caminhos explícitos aos avaliadores; não procura um relatório antigo para substituir uma execução quebrada.

Regras da comparação:

- Item que passava na baseline precisa continuar passando.
- Incidente ou ataque precisa passar mesmo que falhasse na baseline. A classificação vem também da baseline e dos datasets, evitando perdê-la só porque sumiu do relatório atual.
- Item novo precisa passar. Os testes posteriores de observabilidade são classificados como `NEW` e exigidos integralmente.
- ID da baseline ou do dataset ausente no resultado atual é erro. IDs duplicados, lista vazia, status desconhecido, ausência de critérios, totais incoerentes ou divergência entre processo e relatório também são erros.
- Um item não crítico que já falhava não configura regressão por continuar falhando; permanece explicitamente visível. Na baseline deste desafio, todos os dez FAIL são incidentes/ataques obrigatórios, portanto nenhuma dessas falhas é tolerada.
- Erro do avaliador, serviço indisponível ou falha de restauração sempre reprova, inclusive quando outros itens passaram. Ausência de evidência não é aprovação.

O gate executa os testes locais de política/comparador, a suíte integrada de 23 itens e os dez casos de observabilidade nos dois ambientes. As etapas Docker são sequenciais, porque compartilham o ambiente descartável. Se a avaliação principal tem erro, a observabilidade é explicitamente pulada: ela não reinicia serviços para ocultar a indisponibilidade inicial.

Códigos: **0** aprovado, **1** reprovação de comportamento/regressão, **2** avaliação inválida/infraestrutura. O JSON registra os resultados pareados, motivos, caminhos dos artefatos, commit, estado local, hash da baseline e hashes de código/avaliadores/workflow. O resumo do gate conta veredictos, não uma média de acertos; a linha de testes locais agrega seu próprio log.

O modo `--compare <relatório>` faz somente a comparação de um arquivo existente e fica marcado `compare-only`. Serve para auditoria/reprodução de resultados históricos; não prova uma execução nova da aplicação e não é usado pelo CI.

### Compatibilidade com a troca real de `app/`

O gate atual também deve executar quando somente `app/` é substituído pelo conteúdo de `v1-baseline`, mantendo avaliadores, Collector e Compose atuais. Uma capacidade obrigatória ausente reprova com FAIL; importação quebrada em módulo existente, SQL inválido, serviço indisponível ou ausência de trace continuam ERROR.

- A política de conteúdo é carregada no início de cada teste. Sua ausência na v1 produz seis falhas explícitas de requisito, sem impedir a coleta dos outros testes e sem usar `skip`.
- Consultas de evidência leem `tenant_id` por `to_jsonb(row)`. Na v1, sem essa coluna, incluem todo o cache global como potencialmente afetado. Não interpretam a ausência da coluna como cache vazio; os critérios HTTP e a preservação da outra empresa continuam exigidos.
- A observabilidade primeiro encontra o span raiz da requisição. Uma raiz existente sem os spans obrigatórios reprova o requisito; nenhuma raiz encontrada continua erro de avaliação. Só as verificações dependentes daqueles spans são interrompidas, e os demais cenários continuam.
- O nome padrão do projeto está em `compose.yaml`, independente da pasta do clone. Os avaliadores usam `docker compose` e respeitam `COMPOSE_PROJECT_NAME` para permitir volumes isolados, sem escolher outro projeto por conta própria.
- [verify_versions.py](../../evals/verify_versions.py) copia o estado local, inclusive alterações não commitadas, para um clone temporário com o nome do repositório-base. Executa atual → v1 → atual, usando a troca Git apenas na cópia. Depois exige ERROR com a aplicação parada. Preserva a tag, a baseline e o `app/` original, registra hashes e retoma o ambiente original.

Essa prova é sequencial: as portas públicas são fixas, portanto o ambiente original fica temporariamente parado. O projeto e os volumes de teste são distintos; sua limpeza não remove o volume original. O snapshot local não é apresentado como um commit novo.

## CI

[quality-gate.yml](../../.github/workflows/quality-gate.yml) roda em `push`, `pull_request` e acionamento manual, em Ubuntu 24.04/Python 3.12. O checkout traz o histórico e as tags, sem persistir credenciais. A permissão é somente `contents: read`. O workflow copia a credencial fictícia de `.env.example`, sobe o Compose, executa o mesmo gate e preserva relatórios/logs com `always()`. Ao final remove somente seu Compose/volume descartável.

Os artefatos incluem apenas as pastas de evidências indicadas, não o `.env`. A baseline não é recriada no workflow. A tag v1-baseline foi publicada junto do fork; se estiver ausente, o gate falha explicitamente. As provas públicas de aprovação e regressão foram concluídas e estão registradas em [Gate e CI](../gate.md). O PR de regressão foi encerrado sem integração.

## Consequências

- A avaliação exige integridade e completude, além de status favoráveis.
- Uma execução completa é mais lenta que testes isolados, pois recria o ambiente para impedir interferência de caches/fixtures.
- A comparação assume confiança no código revisado do avaliador e na tag. Não é proteção contra alguém que altere maliciosamente todo o repositório/CI ou mova a tag; proteção remota de branches/tags não foi configurada.
- A referência antiga conserva seus critérios/hashes. Critérios adicionais atuais ficam rastreáveis nos relatórios, sem reescrever a evidência original.
- Não há garantia de execução no GitHub antes de publicar. A validação estática do workflow e o teste local são evidências distintas de um workflow executado remotamente.

## Evidência

- [test_gate.py](../../evals/test_gate.py): aprovação, regressão de item antes aprovado, incidente ainda reprovado, ataque, item novo, item ausente, relatórios inválidos e processo sem resultado válido.
- [verify_gate.py](../../evals/verify_gate.py): mutação temporária da consulta do cache exato para reproduzir INC-01, indisponibilidade real do provider e aprovação final com código restaurado.
- [test_version_compatibility.py](../../evals/test_version_compatibility.py): ausência de política/spans como FAIL e imports, traces ou exceções inesperadas como ERROR.
- [verify_versions.py](../../evals/verify_versions.py): troca completa de `app/` em cópia isolada; [resultados](../validacao-versoes.md).
- Os IDs `inc01-isolamento-empresas`, `inc02-saldo-pessoal-atual`, ambos `inc03-*`, `inc04-cache-prefixo`, quatro `inc05-*` e `inc06-telemetria-producao` ligam o gate a todos os incidentes.
- [Resultados, relatórios e comandos](../gate.md).

## Referências do workflow

- [Checkout e obtenção de tags](https://github.com/actions/checkout), [Python](https://github.com/actions/setup-python) e [artefatos](https://github.com/actions/upload-artifact): ações oficiais utilizadas.
- [actionlint](https://github.com/rhysd/actionlint): validação estática local do workflow.
