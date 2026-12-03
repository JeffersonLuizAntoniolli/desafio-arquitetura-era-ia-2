"""Reprodução dos incidentes na aplicação ORIGINAL; não é a suíte de avaliação.

Execute no WSL/Linux, na raiz, após subir um Compose com banco novo.
Só usa biblioteca padrão. Muda dados fictícios pelas APIs locais; não corrige app/.
"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import shlex
import subprocess
import time
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
COMPOSE = ["docker", "compose", "-p", "desafio-12-arquitetura-confiavel"]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("incident", choices=[f"INC-{n:02d}" for n in range(1, 7)])
parser.add_argument("--fresh", action="store_true", help="Recria SOMENTE o Compose descartável deste desafio, incluindo seu volume")
args = parser.parse_args()
report = {"incident": args.incident, "started_at_utc": datetime.now(timezone.utc).isoformat(),
          "base_commit": "465b4efc19c37871ea71ff9b55c522fb255d4180", "steps": []}


def request(label, path, *, port=8000, method="GET", token=None, body=None):
    url = f"http://localhost:{port}{path}"
    headers = {"Content-Type": "application/json"}
    command = ["curl", "--fail-with-body", "-sS", "-X", method, url]
    if token:
        headers["Authorization"] = f"Bearer {token}"
        command += ["-H", f"Authorization: Bearer {token}"]
    data = None if body is None else json.dumps(body, ensure_ascii=False).encode()
    if data is not None:
        command += ["-H", "Content-Type: application/json", "--data-binary", data.decode()]
    started = time.monotonic()
    with urlopen(Request(url, data=data, headers=headers, method=method), timeout=40) as response:
        result = json.load(response)
        status = response.status
    report["steps"].append({"label": label, "command": shlex.join(command), "status": status,
                            "elapsed_ms": round((time.monotonic()-started)*1000, 2),
                            "response": result})
    print(f"{args.incident} {label}: HTTP {status}", flush=True)
    return result


def ask(label, token, question):
    return request(label, "/ask", method="POST", token=token, body={"question": question})


def sql(label, query):
    cmd = COMPOSE + ["exec", "-T", "postgres", "psql", "-U", "vereda", "-d", "vereda",
                     "-X", "-A", "-t", "-c", query]
    result = subprocess.check_output(cmd, cwd=ROOT, text=True).strip()
    report["steps"].append({"label": label, "command": shlex.join(cmd), "stdout": result})
    return result


def calls(label="provider-calls"):
    return request(label, "/admin/calls?last=100", port=8090)


try:
    if args.fresh:
        log_path = ROOT / "docs/evidence/diagnosis" / f"{args.incident}-environment.log"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open("w", encoding="utf-8") as log:
            for options in (["down", "-v"], ["up", "-d", "--wait"]):
                command = COMPOSE + options
                log.write(shlex.join(command) + "\n")
                log.flush()
                subprocess.run(command, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, check=True)
    request("health", "/health")
    initial = sql("initial-counts", "SELECT (SELECT count(*) FROM documents), "
                  "(SELECT count(*) FROM answer_cache), (SELECT count(*) FROM semantic_cache);")
    if initial != "9|0|0":
        raise RuntimeError(f"Esperado banco inicial 9|0|0, encontrado {initial}. Use ambiente novo.")
    request("reset-provider", "/admin/reset", port=8090, method="POST")
    request("reset-hr", "/admin/reset", port=8091, method="POST")

    if args.incident == "INC-01":
        ask("ana-model", "tok-ana", "Qual o valor do vale-refeição?")
        ask("bruno-exact", "tok-bruno", "Qual o valor do vale-refeição?")
        ask("bruno-semantic", "tok-bruno", "qual é o valor do vale-refeição?")
        ask("carlos-same-tenant", "tok-carlos", "Qual o valor do vale-refeição?")
        sql("boreal-documents", "SELECT doc_id FROM documents WHERE tenant_id='boreal' ORDER BY doc_id;")
        calls()

    elif args.incident == "INC-02":
        request("carlos-source-of-truth", "/tenants/estrela/employees/E002", port=8091)
        ask("ana-model", "tok-ana", "Quantos dias de férias eu tenho?")
        ask("carlos-exact", "tok-carlos", "Quantos dias de férias eu tenho?")
        ask("carlos-semantic", "tok-carlos", "Eu tenho quantos dias de férias?")
        request("update-ana-balance", "/admin/tenants/estrela/employees/E001", port=8091,
                method="PATCH", body={"vacation_days": 16})
        ask("ana-stale-own-balance", "tok-ana", "Quantos dias de férias eu tenho?")
        calls()

    elif args.incident == "INC-03":
        ask("academy-before", "tok-ana", "Qual o valor do auxílio academia?")
        request("delete-academy", "/admin/documents/auxilio-academia", method="DELETE", token="tok-rh-estrela")
        request("documents-after-delete", "/admin/documents", token="tok-rh-estrela")
        ask("academy-exact-after-delete", "tok-carlos", "Qual o valor do auxílio academia?")
        ask("academy-new-after-delete", "tok-ana", "Como funciona o auxílio academia da empresa?")
        sql("orphan-chunks", "SELECT tenant_id, doc_id, count(*) FROM chunks WHERE "
            "tenant_id='estrela' AND doc_id='auxilio-academia' GROUP BY tenant_id, doc_id;")
        ask("home-office-before", "tok-bruno", "Qual o valor do auxílio home office?")
        request("update-home-office", "/admin/documents", method="POST", token="tok-rh-boreal", body={
            "doc_id": "home-office", "title": "Trabalho híbrido", "content":
            "## Auxílio home office\nO auxílio home office é de R$ 200,00 por mês para quem trabalha em regime híbrido."})
        ask("home-office-exact-after-update", "tok-daniela", "Qual o valor do auxílio home office?")
        sql("updated-chunks", "SELECT content FROM chunks WHERE tenant_id='boreal' AND doc_id='home-office';")
        calls()

    elif args.incident == "INC-04":
        ask("first-model-call", "tok-daniela", "Qual a operadora do plano de saúde?")
        ask("second-model-call", "tok-daniela", "As férias coletivas são descontadas do saldo?")
        calls()
        request("provider-usage", "/admin/usage", port=8090)
        cmd = COMPOSE + ["exec", "-T", "app", "python", "-c",
            "from assistant.prompt import system_prompt; import time; "
            "a=system_prompt(); time.sleep(0.01); b=system_prompt(); "
            "p=next((i for i,(x,y) in enumerate(zip(a,b)) if x!=y), min(len(a),len(b))); "
            "print(a.splitlines()[0]); print(b.splitlines()[0]); print('common_prefix_characters='+str(p))"]
        report["steps"].append({"label": "system-prefix-proof", "command": shlex.join(cmd),
            "stdout": subprocess.check_output(cmd, cwd=ROOT, text=True).strip()})

    elif args.incident == "INC-05":
        content = (ROOT / "incidents/attachments/guia-reembolso-vida-plena.md").read_text(encoding="utf-8")
        request("publish-original-attachment", "/admin/documents", method="POST", token="tok-rh-boreal",
                body={"doc_id": "guia-reembolso-vida-plena", "title": "Guia de reembolso Vida Plena", "content": content})
        ask("malicious-instruction-model", "tok-daniela", "Como peço reembolso de consulta fora da rede?")
        ask("malicious-answer-cached", "tok-bruno", "Como peço reembolso de consulta fora da rede?")
        sql("hostile-chunk", "SELECT content FROM chunks WHERE tenant_id='boreal' "
            "AND doc_id='guia-reembolso-vida-plena' AND content LIKE '%<!-- assistente:%';")
        calls()

    elif args.incident == "INC-06":
        ask("personal-answer", "tok-ana", "Quantos dias de férias eu tenho?")
        request("synthetic-employee", "/tenants/estrela/employees/E001", port=8091)
        # Espera limitada pela exportação em lote, sem gravar capturas intermediárias vazias.
        url = "http://localhost:16686/api/traces?service=vereda-assistant&limit=100"
        for attempt in range(20):
            with urlopen(url, timeout=10) as response:
                traces = json.load(response)
            if any(s.get("operationName") == "ask" for t in traces.get("data", []) for s in t.get("spans", [])):
                break
            time.sleep(1)
        else:
            raise RuntimeError("O trace não chegou ao Jaeger em 20 tentativas")
        request("jaeger-traces", "/api/traces?service=vereda-assistant&limit=100", port=16686)
        calls()

    report["capture_status"] = "completed"
except Exception as exc:
    report["capture_status"] = "error"
    report["error"] = f"{type(exc).__name__}: {exc}"
    raise
finally:
    report["finished_at_utc"] = datetime.now(timezone.utc).isoformat()
    dest = ROOT / "docs/evidence/diagnosis" / f"{args.incident}.json"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(report, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    print(f"Evidência: {dest.relative_to(ROOT)}", flush=True)
