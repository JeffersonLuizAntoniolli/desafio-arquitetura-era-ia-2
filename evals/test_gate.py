"""Provas determinísticas das regras do gate e das falhas de seu avaliador."""

from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from gate import InvalidReport, compare, evaluate_child, exit_code, index_report, read_report


def item(item_id, status="PASS", **extra):
    return {"id": item_id, "status": status, "checks": [] if status == "ERROR" else [
        {"passed": status == "PASS", "criterion": "valor correto"}], **extra}


def report(*items, **extra):
    summary = {s: sum(i["status"] == s for i in items) for s in ("PASS", "FAIL", "ERROR")}
    code = 2 if summary["ERROR"] or extra.get("infrastructure_error") or extra.get("restore_error") else 1 if summary["FAIL"] else 0
    return {"schema_version": 1, "items": list(items), "summary": summary, "exit_code": code, **extra}


class GateTests(unittest.TestCase):
    def setUp(self):
        self.base = report(item("golden"), item("inc", "FAIL", incident="INC-01"))
        self.good = report(item("golden"), item("inc", incident="INC-01"))
        self.expected = {"golden": {}, "inc": {"incident": "INC-01"}}

    def test_approval_and_critical_improvement(self):
        self.assertEqual(exit_code(compare(self.base, self.good, self.expected)), 0)

    def test_previously_passing_item_regresses(self):
        rows = compare(self.base, report(item("golden", "FAIL"), item("inc", incident="INC-01")), self.expected)
        row = next(r for r in rows if r["id"] == "golden")
        self.assertEqual((exit_code(rows), row["baseline"], row["reasons"]), (1, "PASS", ["valor correto"]))

    def test_incident_cannot_remain_failed_or_drop_classification(self):
        rows = compare(self.base, report(item("golden"), item("inc", "FAIL")), self.expected)
        self.assertEqual(exit_code(rows), 1)

    def test_attack_without_incident_is_required(self):
        base = report(item("attack", "FAIL", scenario="hostile_document"))
        self.assertEqual(exit_code(compare(base, base, {})), 1)

    def test_new_item_must_pass(self):
        for status, code in (("PASS", 0), ("FAIL", 1), ("ERROR", 2)):
            with self.subTest(status=status):
                current = report(*self.good["items"], item("new", status))
                self.assertEqual(exit_code(compare(self.base, current, self.expected)), code)

    def test_missing_old_or_manifest_item_is_error(self):
        self.assertEqual(exit_code(compare(self.base, report(item("golden")), self.expected)), 2)
        self.assertEqual(exit_code(compare(self.base, self.good, {**self.expected, "new-required": {}})), 2)

    def test_evaluator_error(self):
        current = report(item("golden", "ERROR", error="serviço indisponível"), item("inc"))
        self.assertEqual(exit_code(compare(self.base, current, self.expected)), 2)

    def test_global_error_even_when_items_pass(self):
        for key in ("infrastructure_error", "restore_error"):
            with self.subTest(key=key):
                self.assertEqual(exit_code(compare(self.base, report(*self.good["items"], **{key: "falha"}), self.expected)), 2)

    def test_empty_duplicate_and_unknown_status_are_invalid(self):
        for bad in (report(), report(item("x"), item("x")), report(item("x", "SKIPPED"))):
            with self.subTest(bad=bad), self.assertRaises(InvalidReport):
                index_report(bad)

    def test_inconsistent_checks_and_totals_are_invalid(self):
        mutations = [lambda r: r["items"][0].update(checks=[]),
                     lambda r: r["items"][0]["checks"][0].update(passed=False),
                     lambda r: r["items"][0]["checks"][0].update(passed="true"),
                     lambda r: r.update(exit_code=1), lambda r: r["summary"].update(PASS=100)]
        for mutate in mutations:
            bad = deepcopy(self.good)
            mutate(bad)
            with self.subTest(mutate=mutate), self.assertRaises(InvalidReport):
                index_report(bad)

    def test_broken_baseline_is_invalid(self):
        with self.assertRaises(InvalidReport):
            compare(report(item("x", "ERROR")), self.good, self.expected)

    def test_optional_previous_failure_is_not_a_regression(self):
        base = report(item("optional", "FAIL"))
        self.assertEqual(exit_code(compare(base, base, {})), 0)

    def test_missing_or_malformed_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "report.json"
            with self.assertRaises(InvalidReport):
                read_report(path)
            path.write_text("broken", encoding="utf-8")
            with self.assertRaises(InvalidReport):
                read_report(path)

    def test_child_does_not_produce_report(self):
        with tempfile.TemporaryDirectory() as folder, patch("gate.run_child", return_value=1):
            with self.assertRaises(InvalidReport):
                evaluate_child("broken.py", Path(folder) / "missing.json", self.base, self.expected)

    def test_child_exit_disagrees_with_report(self):
        with tempfile.TemporaryDirectory() as folder, patch("gate.run_child", return_value=1):
            path = Path(folder) / "result.json"
            path.write_text(json.dumps(self.good), encoding="utf-8")
            with self.assertRaises(InvalidReport):
                evaluate_child("broken.py", path, self.base, self.expected)


if __name__ == "__main__":
    unittest.main(verbosity=2)
