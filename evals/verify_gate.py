"""Prova local do gate: mutação temporária, provider indisponível e aprovação final.

Requer o Compose deste desafio já ativo. Restaura cache.py e os serviços em finally.
Não executar em paralelo com outra suíte ou edição da aplicação.
"""

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import sys

from run import ROOT, COMPOSE


def main():
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    folder = ROOT / "evals/reports" / f"gate-proof-{stamp}"
    folder.mkdir(parents=True, exist_ok=False)
    source = ROOT / "app/assistant/cache.py"
    original = source.read_bytes()
    replacements = [
        (b'SELECT response FROM answer_cache WHERE tenant_id = %s AND cache_key = %s',
         b'SELECT response FROM answer_cache WHERE cache_key = %s'),
        (b'(tenant_id, exact_key(question))).fetchone()', b'(exact_key(question),)).fetchone()'),
    ]
    mutated = original
    for old, new in replacements:
        if mutated.count(old) != 1:
            raise RuntimeError("Ponto de mutação não é único; nenhum arquivo foi alterado")
        mutated = mutated.replace(old, new)
    proof = {"schema_version": 1, "original_cache_sha256": hashlib.sha256(original).hexdigest(),
             "mutated_cache_sha256": hashlib.sha256(mutated).hexdigest(), "stages": []}
    (folder / "cache.py.before.txt").write_bytes(original)

    def compose(options, label):
        with (folder / f"{label}.log").open("w", encoding="utf-8") as log:
            subprocess.run(COMPOSE + options, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, check=True, timeout=300)

    def gate(label, expected):
        print(f"Prova {label}: executando gate; saída esperada={expected}", flush=True)
        completed = subprocess.run([sys.executable, "evals/gate.py"], cwd=ROOT, text=True,
                                   stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=1500)
        (folder / f"{label}.log").write_text(completed.stdout, encoding="utf-8")
        lines = [line for line in completed.stdout.splitlines() if line.startswith("Gate:") and "; relatório=" in line]
        if len(lines) != 1:
            raise RuntimeError(f"{label}: gate não produziu resultado identificável")
        path = ROOT / lines[0].split("; relatório=", 1)[1]
        result = json.loads(path.read_text(encoding="utf-8"))
        proof["stages"].append({"name": label, "expected_exit": expected, "actual_exit": completed.returncode,
                                "report": str(path.relative_to(ROOT)), "summary": result["summary"]})
        if completed.returncode != expected or result["exit_code"] != expected:
            raise RuntimeError(f"{label}: esperado {expected}; recebido {completed.returncode}")
        print(f"Prova {label}: saída {completed.returncode} confirmada", flush=True)
        return result

    code = 0
    try:
        try:
            source.write_bytes(mutated)
            compose(["up", "-d", "--build", "--wait", "app"], "build-regression")
            result = gate("regression", 1)
            if not any(r["id"] == "inc01-isolamento-empresas" and r["verdict"] == "FAIL" for r in result["rows"]):
                raise RuntimeError("Mutação não foi detectada pelo item do INC-01")
        finally:
            source.write_bytes(original)
            compose(["up", "-d", "--build", "--wait", "app"], "restore-application")
        try:
            compose(["stop", "-t", "1", "provider-fake"], "stop-provider")
            result = gate("evaluator-unavailable", 2)
            if not any(r["id"] == "infrastructure_error" for r in result["rows"]):
                raise RuntimeError("Falha do provider não foi identificada como erro de infraestrutura")
        finally:
            compose(["up", "-d", "--wait", "provider-fake"], "restore-provider")
        gate("approval", 0)
    except Exception as exc:
        proof["error"] = f"{type(exc).__name__}: {exc}"
        code = 1
    finally:
        proof["restored_cache_sha256"] = hashlib.sha256(source.read_bytes()).hexdigest()
        proof["source_restored"] = source.read_bytes() == original
        if not proof["source_restored"]:
            code = 1
        proof["exit_code"] = code
        proof["finished_at_utc"] = datetime.now(timezone.utc).isoformat()
        output = folder / "proof.json"
        output.write_text(json.dumps(proof, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"Prova do gate: exit={code}; {output.relative_to(ROOT)}", flush=True)
    return code


if __name__ == "__main__":
    sys.exit(main())
