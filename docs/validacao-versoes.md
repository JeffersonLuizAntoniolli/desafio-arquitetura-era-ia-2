# Validação da troca de versões — desafio 12

## Ajustes da revisão

1. `compose.yaml` declara o nome padrão `desafio-12-arquitetura-confiavel`. Os avaliadores usam esse mesmo Compose, sem nome fixo independente no Python. `COMPOSE_PROJECT_NAME` pode selecionar um ambiente isolado.
2. O gate continua executando com `app/` da `v1-baseline`: política inexistente produz FAIL explícito; consultas aos caches aceitam o schema global original; uma raiz de trace sem as etapas obrigatórias produz FAIL. Imports quebrados, SQL inválido, ausência de trace e indisponibilidade continuam ERROR. Não há testes ignorados nem atualização da baseline histórica.
3. ADRs 0001 e 0004 corrigem as pendências antigas; ADR 0006 explica a compatibilidade e seus limites.

## Reprodução

Na raiz do repositório, em WSL/Linux, com Docker disponível e uso exclusivo das portas do desafio:

```bash
cp .env.example .env
docker compose up -d --build --wait
python3 -m unittest discover -s evals -p 'test_*.py' -v
python3 evals/verify_versions.py
```

O script faz um clone **local** temporário chamado `desafio-arquitetura-era-ia-2`, sem remotos nem commits novos, e copia o estado de trabalho atual. A configuração padrão é conferida nessa pasta. Só então seleciona um nome de projeto exclusivo, copia a credencial fictícia de `.env.example` e sobe outro banco/volume. O `.env` original não é copiado.

O ambiente original fica parado para liberar as portas fixas. Na cópia, executa o gate completo atual, remove o volume de teste e usa `git checkout --no-overlay v1-baseline -- app`. O índice da cópia inclui previamente os arquivos novos para que também sejam retirados na troca. Confere que `app/` corresponde à tag e não contém arquivos extras. Avaliadores, datasets, Compose e Collector permanecem atuais.

Depois de avaliar a v1, remove novamente só o volume de teste, restaura o snapshot de `app/` byte a byte e executa outro gate completo. Como a versão atual ainda não está commitada, a restauração usa o snapshot, não afirma restaurar uma `main` nova. Finalmente para a aplicação isolada e exige saída 2 por indisponibilidade.

As evidências são copiadas para `evals/reports/`; a cópia temporária e seu volume são removidos. O ambiente original é retomado, preservando seus dados. Interrupção abrupta da máquina pode exigir limpeza manual do projeto temporário e retomada do original; o caminho/projeto estão registrados nos logs.

## Resultados

Execução local de **03/12/2026**, concluída com saída **0** no script de prova. A configuração padrão foi resolvida na pasta `desafio-arquitetura-era-ia-2` como `desafio-12-arquitetura-confiavel`, confirmando a independência do nome da pasta. A execução usou o projeto separado `desafio12-versions-20261203t201235949224z`.

| Etapa real | Saída | Resultado do gate | Evidência |
|---|---:|---|---|
| Versão atual, antes da troca | 0 | 34 PASS, 0 FAIL, 0 ERROR | [Gate atual](../evals/reports/gate-20261203T201256060064Z/gate.json) |
| Somente `app/` trocado pela `v1-baseline` | 1 | 16 PASS, 18 FAIL, 0 ERROR | [Gate da v1](../evals/reports/gate-20261203T201853129489Z/gate.json) |
| Versão atual restaurada byte a byte | 0 | 34 PASS, 0 FAIL, 0 ERROR | [Gate restaurado](../evals/reports/gate-20261203T202451508390Z/gate.json) |
| Aplicação isolada parada | 2 | 1 PASS, 24 ERROR; observabilidade não reiniciada | [Indisponibilidade](../evals/reports/gate-20261203T203013407188Z/gate.json) |

Nas duas execuções aprovadas, os **27 testes locais**, os **23 cenários integrados** e as **dez verificações de observabilidade** passaram. Os 34 veredictos agregam os 27 testes locais numa linha; não são 34 testes unitários. Os seis testes locais novos cobrem a distinção entre FAIL e ERROR.

Na execução real da v1:

- Suíte integrada: **12 PASS, 11 FAIL, 0 ERROR**. Os 11 itens do golden passaram; todos os dez cenários dos incidentes/ataques reprovaram. O controle de cache entre colegas também passou.
- O controle de documento legítimo reprovou nos critérios acrescentados após a baseline: rejeitar atualização hostil preservando o estado anterior e invalidar a resposta após atualização legítima. Por isso esta execução não reproduz exatamente o antigo total 13 PASS/10 FAIL. O arquivo histórico continua intocado.
- Testes locais: **21 PASS e seis falhas explícitas de política obrigatória ausente**, sem testes ignorados ou erros de importação. As outras verificações continuaram executando.
- Observabilidade: **4 PASS e 6 FAIL**, sem ERROR. Roteamento e proteção do Collector passaram nos dois ambientes; os traces da v1 não possuem os spans de etapa exigidos. A ausência foi registrada como falha do requisito, sem confundi-la com falta de trace.

Com a aplicação parada, os 27 testes locais ainda passaram, mas a avaliação integrada produziu 23 ERROR e um erro de infraestrutura. O gate retornou **2**, sem tentar curar a indisponibilidade reiniciando os serviços.

A [prova consolidada](../evals/reports/versions-20261203T201235949224Z/proof.json) registra os quatro códigos **0, 1, 0, 2**, hashes por arquivo em cada versão e `source_app_unchanged: true`, sem erros de restauração ou limpeza. O `app/` original permaneceu intacto. O projeto/volume temporário foram removidos e os sete serviços originais retomados; nenhum serviço de outro desafio foi alterado.

`HEAD` e `v1-baseline` permanecem em `3f9ecb15a80406b3579c45d971aa8d2ad74e9a11`. Os gates avaliam snapshots locais não commitados, identificados pelos hashes, sem apresentá-los como um commit novo. `.env` permanece ignorado e não rastreado. Não houve commit, publicação nem envio.

## Limite da evidência

Essa prova é local e usa o estado de trabalho identificado por hashes. Não substitui os links públicos exigidos de CI aprovado e de regressão reprovada no GitHub. Publicação, commits e envio à plataforma não fazem parte desta etapa.
