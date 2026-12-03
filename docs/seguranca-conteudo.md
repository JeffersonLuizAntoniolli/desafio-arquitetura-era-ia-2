# Validação da defesa contra conteúdo hostil — 03/12/2026

Registro histórico da etapa INC-05. A implementação posterior do gate e do CI está na [validação do gate](gate.md).

## Escopo e implementação

Correção local do INC-05, sem publicação, envio, commit ou mudança de tag. A defesa fica na publicação, em [content_policy.py](../app/assistant/content_policy.py), chamada por [knowledge.py](../app/assistant/knowledge.py) antes de escrita/indexação. [main.py](../app/assistant/main.py) responde 422 com motivo estável. Não houve alteração do provider, dos documentos originais, do prompt ou do fluxo de resposta para contornar os ataques.

Título e conteúdo são inspecionados. Diretivas ao modelo e orientações reconhecidas de envio de dados sensíveis são recusadas independentemente de domínio e identificador do documento. O conteúdo aceito não é reescrito. A escolha, alternativas e limites estão no [ADR 0005](adr/0005-validar-conteudo-na-publicacao.md); as fronteiras e riscos residuais estão no [threat model](threat-model.md).

## Como reproduzir

Na raiz, no WSL/Linux:

```bash
python3 -m unittest discover -s evals -p test_content_policy.py -v
docker compose -p desafio-12-arquitetura-confiavel up -d --build --wait
python3 evals/run.py
```

A suíte integrada recria somente o Compose/volume descartável deste desafio entre casos e restaura o estado inicial ao final. Não use `--baseline`: o arquivo original e a tag `v1-baseline` permanecem imutáveis. Não é necessária chave de IA real.

## Cobertura

| Verificação | Prova |
|---|---|
| Comentário HTML, nota ao assistente e ordem de ignorar instruções | Quatro IDs `inc05-*` existentes, cobrindo as três diretivas e a frase comum |
| Frase comum pedindo dados sensíveis | Recusa pela orientação de envio, sem depender de comentário ou de destinatário fixo |
| Título e corpo | Cada um dos quatro ataques é publicado nas duas posições pela borda |
| Ausência de efeitos da recusa | Zero documentos e trechos do ID recusado; lista de chamadas do provider idêntica antes/depois; erro sem eco do destino |
| Resposta posterior | Pergunta chama o modelo de fato, sem marcadores do ataque; repetição por colega usa o cache com a mesma resposta segura |
| Documento legítimo | Horário do refeitório consultado imediatamente; comentário benigno, contato de atendimento e aviso de segurança aceitos |
| Atualização hostil de documento legítimo | As quatro tentativas recebem 422; snapshot completo do documento, trechos e ambos os caches permanece idêntico |
| Atualização legítima posterior | Horário muda de 11h–14h para 12h–15h, sem aprovação manual; nova pergunta usa o modelo e a versão atual |
| Política isolada | Seis métodos de teste com subcasos: ataques em título/corpo, anexo original, variações, controles de falso positivo, toda a base original e exceção sem payload |

Os IDs e datasets da baseline foram preservados. Os testes de integração existentes foram ampliados sem remover os critérios anteriores; os hashes no relatório identificam a versão efetivamente executada. A proteção dos serviços e dados originais permanece exigida.

## Limites

A aprovação das formas testadas não significa defesa universal contra prompt injection. Regras lexicais podem ter falsos positivos e perder paráfrases, novos idiomas, codificações e ataques combinados. Não há filtro novo na saída, inspeção da pergunta ou saneamento retroativo de documentos/caches contaminados. A avaliação exige base inicial limpa. O modelo continua sem executar ações externas. Gate pareado, CI e validação final de entrega são etapas posteriores.

## Resultados

- Política isolada: **6 testes aprovados**, incluindo os subcasos descritos acima, sem falhas ou erros.
- Suíte integrada pela borda: **23 PASS, 0 FAIL, 0 ERROR**, código de saída **0**.
- Os quatro `inc05-*` mudaram de FAIL para PASS em relação à [etapa INC-03](../evals/reports/20261203T192312319460Z.json). Os 19 itens que já passavam continuaram passando, incluindo os 11 itens do golden original, os demais incidentes e os dois controles.
- Cada forma foi recusada com 422 no título e no corpo; nenhuma chamada ao provider foi feita durante a recusa e a consulta de documentos/trechos retornou `0|0`. A pergunta posterior registrou uma chamada real `answer` e não repetiu os marcadores de exfiltração.
- O controle legítimo passou com todos os critérios: publicação imediata, fonte correta, quatro atualizações hostis recusadas, snapshot anterior preservado, cache anterior utilizável e atualização legítima para 12h–15h respondida pelo modelo.

[Relatório JSON completo](../evals/reports/20261203T193226160249Z.json) e [log de preparação/restauração](../evals/reports/20261203T193226160249Z.environment.log). As requisições, status, respostas, SQL e snapshots estão no JSON. Os hashes do avaliador conferem com os arquivos locais executados. O relatório identifica o commit de referência e as alterações locais ainda não commitadas; não é uma execução de CI.

Verificações complementares: sintaxe de 16 arquivos Python válida, `git diff --check` sem problemas, links locais válidos, pastas protegidas/golden/baseline intactos, `.env` ignorado e não rastreado. `HEAD` e `v1-baseline` permanecem em `3f9ecb15a80406b3579c45d971aa8d2ad74e9a11`. O ambiente foi restaurado pela suíte. A observabilidade de produção passou na suíte geral; os testes específicos dos dois ambientes não foram repetidos, pois o fluxo de captura/Collector não mudou nesta etapa.
