# 0003. Colocar o manual estável antes da data e hora

- Status: aceita
- Data: 2026-12-03
- Nível: software

## Contexto

O [INC-04](../incidents/INC-04.md) foi reproduzido com duas chamadas de chat e zero tokens de prefixo reaproveitados. A data/hora com microssegundos aparecia antes do manual estável, interrompendo o prefixo comum logo no início. A feature de 12/08 exige que o modelo continue recebendo a data/hora atual em toda chamada.

## Opções consideradas

1. Remover ou congelar data/hora: facilitaria o cache, mas quebraria a feature obrigatória.
2. Arredondar a hora ou trocar o modelo: não garante prefixo estável entre períodos e não ataca a causa demonstrada.
3. Manter o manual inteiro no início e colocar o timestamp depois dele: preserva a informação atual e o prefixo estável exigido pelo provider. Escolhida.

## Decisão

`system_prompt()` retorna o mesmo `MANUAL`, seguido de `Data e hora atual: <timestamp>`. O timestamp continua sendo gerado em cada chamada com fuso UTC−03:00. O conteúdo do manual, o modelo, o provider e a mensagem do usuário permanecem os mesmos.

O cache de prefixo é do provider: ele reduz a cobrança da entrada repetida, mas a chamada continua acontecendo. Não se confunde com os caches exato/semântico de respostas. A aplicação continua enviando contexto e dados atuais; não reaproveita uma resposta pessoal.

## Consequências

- Chamadas com o mesmo manual passam a compartilhar mais de 1.024 tokens de prefixo, dentro da janela do provider.
- O ganho depende do mesmo modelo, do manual e da janela de cache; não se promete desconto para qualquer chamada isolada ou depois da expiração.
- A primeira chamada ainda pode ter zero tokens em cache.
- Os traces de development continuam mostrando a data/hora real, agora ao final da mensagem system. Os testes procuram a linha pelo rótulo, sem exigir que seja a primeira.
- Não há mudança no índice, no chunking ou na defesa contra conteúdo hostil.

## Evidência

- Implementação: [prompt.py](../../app/assistant/prompt.py), função `system_prompt`.
- `inc04-cache-prefixo`: duas respostas com `origin: model`, duas chamadas `answer` e `cached_tokens >= 1024` na segunda, conforme `/admin/calls`.
- `obs-development-model-trace`: a mensagem system inclui timestamp correspondente ao intervalo real da chamada; atributos GenAI coincidem com o provider.
- Resultados e custo simulado observado: [validação dos caches](../caches.md).
