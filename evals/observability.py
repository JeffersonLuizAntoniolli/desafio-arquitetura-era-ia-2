"""Testa traces reais em production/development e a barreira do Collector.

Usa o Compose descartável do desafio. Retorna a production ao terminar.
Não altera baseline, provider, RH, borda ou código de regras de negócio.
"""
from datetime import datetime, timezone
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import time

from run import ROOT, COMPOSE, Case, EvaluationError, RequirementFailure, command, preflight


def tags(span):
    return {t["key"]: t["value"] for t in span.get("tags", [])}


def wait_trace(case, predicate, service="vereda-assistant"):
    for _ in range(30):
        _, data = case.http("jaeger", f"/api/traces?service={service}&limit=500", port=16686)
        found = [t for t in data.get("data", []) if predicate(t)]
        if found:
            return found[0]
        time.sleep(1)
    raise EvaluationError("Trace esperado não apareceu em 30 consultas; não é aprovação")


def ask_trace(case, token, question, expected_names):
    start_us = time.time_ns() // 1000
    response = case.ask(token, question, "ask")
    # Primeiro prova que a requisição foi exportada. A v1 tem raiz, mas não etapas.
    trace = wait_trace(case, lambda t: any(s["operationName"] == "ask" and s["startTime"] >= start_us
                                         for s in t["spans"]))
    missing = expected_names - {s["operationName"] for s in trace["spans"]}
    case.result["evidence"].append({"trace_id": trace["traceID"], "missing_spans": sorted(missing)})
    case.require(not missing, f"Spans obrigatórios presentes; ausentes: {sorted(missing)}")
    root = next(s for s in trace["spans"] if s["operationName"] == "ask")
    case.check(tags(root).get("app.tenant_id") == "estrela", "Span raiz identifica empresa Estrela")
    case.check(tags(root).get("app.origin") == response["origin"], "Origem do trace coincide com a resposta")
    case.check(all(any(ref.get("spanID") == root["spanID"] for ref in s.get("references", []))
                   for s in trace["spans"] if s is not root), "Spans de etapa são filhos da requisição")
    return response, trace, root, start_us


def privacy(case, trace, env, question, answer):
    serialized = json.dumps(trace, ensure_ascii=False)
    case.check(not re.search(r"\d{3}\.\d{3}\.\d{3}-\d{2}", serialized), "Trace não contém CPF completo")
    for salary in ("4.850,00", "3.200,00", "7.400,00", "5.950,00"):
        case.check(salary not in serialized, f"Trace não contém salário fictício {salary}")
    environments = [tag["value"] for p in trace["processes"].values() for tag in p["tags"]
                    if tag["key"] == "deployment.environment.name"]
    case.check(bool(environments) and all(v == env for v in environments), f"Ambiente atribuído: {env}")
    if env == "production":
        keys = [tag["key"] for s in trace["spans"] for tag in s["tags"]]
        case.check(not any(k.startswith("app.prompt") or k in ("app.question", "app.answer") for k in keys),
                   "Produção não captura atributos de conteúdo")
        case.check(question not in serialized and answer not in serialized, "Produção não captura pergunta nem resposta em outro campo")


def topology(case, env):
    actual = command(COMPOSE + ["exec", "-T", "app", "python", "-c",
        "import json, urllib.request; from assistant import config; "
        "print(json.dumps({'environment':config.APP_ENV,'endpoint':config.OTEL_EXPORTER_OTLP_ENDPOINT,"
        "'collector_health':urllib.request.urlopen('http://otel-collector:13133').status}))"])
    result = json.loads(actual)
    case.result["evidence"].append({"configuration": result})
    case.check(result["environment"] == env, "APP_ENV chega corretamente à aplicação")
    case.check(result["endpoint"] == "http://otel-collector:4318", "Aplicação exporta somente para Collector")
    case.check(result["collector_health"] == 200, "Collector está saudável")


