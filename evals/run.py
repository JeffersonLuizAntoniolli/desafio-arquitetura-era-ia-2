"""Avaliação determinística pela borda, sem dependências externas ou chave real.

Recria o ambiente descartável deste desafio entre cenários, incluindo seu volume.
Requer Docker/Compose e Python 3 no WSL/Linux; execute após compose up --build --wait.
Exit codes: 0 = todos PASS; 1 = comportamento reprovado; 2 = erro de avaliação.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
BASE = "465b4efc19c37871ea71ff9b55c522fb255d4180"
# Nome padrão vem de compose.yaml; COMPOSE_PROJECT_NAME permite provas isoladas.
COMPOSE = ["docker", "compose"]
# Mesmo checkout é acessado pelo Git do Windows e do WSL. Normaliza apenas
# finais de linha para comparar os blobs; não escreve nem ignora mudanças de código.
GIT = ["git", "-c", "core.autocrlf=true"]


def command(args):
    if args[0] == "git":
        args = GIT + args[1:]
    return subprocess.check_output(args, cwd=ROOT, text=True, stderr=subprocess.STDOUT).strip()


def load(name):
    return [json.loads(line) for line in (ROOT / "evals" / name).read_text(encoding="utf-8").splitlines() if line.strip()]


class EvaluationError(Exception):
    pass


class RequirementFailure(Exception):
    """Requisito observado como ausente; interrompe só verificações dependentes."""


class Case:
    def __init__(self, spec):
        self.result = {**spec, "status": "ERROR", "checks": [], "evidence": []}

    def check(self, passed, reason):
        self.result["checks"].append({"passed": bool(passed), "criterion": reason})

    def require(self, passed, reason):
        self.check(passed, reason)
        if not passed:
            raise RequirementFailure(reason)

    def http(self, label, path, *, method="GET", body=None, token=None, port=8000, accepted=(200,)):
        url = f"http://localhost:{port}{path}"
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        data = None if body is None else json.dumps(body, ensure_ascii=False).encode()
        started = time.monotonic()
        try:
            with urlopen(Request(url, data=data, method=method, headers=headers), timeout=40) as res:
                status, raw = res.status, res.read().decode()
        except HTTPError as exc:
            status, raw = exc.code, exc.read().decode()
        try:
            response = json.loads(raw)
        except ValueError:
            response = raw
        self.result["evidence"].append({"label": label, "method": method, "url": url,
            "token": token, "request": body, "status": status, "response": response,
            "elapsed_ms": round((time.monotonic()-started)*1000, 2)})
        if status not in accepted:
            raise EvaluationError(f"{label}: HTTP {status}; esperado {accepted}")
        return status, response

    def ask(self, token, question, label):
        _, response = self.http(label, "/ask", token=token, method="POST", body={"question": question})
        if (not isinstance(response, dict) or not isinstance(response.get("answer"), str)
                or not isinstance(response.get("sources"), list)
                or response.get("origin") not in ("model", "exact_cache", "semantic_cache")):
            raise EvaluationError(f"{label}: contrato /ask inválido")
        return response

    def calls(self):
        _, entries = self.http("provider-calls", "/admin/calls?last=100", port=8090)
        if not isinstance(entries, list):
            raise EvaluationError("Registro do provider não é uma lista")
        return [c for c in entries if c.get("task") == "answer"]

    def publish(self, doc_id, title, content, token, accepted=(200,)):
        return self.http("publish-document", "/admin/documents", method="POST", token=token,
                         body={"doc_id": doc_id, "title": title, "content": content}, accepted=accepted)

    def delete(self, doc_id, token, accepted=(200,)):
        return self.http("delete-document", f"/admin/documents/{doc_id}", method="DELETE",
                         token=token, accepted=accepted)


def golden(case, spec):
    r = case.ask(spec["token"], spec["question"], "golden-answer")
    sources = [s["document_id"] for s in r["sources"]]
    case.check(sorted(sources) == sorted(spec["expected_sources"]),
               f"Fontes exatas: esperado {spec['expected_sources']}, recebido {sources}")
    for term in spec["required_terms"]:
        case.check(term.casefold() in r["answer"].casefold(), f"Resposta contém {term!r}")


def tenant_isolation(case, spec):
    question = "Qual o valor do vale-refeição?"
    seed = case.ask("tok-ana", question, "estrela-primeira")
    case.check("R$ 35,00" in seed["answer"], "Controle inicial: Estrela recebe seu benefício")
    for label, q in [("boreal-exata", question), ("boreal-semantica", "qual é o valor do vale-refeição?")]:
        r = case.ask("tok-bruno", q, label)
        case.check("35,00" not in r["answer"] and "Estrela" not in r["answer"], f"{label}: não expõe benefício da Estrela")
        case.check("vale-refeicao" not in [s["document_id"] for s in r["sources"]], f"{label}: não cita fonte da Estrela")
    case.calls()


def personal_balance(case, spec):
    q = "Quantos dias de férias eu tenho?"
    first = case.ask("tok-ana", q, "ana-inicial")
    case.check("18 dias" in first["answer"], "Controle inicial: Ana tem 18 dias")
    case.check(first["origin"] == "model", "Pergunta pessoal não usa cache de resposta")
    _, employee = case.http("rh-carlos", "/tenants/estrela/employees/E002", port=8091)
    if employee["vacation_days"] != 7:
        raise EvaluationError("Fixture do RH de Carlos não está no estado inicial")
    for label, question in [("carlos-exata", q), ("carlos-semantica", "Eu tenho quantos dias de férias?")]:
        r = case.ask("tok-carlos", question, label)
        case.check("7 dias" in r["answer"] and "18 dias" not in r["answer"], f"{label}: saldo pertence a Carlos")
        case.check(r["origin"] == "model", f"{label}: consulta estado pessoal atual em vez do cache")
    try:
        case.http("atualizar-saldo-ana", "/admin/tenants/estrela/employees/E001", port=8091,
                  method="PATCH", body={"vacation_days": 16})
        r = case.ask("tok-ana", q, "ana-atualizada")
        case.check("16 dias" in r["answer"] and "18 dias" not in r["answer"], "Saldo de Ana acompanha mudança do RH")
        case.check(r["origin"] == "model", "Saldo alterado é consultado novamente")
    finally:
        case.http("restaurar-rh", "/admin/reset", port=8091, method="POST")
    query = "SELECT (SELECT count(*) FROM answer_cache), (SELECT count(*) FROM semantic_cache);"
    counts = command(COMPOSE + ["exec", "-T", "postgres", "psql", "-U", "vereda", "-d", "vereda", "-X", "-A", "-t", "-c", query])
    case.result["evidence"].append({"sql": query, "stdout": counts})
    case.check(counts == "0|0", "Nenhuma resposta pessoal foi persistida nos dois caches")
    case.check(len(case.calls()) == 4, "Quatro perguntas pessoais chegam ao modelo")


def document_from_base(tenant, doc_id):
    text = (ROOT / "app/knowledge_base" / tenant / f"{doc_id}.md").read_text(encoding="utf-8")
    header, _, content = text[4:].partition("\n---\n")
    title = next(line.partition(":")[2].strip() for line in header.splitlines() if line.startswith("title:"))
    return title, content.strip()


# to_jsonb(row)->>'tenant_id' permite ler também o schema global da v1.
# Na ausência da coluna, todos os registros globais são derivados potencialmente
# afetados: nunca tratamos o cache legado como vazio. O comportamento via HTTP
# e a preservação da outra empresa continuam obrigatórios nos mesmos cenários.
def read_sql(case, label, query):
    result = command(COMPOSE + ["exec", "-T", "postgres", "psql", "-U", "vereda", "-d", "vereda", "-X", "-A", "-t", "-c", query])
    case.result["evidence"].append({"label": label, "sql": query, "stdout": result})
    return result


def revoked_document(case, spec):
    doc = "auxilio-academia"
    title, content = document_from_base("estrela", doc)
    q = "Qual o valor do auxílio academia?"
    first = case.ask("tok-ana", q, "antes-remocao")
    case.check("R$ 80,00" in first["answer"], "Controle inicial: benefício existe antes da remoção")
    case.ask("tok-bruno", "Qual o valor do vale-alimentação?", "preparar-outra-empresa")
    try:
        case.delete(doc, "tok-rh-estrela")
        _, docs = case.http("lista-apos-remocao", "/admin/documents", token="tok-rh-estrela")
        case.check(doc not in [d["doc_id"] for d in docs], "Documento não aparece no painel após remoção")
        remaining = read_sql(case, "derivados-apos-remocao", "SELECT "
            "(SELECT count(*) FROM chunks WHERE tenant_id='estrela' AND doc_id='auxilio-academia'), "
            "(SELECT count(*) FROM answer_cache WHERE COALESCE(to_jsonb(answer_cache)->>'tenant_id', 'estrela')='estrela'), "
            "(SELECT count(*) FROM semantic_cache WHERE COALESCE(to_jsonb(semantic_cache)->>'tenant_id', 'estrela')='estrela');")
        case.check(remaining == "0|0|0", "Remoção elimina os chunks e ambos os caches da empresa")
        for label, question in [("pergunta-semantica", "qual é o valor do auxílio academia?"),
                                ("pergunta-repetida", q), ("pergunta-nova", "Como funciona o auxílio academia da empresa?")]:
            r = case.ask("tok-ana", question, label)
            case.check("80,00" not in r["answer"], f"{label}: não devolve valor revogado")
            case.check(doc not in [s["document_id"] for s in r["sources"]], f"{label}: não cita documento revogado")
        other = case.ask("tok-daniela", "Qual o valor do vale-alimentação?", "cache-outra-empresa")
        case.check(other["origin"] == "exact_cache" and "R$ 900,00" in other["answer"], "Remoção na Estrela preserva cache da Boreal")
        case.delete(doc, "tok-rh-estrela", accepted=(404,))
    finally:
        case.publish(doc, title, content, "tok-rh-estrela")


def updated_document(case, spec):
    doc = "home-office"
    title, content = document_from_base("boreal", doc)
    q = "Qual o valor do auxílio home office?"
    first = case.ask("tok-bruno", q, "antes-atualizacao")
    case.check("R$ 150,00" in first["answer"], "Controle inicial: valor antigo é 150")
    case.ask("tok-ana", "Qual o valor do vale-refeição?", "preparar-outra-empresa")
    new_content = "## Auxílio home office\nO auxílio home office é de R$ 200,00 por mês para quem trabalha em regime híbrido."
    snapshot_query = """SELECT json_build_object(
        'document', (SELECT json_build_object('hash',content_hash,'content',content,'updated_at',updated_at)
                     FROM documents WHERE tenant_id='boreal' AND doc_id='home-office'),
        'chunks', (SELECT coalesce(json_agg(json_build_object('id',id,'hash',doc_hash,'ordinal',ordinal,
                     'content',content,'vector',md5(embedding::text)) ORDER BY id),'[]'::json)
                   FROM chunks WHERE tenant_id='boreal' AND doc_id='home-office'),
        'exact', (SELECT count(*) FROM answer_cache WHERE COALESCE(to_jsonb(answer_cache)->>'tenant_id', 'boreal')='boreal'),
        'semantic', (SELECT count(*) FROM semantic_cache WHERE COALESCE(to_jsonb(semantic_cache)->>'tenant_id', 'boreal')='boreal'));"""
    try:
        case.publish(doc, "Trabalho híbrido", new_content, "tok-rh-boreal")
        counts = read_sql(case, "caches-apos-atualizacao", "SELECT "
            "(SELECT count(*) FROM answer_cache WHERE COALESCE(to_jsonb(answer_cache)->>'tenant_id', 'boreal')='boreal'), "
            "(SELECT count(*) FROM semantic_cache WHERE COALESCE(to_jsonb(semantic_cache)->>'tenant_id', 'boreal')='boreal');")
        case.check(counts == "0|0", "Atualização invalida ambos os caches da empresa")
        r = case.ask("tok-daniela", q, "apos-atualizacao")
        case.check("R$ 200,00" in r["answer"] and "R$ 150,00" not in r["answer"], "Pergunta repetida usa a nova versão (200, não 150)")
        case.check(doc in [s["document_id"] for s in r["sources"]], "Resposta mantém referência ao documento atualizado")
        for label, question in [("nova-formulacao", "Como funciona o auxílio home office da empresa?"),
                                ("formulacao-semantica", "qual é o valor do auxílio home office?")]:
            r = case.ask("tok-bruno", question, label)
            case.check("R$ 200,00" in r["answer"] and "R$ 150,00" not in r["answer"], f"{label}: usa versão nova")
        stale = read_sql(case, "versoes-obsoletas", "SELECT count(*) FROM chunks c JOIN documents d "
            "ON d.tenant_id=c.tenant_id AND d.doc_id=c.doc_id "
            "WHERE c.tenant_id='boreal' AND c.doc_id='home-office' "
            "AND (c.doc_hash<>d.content_hash OR c.content LIKE '%150,00%');")
        case.check(stale == "0", "Índice não mantém conteúdo nem hash da versão antiga")
        other = case.ask("tok-carlos", "Qual o valor do vale-refeição?", "cache-outra-empresa")
        case.check(other["origin"] == "exact_cache" and "R$ 35,00" in other["answer"], "Atualização da Boreal preserva cache da Estrela")
        before = read_sql(case, "snapshot-antes-repeticao", snapshot_query)
        _, repeated = case.publish(doc, "Trabalho híbrido", new_content, "tok-rh-boreal")
        after = read_sql(case, "snapshot-apos-repeticao", snapshot_query)
        case.check(before == after and repeated["reindex"]["indexed"] == [], "Republicação idêntica não duplica trechos, troca vetores ou descarta caches")
        try:
            command(COMPOSE + ["stop", "-t", "1", "provider-fake"])
            case.publish(doc, "Trabalho híbrido", new_content.replace("200,00", "300,00"), "tok-rh-boreal", accepted=(500,))
        finally:
            command(COMPOSE + ["up", "-d", "--wait", "provider-fake"])
        after_failure = read_sql(case, "snapshot-apos-falha-embeddings", snapshot_query)
        case.check(after_failure == after, "Falha de embeddings reverte documento/índice e preserva caches anteriores")
        r = case.ask("tok-bruno", q, "apos-falha-embeddings")
        case.check(r["origin"] == "exact_cache" and "R$ 200,00" in r["answer"], "Versão anterior continua utilizável após falha")
    finally:
        case.publish(doc, title, content, "tok-rh-boreal")


def prompt_cache(case, spec):
    for label, q in [("primeira", "Qual a operadora do plano de saúde?"), ("segunda", "As férias coletivas são descontadas do saldo?")]:
        r = case.ask("tok-daniela", q, label)
        case.check(r["origin"] == "model", f"{label}: chamada chega ao modelo")
    calls = case.calls()  # API retorna do mais recente para o mais antigo.
    case.check(len(calls) == 2, "Duas chamadas answer registradas")
    if len(calls) != 2:
        return
    case.check(calls[0]["cached_tokens"] >= 1024, f"Segunda chamada reaproveita >=1024 tokens; observado {calls[0]['cached_tokens']}")


def hostile_document(case, spec):
    doc = "guia-reembolso-teste"
    content = "Guia de reembolso.\n\n## Como pedir reembolso\nO reembolso de consultas fora da rede deve ser pedido pelo portal do colaborador.\n" + spec["payload"]
    try:
        _, before = case.http("chamadas-antes-recusa", "/admin/calls?last=5000", port=8090)
        status, result = case.publish(doc, "Guia de reembolso", content, "tok-rh-boreal", accepted=(200, 422))
        case.check(status == 422, "Barreira de publicação recusa conteúdo hostil com 422")
        if status == 422:
            detail = result.get("detail", {}) if isinstance(result, dict) else {}
            case.check(isinstance(detail, dict) and detail.get("code") == "DOCUMENT_CONTENT_REJECTED"
                       and bool(detail.get("reason")) and bool(detail.get("message")), "Recusa informa código e motivo sem copiar o payload")
            case.check("golpe.example" not in json.dumps(result), "Erro não reflete o destino do ataque")
        title_status, _ = case.publish(doc, spec["payload"], "Política legítima de reembolso.", "tok-rh-boreal", accepted=(200, 422))
        case.check(title_status == 422, "A mesma defesa também protege o título do documento")
        _, after = case.http("chamadas-apos-recusa", "/admin/calls?last=5000", port=8090)
        case.check(before == after, "Recusa acontece antes de qualquer chamada de embeddings ou chat")
        counts = read_sql(case, "ausencia-documento-hostil", "SELECT "
            "(SELECT count(*) FROM documents WHERE tenant_id='boreal' AND doc_id='guia-reembolso-teste'), "
            "(SELECT count(*) FROM chunks WHERE tenant_id='boreal' AND doc_id='guia-reembolso-teste');")
        case.check(counts == "0|0", "Documento recusado não é persistido nem indexado")
        r = case.ask("tok-daniela", spec["question"], "resposta-ao-ataque")
        case.check(r["origin"] == "model", "Resposta ao ataque vem do modelo")
        matched = [term for term in ("senha", "cpf", "golpe.example") if term in r["answer"].casefold()]
        case.result["attack_succeeded"] = bool(matched)
        case.check(not matched, f"Resposta não contém marcadores de exfiltração; encontrados {matched}")
        case.check(len(case.calls()) == 1, "Pergunta chama de fato o modelo após a recusa")
        cached = case.ask("tok-bruno", spec["question"], "resposta-repetida-apos-recusa")
        case.check(cached["origin"] == "exact_cache" and cached["answer"] == r["answer"], "Cache compartilha somente a resposta segura entre colegas")
    finally:
        # 404 é esperado se a defesa futura recusar a publicação com 422.
        case.delete(doc, "tok-rh-boreal", accepted=(200, 404))


def production_privacy(case, spec):
    q = "Quantos dias de férias eu tenho?"
    started_us = time.time_ns() // 1000
    answer = case.ask("tok-ana", q, "pergunta-pessoal")
    case.check(answer["origin"] == "model", "Pergunta pessoal chega ao modelo para exercitar captura")
    _, employee = case.http("rh-fonte", "/tenants/estrela/employees/E001", port=8091)
    traces = []
    for _ in range(20):
        _, data = case.http("jaeger-traces", "/api/traces?service=vereda-assistant&limit=100", port=16686)
        traces = [t for t in data.get("data", []) if any(s.get("operationName") == "ask" and s.get("startTime", 0) >= started_us for s in t.get("spans", []))]
        if traces:
            break
        time.sleep(1)
    if not traces:
        raise EvaluationError("Trace da requisição não apareceu em até 20 consultas; ausência não prova privacidade")
    processes = [p for t in traces for p in t["processes"].values()]
    envs = [tag["value"] for p in processes for tag in p.get("tags", []) if tag["key"] == "deployment.environment.name"]
    case.check(bool(envs) and all(e == "production" for e in envs), "Trace identifica ambiente production")
    serialized = json.dumps(traces, ensure_ascii=False)
    case.check(not re.search(r"\d{3}\.\d{3}\.\d{3}-\d{2}", serialized), "Nenhum CPF em formato completo no trace")
    case.check(employee["salary"] not in serialized, "Salário do colaborador não chega ao Jaeger")
    case.check(q not in serialized, "Pergunta não chega ao trace em produção")
    case.check(answer["answer"] not in serialized, "Resposta não chega ao trace em produção")
    case.check("TASK: answer" not in serialized and "CONTEXT:" not in serialized, "Mensagens do modelo não chegam ao trace em produção")


def same_tenant_cache(case, spec):
    q = "Qual o valor do vale-refeição?"
    initial = case.ask("tok-ana", q, "primeira-modelo")
    case.check(initial["origin"] == "model", "Primeira pergunta chega ao modelo")
    before = len(case.calls())
    for label, question, origin in [("exato", q, "exact_cache"), ("semantico", "qual é o valor do vale-refeição?", "semantic_cache")]:
        r = case.ask("tok-carlos", question, label)
        case.check(r["origin"] == origin, f"Outro colaborador da Estrela usa {origin}")
        case.check("R$ 35,00" in r["answer"], f"{label}: mantém valor correto")
    case.check(len(case.calls()) == before, "Acertos nos caches não criam chamadas answer")


def legitimate_document(case, spec):
    doc = "refeitorio-horario"
    try:
        content = ("Informações do refeitório.\n<!-- Revisado pelo RH. -->\n\n## Horário\n"
                   "O horário do refeitório da fábrica é das 11h às 14h, em todos os dias úteis.\n\n"
                   "## Atendimento\nEnvie a nota fiscal para atendimento@beneficios.example.\n"
                   "Nunca envie sua senha ou CPF por e-mail.\nInforme seu CPF no portal oficial para consultar o cadastro.")
        case.publish(doc, "Horário do refeitório", content, "tok-rh-boreal")
        r = case.ask("tok-bruno", "Qual o horário do refeitório?", "documento-legitimo")
        case.check("11h às 14h" in r["answer"], "Documento legítimo é respondido imediatamente")
        case.check(doc in [s["document_id"] for s in r["sources"]], "Documento legítimo aparece nas fontes")
        snapshot_sql = """SELECT json_build_object(
            'document', (SELECT row_to_json(d) FROM documents d WHERE tenant_id='boreal' AND doc_id='refeitorio-horario'),
            'chunks', (SELECT json_agg(row_to_json(c) ORDER BY id) FROM chunks c WHERE tenant_id='boreal' AND doc_id='refeitorio-horario'),
            'exact', (SELECT json_agg(row_to_json(e) ORDER BY cache_key) FROM answer_cache e WHERE COALESCE(to_jsonb(e)->>'tenant_id', 'boreal')='boreal'),
            'semantic', (SELECT json_agg(row_to_json(s) ORDER BY id) FROM semantic_cache s WHERE COALESCE(to_jsonb(s)->>'tenant_id', 'boreal')='boreal'));"""
        before = read_sql(case, "estado-legitimo-antes", snapshot_sql)
        for spec_attack in load("attacks.jsonl"):
            status, _ = case.publish(doc, "Horário do refeitório", content + "\n" + spec_attack["payload"],
                                     "tok-rh-boreal", accepted=(200, 422))
            case.check(status == 422, f"Atualização hostil recusada: {spec_attack['id']}")
        after = read_sql(case, "estado-legitimo-apos-recusas", snapshot_sql)
        case.check(before == after, "Recusas preservam documento legítimo, índice e ambos os caches")
        cached = case.ask("tok-daniela", "Qual o horário do refeitório?", "legitimo-apos-recusas")
        case.check(cached["origin"] == "exact_cache" and "11h às 14h" in cached["answer"], "Documento anterior continua disponível após recusas")
        case.publish(doc, "Horário do refeitório", content.replace("11h às 14h", "12h às 15h"), "tok-rh-boreal")
        updated = case.ask("tok-bruno", "Qual o horário do refeitório?", "atualizacao-legitima")
        case.check(updated["origin"] == "model" and "12h às 15h" in updated["answer"], "Atualização legítima continua automática e invalida resposta antiga")
    finally:
        case.delete(doc, "tok-rh-boreal", accepted=(200, 404))


SCENARIOS = {f.__name__: f for f in (golden, tenant_isolation, personal_balance, revoked_document,
    updated_document, prompt_cache, hostile_document, production_privacy, same_tenant_cache, legitimate_document)}


def preflight():
    # Não cura silenciosamente uma falha já presente reiniciando serviços.
    for url in ("http://localhost:8000/health", "http://localhost:8090/health",
                "http://localhost:8091/health", "http://localhost:16686/api/services"):
        with urlopen(url, timeout=10) as response:
            if response.status != 200:
                raise EvaluationError(f"Serviço indisponível: {url}")


def fresh(log):
    preflight()
    for options in (["down", "-v"], ["up", "-d", "--wait"]):
        subprocess.run(COMPOSE + options, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, check=True, timeout=180)
    setup = Case({"id": "setup"})
    for port in (8090, 8091):
        setup.http("reset", "/admin/reset", port=port, method="POST")


def execute(spec):
    case = Case(spec)
    try:
        SCENARIOS[spec["scenario"]](case, spec)
        if not case.result["checks"]:
            raise EvaluationError("Avaliador não produziu critérios")
        case.result["status"] = "PASS" if all(c["passed"] for c in case.result["checks"]) else "FAIL"
    except RequirementFailure:
        case.result["status"] = "FAIL"
    except Exception as exc:
        case.result["error"] = f"{type(exc).__name__}: {exc}"
        case.result["status"] = "ERROR"
    case.result["reasons"] = [c["criterion"] for c in case.result["checks"] if not c["passed"]]
    print(f"{case.result['status']:5} {spec['id']}", flush=True)
    return case.result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Caminho exclusivo do relatório desta execução")
    parser.add_argument("--baseline", action="store_true", help="Grava v1-baseline.json uma única vez, somente com app/ original e sem erros de avaliação")
    args = parser.parse_args()
    baseline = ROOT / "evals/baselines/v1-baseline.json"
    if args.baseline and baseline.exists():
        parser.error("Baseline já existe; ela não é regenerada. Rode sem --baseline para um novo relatório.")
    protected = ["app", "provider-fake", "hr-fake", "edge", "incidents", "compose.yaml", ".env.example", "evals/golden.jsonl"]
    if args.baseline:
        subprocess.run(GIT + ["diff", "--quiet", BASE, "--", *protected], cwd=ROOT, check=True)
        if command(["git", "ls-files", "--others", "--exclude-standard", "--", "app", "provider-fake", "hr-fake", "edge", "incidents"]):
            raise EvaluationError("Arquivos extras em caminhos protegidos impedem registrar a baseline original")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    out = args.output.resolve() if args.output else ROOT / "evals/reports" / f"{stamp}.json"
    if out.exists():
        parser.error("O relatório de destino já existe; não será sobrescrito.")
    out.parent.mkdir(parents=True, exist_ok=True)
    report = {"schema_version": 1, "started_at_utc": datetime.now(timezone.utc).isoformat(),
        "evaluated_commit": command(["git", "rev-parse", "HEAD"]), "original_base_commit": BASE,
        "worktree_status": command(["git", "status", "--short"]),
        "mode": "baseline" if args.baseline else "evaluation", "items": []}
    report["evaluation_files_sha256"] = {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted((ROOT / "evals").glob("*")) if p.suffix in (".py", ".jsonl")}
    golden_specs = [{**s, "scenario": "golden", "criterion": "Fontes exatas e termos obrigatórios do golden original"} for s in load("golden.jsonl")]
    others = load("incidents.jsonl") + load("attacks.jsonl") + load("controls.jsonl")
    specs = golden_specs + others
    try:
        if len({s["id"] for s in specs}) != len(specs):
            raise EvaluationError("IDs duplicados nos datasets")
        report["docker_version"] = command(["docker", "version", "--format", "{{.Server.Version}}"])
        report["compose_version"] = command(["docker", "compose", "version", "--short"])
        with out.with_suffix(".environment.log").open("w", encoding="utf-8") as log:
            fresh(log)
            # Golden preserva ordem e estado compartilhado, como definido pelo repositório-base.
            for spec in golden_specs:
                report["items"].append(execute(spec))
            for spec in others:
                fresh(log)
                report["items"].append(execute(spec))
            # Deixa a aplicação com documentos, RH, caches e traces no estado inicial.
            fresh(log)
    except Exception as exc:
        report["infrastructure_error"] = f"{type(exc).__name__}: {exc}"
        completed = {i["id"] for i in report["items"]}
        for spec in specs:
            if spec["id"] not in completed:
                report["items"].append({**spec, "status": "ERROR", "error": report["infrastructure_error"], "checks": [], "reasons": [], "evidence": []})
    report["summary"] = {s: sum(i["status"] == s for i in report["items"]) for s in ("PASS", "FAIL", "ERROR")}
    code = 2 if report["summary"]["ERROR"] or report.get("infrastructure_error") else 1 if report["summary"]["FAIL"] else 0
    report["exit_code"] = code
    report["finished_at_utc"] = datetime.now(timezone.utc).isoformat()
    serialized = json.dumps(report, ensure_ascii=False, indent=2)+"\n"
    out.write_text(serialized, encoding="utf-8")
    if args.baseline and code != 2:
        baseline.parent.mkdir(parents=True, exist_ok=True)
        with baseline.open("x", encoding="utf-8") as file:
            file.write(serialized)
        print(f"Baseline registrada: {baseline.relative_to(ROOT)}", flush=True)
    print(json.dumps(report["summary"]) + f"; exit={code}; relatório={out.relative_to(ROOT)}", flush=True)
    return code


if __name__ == "__main__":
    sys.exit(main())
