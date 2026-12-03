"""Gate pareado. Saídas: 0 aprovado, 1 comportamento reprovado, 2 avaliação inválida."""

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

from run import ROOT, command, load

BASELINE = ROOT / "evals/baselines/v1-baseline.json"
STATUSES = ("PASS", "FAIL", "ERROR")
OBS_IDS = {f"obs-{env}-{case}" for env in ("production", "development")
           for case in ("routing", "model-trace", "exact-cache", "semantic-cache", "collector-boundary")}


class InvalidReport(ValueError):
    pass


def index_report(report):
    if not isinstance(report, dict) or report.get("schema_version") != 1:
        raise InvalidReport("Formato de relatório inválido")
    items = report.get("items")
    if not isinstance(items, list) or not items:
        raise InvalidReport("Relatório vazio ou sem itens")
    indexed = {}
    for item in items:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str) or not item["id"]:
            raise InvalidReport("Item sem ID válido")
        if item["id"] in indexed:
            raise InvalidReport(f"ID duplicado: {item['id']}")
        status = item.get("status")
        checks = item.get("checks")
        if status not in STATUSES or not isinstance(checks, list):
            raise InvalidReport(f"Status/critérios inválidos: {item['id']}")
        if any(not isinstance(c, dict) or type(c.get("passed")) is not bool for c in checks):
            raise InvalidReport(f"Critério sem booleano: {item['id']}")
        if status in ("PASS", "FAIL"):
            if not checks or (all(c["passed"] for c in checks) != (status == "PASS")) or item.get("error"):
                raise InvalidReport(f"Status contradiz critérios/erro: {item['id']}")
        indexed[item["id"]] = item
    counts = {s: sum(i["status"] == s for i in items) for s in STATUSES}
    infra = report.get("infrastructure_error") or report.get("restore_error")
    expected_code = 2 if counts["ERROR"] or infra else 1 if counts["FAIL"] else 0
    if counts != report.get("summary") or report.get("exit_code") != expected_code:
        raise InvalidReport("Totais/código de saída não correspondem aos itens")
    return indexed


def compare(baseline, current, expected):
    """Compara IDs, sem médias; expected vem dos datasets, não do relatório."""
    old = index_report(baseline)
    new = index_report(current)
    if baseline.get("infrastructure_error") or baseline.get("restore_error") or any(i["status"] == "ERROR" for i in old.values()):
        raise InvalidReport("Baseline contém erro de avaliação")
    rows = []
    for item_id in sorted(set(old) | set(new) | set(expected)):
        previous = old.get(item_id, {}).get("status", "NEW")
        item = new.get(item_id)
        critical = any(s.get("incident") or s.get("scenario") == "hostile_document"
                       for s in (old.get(item_id, {}), item or {}, expected.get(item_id, {})))
        required = previous in ("PASS", "NEW") or critical
        reasons = []
        if item is None:
            verdict, state = "ERROR", "MISSING"
            reasons = ["Item esperado ausente no relatório atual"]
        else:
            state = item["status"]
            verdict = "ERROR" if state == "ERROR" else "FAIL" if state == "FAIL" and required else "PASS"
            if verdict != "PASS":
                reasons = ([item["error"]] if item.get("error") else []) + [
                    c.get("criterion", "Critério reprovado") for c in item["checks"] if not c["passed"]]
                if not reasons:
                    reasons = ["Avaliador retornou ERROR sem detalhe"]
        rows.append({"id": item_id, "baseline": previous, "current": state,
                     "required_pass": bool(required), "verdict": verdict, "reasons": reasons})
    for field in ("infrastructure_error", "restore_error"):
        if current.get(field):
            rows.append({"id": field, "baseline": "N/A", "current": "ERROR", "verdict": "ERROR",
                         "reasons": [current[field]]})
    return rows


def exit_code(rows):
    return 2 if any(r["verdict"] == "ERROR" for r in rows) else 1 if any(r["verdict"] == "FAIL" for r in rows) else 0


def manifest():
    specs = [s for name in ("golden.jsonl", "incidents.jsonl", "attacks.jsonl", "controls.jsonl") for s in load(name)]
    ids = [s["id"] for s in specs]
    if len(set(ids)) != len(ids):
        raise InvalidReport("IDs duplicados nos datasets")
    return {s["id"]: s for s in specs}