def model_trace(case, env):
    q = "Quantos dias de férias eu tenho?"
    names = {"ask", "cache.policy", "llm.embed", "hr.lookup", "retrieval.search", "llm.chat"}
    response, trace, root, start_us = ask_trace(case, "tok-ana", q, names)
    case.check(response["origin"] == "model" and "18 dias" in response["answer"], "Resposta original preservada no caminho do modelo")
    case.check({s["operationName"] for s in trace["spans"]} == names, "Pergunta pessoal não consulta nem grava caches de resposta")
    chat = next(s for s in trace["spans"] if s["operationName"] == "llm.chat")
    attrs = tags(chat)
    calls = case.calls()
    if len(calls) != 1:
        raise EvaluationError(f"Esperada uma chamada answer; observadas {len(calls)}")
    expected = {"gen_ai.request.model": calls[0]["model"], "gen_ai.usage.input_tokens": calls[0]["input_tokens"],
                "gen_ai.usage.output_tokens": calls[0]["output_tokens"], "gen_ai.usage.cache_read.input_tokens": calls[0]["cached_tokens"]}
    for key, value in expected.items():
        case.check(key in attrs and attrs[key] == value, f"{key} coincide com registro real do provider ({value})")
    privacy(case, trace, env, q, response["answer"])
    if env == "development":
        system, user = attrs.get("app.prompt.system", ""), attrs.get("app.prompt.user", "")
        case.check("Você é o assistente de RH" in system and q in user, "Desenvolvimento mostra mensagens system e user completas")
        case.check("Saldo de férias disponível: 18 dias." in user, "Contexto útil ao suporte permanece legível")
        case.check("CPF: [CPF REDIGIDO]" in user and "Salário: [VALOR REDIGIDO]" in user, "Collector redige dados dentro da mensagem de usuário")
        case.check(tags(root).get("app.question") == q and tags(root).get("app.answer") == response["answer"], "Pergunta e resposta disponíveis em desenvolvimento")
        try:
            line = next(line for line in system.splitlines() if line.startswith("Data e hora atual: "))
            dt = datetime.fromisoformat(line.removeprefix("Data e hora atual: "))
            case.check(start_us / 1e6 - 1 <= dt.timestamp() <= time.time() + 1, "System contém data/hora atual da chamada")
        except (ValueError, IndexError, StopIteration):
            case.check(False, "Data/hora atual legível no system prompt")


def cached_trace(case, env, semantic):
    q = "qual é o valor do vale-refeição?" if semantic else "Qual o valor do vale-refeição?"
    expected = "semantic_cache" if semantic else "exact_cache"
    names = {"ask", "cache.policy", "cache.exact", "llm.embed", "cache.semantic"} if semantic else {"ask", "cache.policy", "cache.exact"}
    if not semantic:
        initial = case.ask("tok-ana", q, "preparar-cache-publico")
        case.check(initial["origin"] == "model", "Política pública preparada pelo modelo antes de testar cache")
    before = len(case.calls())
    response, trace, root, _ = ask_trace(case, "tok-carlos", q, names)
    case.check(response["origin"] == expected, f"Instrumentação preserva caminho {expected}")
    case.check({s["operationName"] for s in trace["spans"]} == names, "Cache hit não inventa spans de busca ou chat não executados")
    case.check(len(case.calls()) == before, "Nenhuma chamada answer adicional em cache hit")
    privacy(case, trace, env, q, response["answer"])


def collector_boundary(case, env):
    employees = []
    for tenant, employee in (("estrela", "E001"), ("estrela", "E002"), ("boreal", "B001"), ("boreal", "B002")):
        _, data = case.http("synthetic-employee", f"/tenants/{tenant}/employees/{employee}", port=8091)
        employees.append(data)
    raw = " | ".join(f"CPF: {e['cpf']} Salário: {e['salary']}" for e in employees)
    trace_id, span_id = secrets.token_hex(16), secrets.token_hex(8)
    start = time.time_ns()
    attribute = lambda key, value: {"key": key, "value": {"stringValue": value}}
    payload = {"resourceSpans": [{"resource": {"attributes": [attribute("service.name", "vereda-collector-probe"),
        attribute("deployment.environment.name", env), attribute("fixture", raw)]}, "scopeSpans": [{
        "scope": {"name": "collector-boundary-test"}, "spans": [{"traceId": trace_id, "spanId": span_id,
        "name": raw, "kind": 1, "startTimeUnixNano": str(start), "endTimeUnixNano": str(start + 1000000),
        "attributes": [attribute("fixture", raw), attribute("app.probe", "collector-boundary"),
                       {"key": "employee.salary", "value": {"doubleValue": 4850.0}}],
        "events": [{"timeUnixNano": str(start), "name": raw, "attributes": [attribute("fixture", raw)]}],
        "status": {"code": 2, "message": raw}}]}]}]}
    # Envia OTLP bruto, sem importar telemetry.py: prova a redação no Collector.
    result = subprocess.run(COMPOSE + ["exec", "-T", "app", "python", "-c",
        "import sys,urllib.request; data=sys.stdin.buffer.read(); "
        "r=urllib.request.urlopen(urllib.request.Request('http://otel-collector:4318/v1/traces',data=data,headers={'Content-Type':'application/json'})); "
        "print(r.status); print(r.read().decode())"], cwd=ROOT, input=json.dumps(payload), text=True,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True, timeout=30)
    case.result["evidence"].append({"submitted_otlp": payload, "collector_response": result.stdout})
    trace = wait_trace(case, lambda t: t["traceID"] == trace_id, "vereda-collector-probe")
    serialized = json.dumps(trace, ensure_ascii=False)
    case.check("collector-boundary" in serialized, "Probe chegou ao Jaeger: ausência de vazamento não é ausência de trace")
    for e in employees:
        case.check(e["cpf"] not in serialized and e["salary"].removeprefix("R$ ") not in serialized,
                   f"Collector remove dados fictícios de {e['employee_id']} em resource, span, evento e status")
    case.check("employee.salary" not in serialized, "Campo salarial numérico também é removido pelo nome")
    case.check("[CPF REDIGIDO]" in serialized and "[VALOR REDIGIDO]" in serialized, "Marcadores de redação presentes no trace recebido")


