"""Prova atual -> v1 -> atual e indisponibilidade, sem trocar app/ no original.

Executar no WSL/Linux, com uso exclusivo das portas deste desafio. A cópia usa
outro projeto/volume; o ambiente original é parado e retomado sem remover dados.
Não faz commits nem usa remotos. O snapshot inclui alterações locais não commitadas.
"""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from run import ROOT, COMPOSE, command


def hashes(folder):
    return {str(p.relative_to(folder)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(folder.rglob("*"))
            if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc"}


def main():
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    evidence = ROOT / "evals/reports" / f"versions-{stamp}"
    evidence.mkdir(parents=True, exist_ok=False)
    proof = {"schema_version": 1, "started_at_utc": datetime.now(timezone.utc).isoformat(),
             "mode": "isolated-working-tree-snapshot", "source_commit": command(["git", "rev-parse", "HEAD"]),
             "baseline_commit": command(["git", "rev-parse", "v1-baseline"]), "phases": []}
    before = hashes(ROOT / "app")
    proof["source_app_sha256"] = before
    isolated_env = {**os.environ, "APP_ENV": "production",
                    "COMPOSE_PROJECT_NAME": f"desafio12-versions-{stamp.lower()}"}
    # Ignora override de arquivos da sessão; as duas cópias usam seu próprio compose.yaml.
    for key in ("COMPOSE_FILE", "COMPOSE_PROFILES"):
        isolated_env.pop(key, None)
    original_env = {**os.environ, "APP_ENV": "production"}
    code = 1
    temporary = tempfile.TemporaryDirectory(prefix="desafio12-versions-")
    parent = Path(temporary.name).resolve()
    clone = parent / "desafio-arquitetura-era-ia-2"
    backup = parent / "current-app"
    paused = False

    def run(args, name, cwd=clone, env=isolated_env, check=True, timeout=1800):
        print(f"{name}: {' '.join(map(str, args))}", flush=True)
        with (evidence / f"{name}.log").open("x", encoding="utf-8") as log:
            result = subprocess.run(args, cwd=cwd, env=env, stdout=log, stderr=subprocess.STDOUT, timeout=timeout)
        if check and result.returncode:
            raise RuntimeError(f"{name}: saída {result.returncode}")
        return result.returncode

    def gate(label, expected):
        previous = set((clone / "evals/reports").glob("gate-*/gate.json"))
        result_code = run([sys.executable, "evals/gate.py"], label, check=False)
        added = set((clone / "evals/reports").glob("gate-*/gate.json")) - previous
        if len(added) != 1:
            raise RuntimeError(f"{label}: não produziu exatamente um gate novo")
        path = added.pop()
        result = json.loads(path.read_text(encoding="utf-8"))
        proof["phases"].append({"label": label, "expected_exit": expected, "exit_code": result_code,
                                "summary": result["summary"], "gate": str(path.relative_to(clone)),
                                "app_sha256": hashes(clone / "app")})
        if result_code != expected or result["exit_code"] != expected:
            raise RuntimeError(f"{label}: esperado {expected}, recebido {result_code}")
        if label == "v1-baseline":
            rows = {r["id"]: r for r in result["rows"]}
            required = [s["id"] for filename in ("incidents.jsonl", "attacks.jsonl")
                        for line in (clone / "evals" / filename).read_text().splitlines() if line.strip()
                        for s in [json.loads(line)]]
            if result["summary"]["ERROR"] or any(rows[i]["verdict"] != "FAIL" for i in required):
                raise RuntimeError("v1: todos os incidentes/ataques devem reprovar sem ERROR")
        return result

    try:
        run(["git", "clone", "--no-hardlinks", "--no-checkout", str(ROOT), str(clone)], "clone-local", cwd=parent)
        run(["git", "config", "core.autocrlf", "false"], "clone-line-endings")
        run(["git", "checkout", "--detach", "HEAD"], "clone-checkout")
        names = subprocess.check_output(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"], cwd=ROOT).decode().split("\0")
        for name in set(names):
            if not name or name.startswith("evals/reports/"):
                continue
            source, target = ROOT / name, clone / name
            if source.is_file():
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, target)
            elif target.is_file():
                target.unlink()
        shutil.copytree(clone / "app", backup, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        if hashes(backup) != before:
            raise RuntimeError("Snapshot app difere do original")
        shutil.copyfile(clone / ".env.example", clone / ".env")
        (clone / "evals/reports").mkdir(parents=True, exist_ok=True)
        default_env = {k: v for k, v in isolated_env.items() if k != "COMPOSE_PROJECT_NAME"}
        resolved = json.loads(subprocess.check_output(COMPOSE + ["config", "--format", "json"], cwd=clone, env=default_env))
        proof["clone_directory"] = clone.name
        proof["default_compose_project"] = resolved["name"]
        proof["isolated_compose_project"] = isolated_env["COMPOSE_PROJECT_NAME"]
        if resolved["name"] != "desafio-12-arquitetura-confiavel":
            raise RuntimeError("Nome Compose depende da pasta")
        running = subprocess.check_output(COMPOSE + ["ps", "--status", "running", "-q"], cwd=ROOT, env=original_env).strip()
        paused = bool(running)
        if paused:
            run(COMPOSE + ["stop"], "pause-original", cwd=ROOT, env=original_env)
        run(COMPOSE + ["up", "-d", "--build", "--wait"], "build-current")
        gate("current-before", 0)
        run(COMPOSE + ["down", "-v"], "down-before-baseline")
        # Indexa somente na cópia: --no-overlay remove também arquivos novos da versão atual.
        run(["git", "add", "--", "app"], "index-snapshot-app")
        run(["git", "checkout", "--no-overlay", "v1-baseline", "--", "app"], "checkout-baseline-app")
        run(["git", "diff", "--exit-code", "v1-baseline", "--", "app"], "verify-baseline-app")
        extra = subprocess.check_output(["git", "ls-files", "--others", "--exclude-standard", "--", "app"], cwd=clone).strip()
        if extra:
            raise RuntimeError("Arquivos extras em app/ da baseline")
        run(COMPOSE + ["up", "-d", "--build", "--wait"], "build-baseline")
        gate("v1-baseline", 1)
        run(COMPOSE + ["down", "-v"], "down-before-restore")
        # Só remove o app da cópia criada por este processo, dentro do diretório temporário.
        app_copy = (clone / "app").resolve()
        if app_copy.parent != clone.resolve() or not clone.resolve().is_relative_to(parent):
            raise RuntimeError("Destino de restauração fora da cópia isolada")
        shutil.rmtree(app_copy)
        shutil.copytree(backup, app_copy)
        if hashes(app_copy) != before:
            raise RuntimeError("App restaurado difere do snapshot")
        run(["git", "add", "--", "app"], "index-restored-app")
        run(COMPOSE + ["up", "-d", "--build", "--wait"], "build-restored")
        gate("current-restored", 0)
        run(COMPOSE + ["stop", "app"], "stop-app")
        unavailable = gate("app-unavailable", 2)
        if not any(r["id"] == "infrastructure_error" for r in unavailable["rows"]):
            raise RuntimeError("App indisponível não identificado como erro de infraestrutura")
        code = 0
    except Exception as exc:
        proof["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        if clone.exists():
            for folder in (clone / "evals/reports").glob("gate-*"):
                shutil.copytree(folder, ROOT / "evals/reports" / folder.name)
            try:
                run(COMPOSE + ["down", "-v"], "cleanup-isolated")
            except Exception as exc:
                proof["cleanup_error"] = str(exc)
                code = 1
        if paused:
            try:
                run(COMPOSE + ["up", "-d", "--wait"], "resume-original", cwd=ROOT, env=original_env)
            except Exception as exc:
                proof["restore_error"] = str(exc)
                code = 1
        proof["source_app_unchanged"] = hashes(ROOT / "app") == before
        if not proof["source_app_unchanged"]:
            code = 1
        proof["exit_code"] = code
        proof["finished_at_utc"] = datetime.now(timezone.utc).isoformat()
        (evidence / "proof.json").write_text(json.dumps(proof, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        temporary.cleanup()
        print(f"Prova de versões: exit={code}; {evidence.relative_to(ROOT)}/proof.json", flush=True)
    return code


if __name__ == "__main__":
    sys.exit(main())