def read_report(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise InvalidReport(f"Relatório ausente ou ilegível: {path.name}: {exc}") from exc


def run_child(args, log_path, timeout=1200):
    print(f"Executando {' '.join(args)}", flush=True)
    with log_path.open("x", encoding="utf-8") as log:
        return subprocess.run([sys.executable, *args], cwd=ROOT, env={**os.environ, "APP_ENV": "production"},
                              stdout=log, stderr=subprocess.STDOUT, timeout=timeout).returncode


def evaluate_child(script, output, baseline, expected):
    code = run_child([script, "--output", str(output)], output.with_suffix(".runner.log"))
    report = read_report(output)  # Nunca reutiliza um relatório histórico como fallback.
    if code != report.get("exit_code"):
        raise InvalidReport(f"Processo {script} retornou {code}, divergente do relatório")
    return report, compare(baseline, report, expected)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compare", type=Path, help="Somente compara relatório existente; não executa testes")
    args = parser.parse_args()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    folder = ROOT / "evals/reports" / f"gate-{stamp}"
    folder.mkdir(parents=True, exist_ok=False)
    report = {"schema_version": 1, "mode": "compare-only" if args.compare else "full-gate",
              "started_at_utc": datetime.now(timezone.utc).isoformat(), "rows": [], "artifacts": {}}
    try:
        report["evaluated_commit"] = command(["git", "rev-parse", "HEAD"])
        report["worktree_status"] = command(["git", "status", "--short"])
        frozen = command(["git", "show", "v1-baseline:evals/baselines/v1-baseline.json"])
        if frozen != BASELINE.read_text(encoding="utf-8").strip():
            raise InvalidReport("Baseline difere do arquivo imutável da tag v1-baseline")
        report["baseline_sha256"] = hashlib.sha256(BASELINE.read_bytes()).hexdigest()
        files = [ROOT / "compose.yaml", ROOT / "otel/collector.yaml",
                 * (ROOT / "app/assistant").glob("*.py"), * (ROOT / "evals").glob("*.py"),
                 * (ROOT / "evals").glob("*.jsonl"), * (ROOT / ".github/workflows").glob("*.yml")]
        report["files_sha256"] = {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(files)}
        baseline = read_report(BASELINE)
        expected = manifest()
        if args.compare:
            report["artifacts"]["evaluation"] = str(args.compare.resolve())
            report["rows"] = compare(baseline, read_report(args.compare), expected)
        else:
            unit_log = folder / "unit-tests.log"
            unit_code = run_child(["-m", "unittest", "discover", "-s", "evals", "-p", "test_*.py", "-v"], unit_log)
            unit_text = unit_log.read_text(encoding="utf-8")
            count = re.search(r"Ran (\d+) tests? in", unit_text)
            unit_invalid = not count or int(count[1]) == 0 or bool(re.search(r"FAILED \([^)]*errors=", unit_text))
            report["artifacts"]["unit_tests"] = str(unit_log.relative_to(ROOT))
            report["rows"].append({"id": "unit-tests", "baseline": "NEW", "current": f"exit={unit_code}",
                "verdict": "ERROR" if unit_invalid else "PASS" if unit_code == 0 else "FAIL" if unit_code == 1 else "ERROR",
                "reasons": [] if unit_code == 0 and not unit_invalid else ["Testes locais reprovados/inválidos; consulte unit-tests.log"]})
            output = folder / "evaluation.json"
            report["artifacts"]["evaluation"] = str(output.relative_to(ROOT))
            _, rows = evaluate_child("evals/run.py", output, baseline, expected)
            report["rows"].extend(rows)
            if exit_code(rows) != 2:
                output = folder / "observability.json"
                report["artifacts"]["observability"] = str(output.relative_to(ROOT))
                obs_code = run_child(["evals/observability.py", "--output", str(output)], output.with_suffix(".runner.log"))
                obs = read_report(output)
                if obs_code != obs.get("exit_code"):
                    raise InvalidReport("Processo de observabilidade diverge do relatório")
                # Reutiliza apenas a validação, sem inventar uma baseline para testes posteriores à tag.
                index_report(obs)
                observed = {i["id"]: i for i in obs["items"]}
                for item_id in sorted(OBS_IDS | set(observed)):
                    item = observed.get(item_id)
                    status = item["status"] if item else "ERROR"
                    report["rows"].append({"id": item_id, "baseline": "NEW", "current": status, "verdict": status,
                        "reasons": ([item.get("error")] if item and item.get("error") else []) +
                                   ([c.get("criterion") for c in item["checks"] if not c["passed"]] if item else ["Item de observabilidade ausente"])})
                if obs.get("infrastructure_error") or obs.get("restore_error"):
                    raise InvalidReport(obs.get("infrastructure_error") or obs["restore_error"])
            else:
                report["observability_skipped"] = "Avaliação principal inválida; não reiniciar serviços para mascarar a falha"
    except Exception as exc:
        report["rows"].append({"id": "gate-evaluator", "baseline": "N/A", "current": "ERROR", "verdict": "ERROR",
                               "reasons": [f"{type(exc).__name__}: {exc}"]})
    report["exit_code"] = exit_code(report["rows"])
    report["summary"] = {s: sum(r["verdict"] == s for r in report["rows"]) for s in STATUSES}
    report["finished_at_utc"] = datetime.now(timezone.utc).isoformat()
    path = folder / "gate.json"
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for row in report["rows"]:
        print(f"{row['verdict']} {row['id']} baseline={row['baseline']} atual={row['current']} " + "; ".join(row["reasons"]))
    print(f"Gate: {report['summary']}; exit={report['exit_code']}; relatório={path.relative_to(ROOT)}", flush=True)
    return report["exit_code"]


if __name__ == "__main__":
    sys.exit(main())