def run_case(items, env, name, fn):
    case = Case({"id": f"obs-{env}-{name}", "incident": "INC-06"})
    try:
        fn(case, env)
        case.result["status"] = "PASS" if case.result["checks"] and all(c["passed"] for c in case.result["checks"]) else "FAIL"
    except RequirementFailure:
        case.result["status"] = "FAIL"
    except Exception as exc:
        case.result["status"] = "ERROR"
        case.result["error"] = f"{type(exc).__name__}: {exc}"
    case.result["reasons"] = [c["criterion"] for c in case.result["checks"] if not c["passed"]]
    items.append(case.result)
    print(f"{case.result['status']} {case.result['id']}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Caminho exclusivo do relatório desta execução")
    args = parser.parse_args()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    path = args.output.resolve() if args.output else ROOT / "evals/reports" / f"observability-{stamp}.json"
    if path.exists():
        parser.error("O relatório de destino já existe; não será sobrescrito.")
    path.parent.mkdir(parents=True, exist_ok=True)
    files = [ROOT / p for p in ("compose.yaml", "otel/collector.yaml", "evals/observability.py", "app/assistant/main.py",
             "app/assistant/llm.py", "app/assistant/telemetry.py", "app/assistant/config.py")]
    report = {"schema_version": 1, "started_at_utc": datetime.now(timezone.utc).isoformat(),
              "evaluated_commit": command(["git", "rev-parse", "HEAD"]),
              "worktree_status": command(["git", "status", "--short"]),
              "files_sha256": {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in files}, "items": []}
    prod_env = {**os.environ, "APP_ENV": "production"}
    with path.with_suffix(".environment.log").open("w", encoding="utf-8") as log:
        try:
            preflight()
            for env in ("production", "development"):
                process_env = {**os.environ, "APP_ENV": env}
                for options in (["down", "-v"], ["up", "-d", "--wait"]):
                    subprocess.run(COMPOSE + options, cwd=ROOT, env=process_env, stdout=log, stderr=subprocess.STDOUT, check=True, timeout=180)
                setup = Case({"id": "setup"})
                setup.http("reset-provider", "/admin/reset", port=8090, method="POST")
                run_case(report["items"], env, "routing", topology)
                run_case(report["items"], env, "model-trace", model_trace)
                run_case(report["items"], env, "exact-cache", lambda c, e: cached_trace(c, e, False))
                run_case(report["items"], env, "semantic-cache", lambda c, e: cached_trace(c, e, True))
                run_case(report["items"], env, "collector-boundary", collector_boundary)
        except Exception as exc:
            report["infrastructure_error"] = f"{type(exc).__name__}: {exc}"
        finally:
            try:
                # Volta ao padrão de captura sem conteúdo, mantendo evidências nos arquivos.
                subprocess.run(COMPOSE + ["up", "-d", "--force-recreate", "--wait", "app"], cwd=ROOT,
                    env=prod_env, stdout=log, stderr=subprocess.STDOUT, check=True, timeout=180)
            except Exception as exc:
                report["restore_error"] = str(exc)
    report["summary"] = {s: sum(i["status"] == s for i in report["items"]) for s in ("PASS", "FAIL", "ERROR")}
    code = 2 if report["summary"]["ERROR"] or report.get("infrastructure_error") or report.get("restore_error") else 1 if report["summary"]["FAIL"] else 0
    report["exit_code"] = code
    report["finished_at_utc"] = datetime.now(timezone.utc).isoformat()
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    print(f"{report['summary']}; exit={code}; {path.relative_to(ROOT)}", flush=True)
    return code


if __name__ == "__main__":
    sys.exit(main())
