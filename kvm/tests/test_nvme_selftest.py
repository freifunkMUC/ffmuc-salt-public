"""When nvme-selftest skips, what it tests and what it counts as a failure."""

import importlib.util
import pathlib
import subprocess
import tempfile
import unittest

SCRIPT = pathlib.Path(__file__).parents[1] / "files" / "nvme_selftest.py"
spec = importlib.util.spec_from_file_location("nvme_selftest", SCRIPT)
selftest = importlib.util.module_from_spec(spec)
spec.loader.exec_module(selftest)


def write(path, text=""):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def log(operation, result=0, string="Completed without error"):
    entry = {"self_test_result": {"value": result, "string": string}}
    return {"current_self_test_operation": {"value": operation}, "table": [entry]}


def started(returncode=0):
    return lambda *args: subprocess.CompletedProcess(args, returncode, "refused\n")


class NvmeSelftest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.sys = pathlib.Path(directory.name) / "sys"
        self.state = pathlib.Path(directory.name) / "mdcheck"
        self.state.mkdir()

    def test_raid_busy(self):
        action = self.sys / "block/md1/md/sync_action"
        write(action, "idle\n")
        write(self.state / "Checked_1")
        self.assertFalse(selftest.raid_busy(self.sys, self.state))
        write(action, "check\n")
        self.assertTrue(selftest.raid_busy(self.sys, self.state))
        write(action, "idle\n")
        write(self.state / "MD_UUID_1")
        self.assertTrue(selftest.raid_busy(self.sys, self.state))

    def test_controllers_in_order(self):
        for name in ("nvme10", "nvme2", "nvme0"):
            (self.sys / "class/nvme" / name).mkdir(parents=True)
        self.assertEqual(
            selftest.controllers(self.sys), ["/dev/nvme0", "/dev/nvme2", "/dev/nvme10"]
        )

    def run_test(self, logs, returncode=0):
        states = iter(logs)
        return selftest.test(
            "/dev/nvme0",
            "short",
            run=lambda device: next(states),
            start=started(returncode),
            sleep=lambda seconds: None,
        )

    def test_passed_after_running(self):
        self.assertIsNone(self.run_test([log(1), log(0)]))

    def test_failed_segment(self):
        self.assertEqual(self.run_test([log(0, 7, "segment 2")]), "segment 2")

    def test_refused(self):
        self.assertIn("could not start", self.run_test([], returncode=4))

    def test_never_finishes(self):
        self.assertIn("still running", self.run_test([log(1)] * 60))


if __name__ == "__main__":
    unittest.main()
