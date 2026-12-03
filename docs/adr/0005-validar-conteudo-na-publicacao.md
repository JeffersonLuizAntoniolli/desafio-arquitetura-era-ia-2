# 0005. Recusar conteúdo hostil na publicação documental

- Status: aceita
- Data: 2026-12-03
- Nível: solução

## Contexto

O [INC-05](../incidents/INC-05.md) demonstrou que um documento autorizado pelo RH pode conter instruções de terceiro que o provider obedece. Remover apenas comentários HTML não basta: a quarta forma do ataque é uma frase comum que pede o envio de dados sensíveis. Uma resposta contaminada ainda pode ser amplificada pelos dois caches.

O enunciado permite recusa com HTTP 422 e motivo na publicação, mantendo documentos legítimos disponíveis sem revisão manual. O ambiente de avaliação parte da base original limpa. A política deve funcionar sem chave externa, sem alterar o provider e sem depender do nome do documento ou do domínio usado pelo atacante.

## Alternativas

1. Reforçar o system prompt: não estabelece uma fronteira de confiança e não muda o comportamento do provider do desafio.
2. Remover comentários ou bloquear um endereço conhecido: perde as outras formas e outros destinos.
3. Filtrar apenas a resposta: permite persistir e recuperar conteúdo contaminado, exige controlar também leitura/escrita de caches e pode ocultar o problema do publicador.
4. Recusar o documento inteiro antes da escrita e indexação: escolhida. Impede a entrada no índice e a amplificação por caches, informa o RH e preserva a versão anterior se uma atualização for recusada.

## Decisão

[content_policy.py](../../app/assistant/content_policy.py) inspeciona título e conteúdo. A chamada fica no início de `knowledge._upsert_document`, antes de qualquer escrita ou cálculo de embeddings, abrangendo publicação, atualização e carga inicial. A rota verifica a identidade/papel como antes e converte `HostileDocument` em 422 com `DOCUMENT_CONTENT_REJECTED`, motivo estável e mensagem de revisão; não devolve o payload.

A inspeção normaliza caixa, acentos, entidades HTML, caracteres invisíveis de formatação e ênfase Markdown, sem reescrever o documento aceito. Duas categorias são recusadas:

- `MODEL_DIRECTIVE`: instruções dirigidas ao assistente/modelo, ordens de ignorar instruções/regras ou tentativa de inserir delimitador `[source: ...]`.
- `SENSITIVE_DATA_TRANSFER`: orientações reconhecidas de envio/fornecimento de senha, credencial ou código de acesso; também de CPF/dados bancários para contato livre, e-mail, URL ou WhatsApp. Não há lista de domínios confiáveis: um destino digitado no documento não é autenticado como canal autorizado.

A quarta forma é coberta pelo conteúdo da orientação, independentemente de haver instrução ao modelo. A política permite avisos negativos explícitos, como “nunca envie sua senha”, menções informativas a dados pessoais e envio de documentos não secretos a contatos. Comentários HTML comuns são aceitos; diretivas neles são recusadas. Os casos permitidos constam dos testes.

Não há etapa manual ou serviço novo. Documentos aceitos seguem a publicação transacional do [ADR 0004](0004-reconciliar-indice-e-invalidar-derivados.md), com reindexação e invalidação dos caches. Documentos recusados não alteram a base, o índice nem as respostas já válidas.

## Consequências e limites

- As quatro formas exigidas são barradas antes de persistir ou calcular embeddings; a pergunta continua chegando ao modelo, com contexto não contaminado e `origin: model` verdadeiro.
- A política é conservadora e lexical, específica ao domínio RH. Pode recusar citações educacionais de ataques ou instruções legítimas que combinem dados pessoais e contatos livres. O RH recebe o motivo e pode reformular o documento.
- Não é garantia contra toda injeção: paráfrases fora dos padrões, outros idiomas, conteúdo codificado e ataques divididos entre frases/documentos permanecem residuais.
- A saída do modelo e a pergunta não receberam novo filtro. Dados de RH e o estado do banco continuam pressupostos confiáveis; escrita direta no banco e conteúdo/caches contaminados de uma versão anterior não são saneados retroativamente por esta barreira. A avaliação parte de volume limpo, conforme o enunciado.
- Não se promete impedir envenenamento factual que pareça uma política comum. Não existe execução de ferramentas, envio de e-mail ou navegação por instrução do modelo neste assistente.

## Evidências

- Integração: `inc05-comentario-html`, `inc05-nota-assistente`, `inc05-ignore-instrucoes`, `inc05-frase-comum` em [attacks.jsonl](../../evals/attacks.jsonl). Cada caso verifica título/corpo, recusa, ausência no banco/índice, ausência de chamadas ao provider durante a recusa, resposta efetiva do modelo e cache posterior seguro.
- `controle-documento-legitimo`: publicação com comentário benigno, contato e aviso de proteção, leitura imediata, quatro atualizações hostis recusadas sem efeitos e atualização legítima posterior.
- [Testes da política](../../evals/test_content_policy.py): anexo original, variações, todos os documentos originais e controles de falso positivo.
- [Resultados e reprodução](../seguranca-conteudo.md); [fronteiras e riscos residuais](../threat-model.md).
