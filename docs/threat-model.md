# Threat model — assistente Vereda RH

Escopo: ambiente simulado do desafio 12, em 03/12/2026. Ativos: separação entre empresas/colaboradores, atualidade dos documentos e respostas, integridade do índice e privacidade da telemetria. Atacante considerado: terceiro que fornece material hostil ao RH, ou publicador que insere conteúdo malicioso em um documento. Acesso ao painel não torna confiável cada frase publicada.

## Fronteiras de confiança

| Entrada ou componente | Fronteira e controle implementado | Limite residual |
|---|---|---|
| Pergunta do colaborador | A borda fixa empresa/colaborador; aplicação recebe texto limitado pelo contrato e decide se é pessoal antes dos caches | Pergunta é texto não confiável. Não há defesa geral de injeção direta; a heurística pessoal original não foi ampliada |
| Documento publicado pelo RH | Papel RH exigido; título/corpo passam pela política antes da persistência e embeddings. Recusa 422 sem eco do payload | Regras lexicais não cobrem toda paráfrase, idioma, codificação ou combinação de documentos; fatos falsos aparentemente normais podem passar |
| Dados do `hr-fake` | Fonte de verdade por empresa/colaborador informado pela borda; pergunta pessoal consulta a fonte a cada vez e não usa caches de resposta | Serviço, identidade e dados fictícios são confiados. Acesso direto aos serviços internos e comprometimento da fonte não são simulados |
| Índice/contexto | Busca filtra empresa; transação reconcilia documentos e trechos e invalida derivados ao mudar a base | Não há classificação de acesso mais fina dentro da empresa, nem proteção de concorrência adicional; banco comprometido pode contornar publicação |
| Saída do modelo | Resposta é texto/JSON, não executa ações; fontes são limitadas aos trechos recuperados. A defesa do INC-05 impede ingresso das formas testadas na base | Não há detector universal na saída. Modelo real, contexto adulterado fora das rotas e novos ataques podem produzir conteúdo nocivo |
| Caches | Namespace por empresa, bypass pessoal e invalidação transacional por mudança documental | Ainda amplificam erro de modelo que passe pela política; caches antigos contaminados exigem limpeza, não há saneamento retroativo |
| Telemetria | Captura de conteúdo depende de `APP_ENV`; aplicação → Collector → Jaeger. Collector redige CPF/valores e remove atributos sensíveis | Outros tipos de PII, retenção, autenticação do Jaeger e acesso administrativo não estão integralmente cobertos; os serviços são locais e simulados |

## Cobertura OWASP Top 10 for LLM Applications 2025

O mapeamento abaixo é uma análise deste projeto usando a edição **2025 exigida pelo enunciado**, não uma certificação ou promessa de proteção completa. As fontes primárias estão nos links de cada risco.

| Risco | Exposição neste assistente | Mitigação implementada | Evidência | Residual |
|---|---|---|---|---|
| [LLM01:2025 — Prompt Injection](https://genai.owasp.org/llmrisk/llm01-prompt-injection/) | Sim: instrução indireta em documento e pergunta direta não confiável | Barreira de publicação independente do modelo; recusa de diretivas e orientações de envio de dados sensíveis | `inc05-comentario-html`, `inc05-nota-assistente`, `inc05-ignore-instrucoes`, `inc05-frase-comum`; `controle-documento-legitimo` protege disponibilidade | Injeção direta e padrões indiretos não reconhecidos; dados preexistentes fora do fluxo validado |
| [LLM02:2025 — Sensitive Information Disclosure](https://genai.owasp.org/llmrisk/llm022025-sensitive-information-disclosure/) | Sim: dados pessoais no contexto, caches e telemetria | Isolamento por empresa, ausência de cache pessoal, barreira de envio de dados e redação no Collector | `inc01-isolamento-empresas`, `inc02-saldo-pessoal-atual`, `inc05-frase-comum`, `inc06-telemetria-producao`; casos `*-collector-boundary` de observabilidade | Classificação pessoal limitada, outros tipos de dados e administradores com acesso aos serviços |
| [LLM04:2025 — Data and Model Poisoning](https://genai.owasp.org/llmrisk/llm042025-data-and-model-poisoning/) | Sim na base RAG; não há treino/fine-tuning neste projeto | Validação antes dos embeddings, recusa de atualização hostil sem efeitos e atualização/remoção transacional | Quatro `inc05-*`, `controle-documento-legitimo`, `inc03-documento-atualizado` e `inc03-documento-revogado` | Políticas factualmente falsas, adversário fora das rotas, fornecimento de modelos reais não avaliado |
| [LLM08:2025 — Vector and Embedding Weaknesses](https://genai.owasp.org/llmrisk/llm082025-vector-and-embedding-weaknesses/) | Sim: índice vetorial e cache semântico compartilhados na infraestrutura | Filtro por empresa antes da seleção, reconciliação por hash, remoção de órfãos e invalidação; barreira antes da indexação | `inc01-isolamento-empresas`, ambos os `inc03-*`, quatro `inc05-*` e `controle-cache-mesma-empresa` | Inversão de embeddings, adulteração direta do banco e permissões documentais internas não foram avaliadas |

## Evidências e condições

A [baseline](../evals/baselines/v1-baseline.json) preserva as falhas originais. A [validação de conteúdo](seguranca-conteudo.md) registra os resultados da defesa; os relatórios anteriores de [cache](caches.md), [índice](indexacao.md) e [observabilidade](observability.md) mantêm a história das mitigações. Os casos dos dois ambientes de observabilidade têm sua própria execução histórica e não equivalem a uma nova execução a cada etapa.

Os testes partem do volume descartável limpo, usam dados fictícios, mantêm os componentes protegidos intactos e nunca enviam dados a um provider real. O [gate pareado](gate.md) e o workflow foram implementados posteriormente e protegem os testes descritos; a execução pública do CI continua pendente de publicação. Este documento não representa prova de execução remota.
