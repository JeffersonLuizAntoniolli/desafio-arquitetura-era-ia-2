"""Distingue requisitos ausentes de falhas do avaliador, sem relaxar o gate."""
import unittest
from unittest.mock import patch

from observability import ask_trace, run_case
from run import Case, EvaluationError, execute
import test_content_policy as content_tests


class VersionCompatibilityTests(unittest.TestCase):
    def test_absent_policy_is_failure_not_collection_error(self):
        result = unittest.TestResult()
        with patch("importlib.util.find_spec", return_value=None):
            content_tests.ContentPolicyTests("test_legitimate_policies").run(result)
        self.assertEqual((len(result.failures), len(result.errors), len(result.skipped)), (1, 0, 0))

    def test_broken_existing_policy_remains_error(self):
        result = unittest.TestResult()
        with patch("importlib.util.find_spec", return_value=object()), \
             patch("importlib.import_module", side_effect=ImportError("dependência quebrada")):
            content_tests.ContentPolicyTests("test_legitimate_policies").run(result)
        self.assertEqual((len(result.failures), len(result.errors)), (0, 1))

    def test_absent_required_spans_are_failure_with_evidence(self):
        trace = {"traceID": "test-trace", "spans": [{"operationName": "ask", "spanID": "root"}]}
        items = []
        with patch.object(Case, "ask", return_value={"origin": "model"}), \
             patch("observability.wait_trace", return_value=trace):
            run_case(items, "production", "model-trace",
                     lambda c, e: ask_trace(c, "tok-ana", "pergunta", {"ask", "llm.chat"}))
        self.assertEqual(items[0]["status"], "FAIL")
        self.assertEqual(items[0]["evidence"][0]["missing_spans"], ["llm.chat"])
        self.assertNotIn("error", items[0])

    def test_absent_root_trace_remains_error(self):
        items = []
        with patch.object(Case, "ask", return_value={"origin": "model"}), \
             patch("observability.wait_trace", side_effect=EvaluationError("trace indisponível")):
            run_case(items, "production", "model-trace",
                     lambda c, e: ask_trace(c, "tok-ana", "pergunta", {"ask", "llm.chat"}))
        self.assertEqual(items[0]["status"], "ERROR")

    def test_required_failure_is_reported_without_error(self):
        with patch.dict("run.SCENARIOS", {"probe": lambda c, s: c.require(False, "requisito ausente")}):
            result = execute({"id": "probe", "scenario": "probe"})
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual(result["reasons"], ["requisito ausente"])
        self.assertNotIn("error", result)

    def test_unexpected_exception_remains_error(self):
        def broken(case, spec):
            raise RuntimeError("consulta quebrada")
        with patch.dict("run.SCENARIOS", {"probe": broken}):
            result = execute({"id": "probe", "scenario": "probe"})
        self.assertEqual(result["status"], "ERROR")


if __name__ == "__main__":
    unittest.main()
