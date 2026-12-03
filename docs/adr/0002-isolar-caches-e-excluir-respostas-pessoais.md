# 0002. Isolar caches por empresa e excluir respostas pessoais

- Status: aceita
- Data: 2026-12-03
- Nível: solução

## Contexto

O [INC-01](../incidents/INC-01.md) demonstrou o vazamento do vale-refeição da Estrela para a Boreal pelos dois caches. O [INC-02](../incidents/INC-02.md) mostrou Carlos recebendo os 18 dias de Ana e o saldo de Ana desatualizado após alteração no RH. O cache precedia a classificação de pergunta pessoal e o acesso à fonte de verdade.

Os caches exato e semântico precisam continuar funcionando para políticas compartilháveis entre colaboradores da mesma empresa. A detecção pessoal por palavras-chave é parte da aplicação recebida e está fora do escopo de aprimoramento deste desafio.

## Opções consideradas

1. Desligar os caches: impede reaproveitamento válido e viola o requisito de custo.
2. Acrescentar apenas colaborador à chave: separa pessoas, mas conserva saldo antigo quando o RH muda; fragmenta desnecessariamente o cache de políticas públicas.
3. Empresa como namespace dos dois caches e bypass integral para perguntas pessoais: mantém o reaproveitamento permitido e consulta a fonte atual dos dados pessoais. Escolhida.

## Decisão

O cache exato usa a chave composta `(tenant_id, sha256(pergunta_normalizada))`. A normalização original é preservada. `tenant_id` também integra o filtro de leitura e o alvo de conflito da escrita. A mesma pergunta pode coexistir em empresas diferentes sem sobrescrever respostas.

O cache semântico armazena `tenant_id` e aplica `WHERE tenant_id = ...` **antes** de ordenar os vizinhos e escolher o primeiro. O threshold continua em 0,92. Não basta buscar globalmente e rejeitar o primeiro resultado depois, pois isso perderia um candidato válido da empresa correta.

Em `main.ask`, a política é decidida antes de consultar qualquer cache, usando `hr.is_personal` já existente. Perguntas pessoais não leem nem escrevem os caches de respostas. A aplicação consulta o RH a cada solicitação pessoal identificada e usa seu valor atual. Para políticas públicas, os dois caches permanecem ativos e compartilhados dentro da empresa.

O span `cache.policy` registra `app.cache.eligible`. Perguntas pessoais não produzem spans de consulta/escrita de cache que não ocorreram. O cache de prefixo do provider continua independente desta política: pode baratear uma chamada pessoal sem reutilizar sua resposta.

## Consequências

- Isolamento de empresa é explícito no banco e na consulta, sem depender do modelo.
- Dados pessoais mutáveis não ficam persistidos nos caches de respostas; o custo de reconsultar o modelo/RH é aceito para manter atualidade.
- Não foi ampliada a heurística de identificação pessoal; seus limites conhecidos permanecem fora de escopo.
- O schema dos caches mudou. Como a aplicação cria tabelas com `CREATE TABLE IF NOT EXISTS`, o ambiente de teste deve ser recriado com volume limpo. A migração de caches antigos está explicitamente fora do enunciado; não foi implementada.
- Esta decisão não trata a invalidação por mudança dos documentos. O INC-03 foi implementado posteriormente no [ADR 0004](0004-reconciliar-indice-e-invalidar-derivados.md), complementando esta política.

## Evidência

- Implementação: [cache.py](../../app/assistant/cache.py), [db.py](../../app/assistant/db.py) e política em [main.py](../../app/assistant/main.py).
- `inc01-isolamento-empresas` verifica ambos os caminhos entre empresas.
- `inc02-saldo-pessoal-atual` verifica Carlos com 7 dias, Ana com 16 após mudança, origem `model` nas quatro chamadas e zero registros nos dois caches ao fim de perguntas apenas pessoais.
- `controle-cache-mesma-empresa` verifica reutilização exata e semântica entre colegas, sem chamadas `answer` adicionais.
- Resultados: [validação dos caches](../caches.md).
