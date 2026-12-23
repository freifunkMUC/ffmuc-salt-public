"""Tests for the drift report and its icinga check.

Run: python3 -m unittest discover -s highstate-drift/tests
"""

import json
import os
import unittest
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def load(name, path):
    loader = SourceFileLoader(name, os.path.join(ROOT, path))
    module = module_from_spec(spec_from_loader(name, loader))
    loader.exec_module(module)
    return module


report = load("drift_report", "highstate-drift/files/highstate-drift")
check = load("drift_check", "icinga2/plugins/check_highstate_drift")


def chunk(name, result):
    return {"__id__": name, "result": result, "changes": {}}


class ReportTest(unittest.TestCase):
    def test_pending_and_failed(self):
        out = {
            "local": {
                "1": chunk("b", None),
                "2": chunk("a", None),
                "3": chunk("c", False),
                "4": chunk("d", True),
                "5": chunk("dnsdist-repo-key", None),
            }
        }
        self.assertEqual(report.parse(json.dumps(out)), (["a", "b"], ["c"]))

    def test_chunk_without_id(self):
        out = {"local": {"git_|-/srv/x_|-url_|-latest": {"result": False}}}
        self.assertEqual(report.parse(json.dumps(out)), ([], ["/srv/x"]))

    def test_concurrent_job_is_not_a_failure(self):
        message = 'The function "state.apply" is running as PID 7 and was started at 2026 with jid 1'
        self.assertIsNone(report.parse(json.dumps({"local": [message]})))

    def test_render_error_keeps_no_message(self):
        pending, failed = report.parse(
            json.dumps({"local": ["Rendering SLS failed: secret"]})
        )
        self.assertEqual(pending, [])
        self.assertEqual(failed, ["render or compile error (1)"])


class CheckTest(unittest.TestCase):
    def state(self, pending=(), failed=(), age=0):
        rep = {
            "time": 1000000 - age,
            "sls": "nginx",
            "pending": list(pending),
            "failed": list(failed),
        }
        return check.evaluate(rep, 1000000)[0]

    def test_states(self):
        self.assertEqual(self.state(), 0)
        self.assertEqual(self.state(pending=["x"]), 1)
        self.assertEqual(self.state(failed=["x"]), 2)
        self.assertEqual(self.state(age=37 * 3600), 3)


if __name__ == "__main__":
    unittest.main()
