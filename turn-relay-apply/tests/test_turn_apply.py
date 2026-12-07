"""Tests for the nightly TURN relay run (turn-relay-apply/files/ffmuc-turn-apply.py).

Synthetic salt-ssh results only, no Docker, no SSH.
Run: python3 -m unittest discover -s turn-relay-apply/tests
"""

import importlib.util
import os
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(os.path.dirname(HERE), "files", "ffmuc-turn-apply.py")

spec = importlib.util.spec_from_file_location("turn_apply", SCRIPT)
ta = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ta)

SECRET = "static-auth-secret=do-not-print"


def state(mod, sid, result=True, changes=None, run=0):
    key = "%s_|-%s_|-%s_|-x" % (mod, sid, sid)
    return key, {
        "result": result,
        "changes": changes or {},
        "__run_num__": run,
        "comment": SECRET,
    }


def result(*states):
    return dict(states)


CLEAN = result(state("file", "/etc/turnserver.conf"))


class Summarize(unittest.TestCase):
    def test_clean_run(self):
        ok, restarted, lines = ta.summarize(
            result(
                state("file", "/etc/turnserver.conf"),
                state("service", "coturn-upstream", run=1),
            )
        )
        self.assertTrue(ok)
        self.assertFalse(restarted)
        self.assertEqual(lines, ["states 2, ok 2, pending 0, failed 0"])

    def test_restart_detected_and_no_values(self):
        ok, restarted, lines = ta.summarize(
            result(
                state("file", "/etc/turnserver.conf", changes={"diff": SECRET}),
                state(
                    "service",
                    "coturn-upstream",
                    changes={"coturn-upstream": True},
                    run=1,
                ),
            )
        )
        self.assertTrue(ok)
        self.assertTrue(restarted)
        self.assertNotIn(SECRET, "\n".join(lines))
        self.assertIn("changed file /etc/turnserver.conf", lines)

    def test_failed_state(self):
        ok, _, lines = ta.summarize(result(state("cmd", "coturn-image", result=False)))
        self.assertFalse(ok)
        self.assertIn("FAILED cmd coturn-image", lines)

    def test_render_error_first_line_only(self):
        err = (
            "Rendering SLS 'base:jitsi.turn' failed: undefined in \"%s\"\nsnippet %s"
            % (SECRET, SECRET)
        )
        ok, _, lines = ta.summarize([err])
        self.assertFalse(ok)
        self.assertNotIn(SECRET, "\n".join(lines))

    def test_ssh_error_and_empty(self):
        for value in (
            {"stderr": "Permission denied", "retcode": 255},
            None,
            {},
            "text",
        ):
            ok, _, _ = ta.summarize(value)
            self.assertFalse(ok, value)


class Main(unittest.TestCase):
    def run_main(self, fake, *argv):
        calls = []

        def salt_ssh(relay, *args):
            calls.append((relay.split(".")[0],) + args)
            return fake(relay, *args)

        with mock.patch.object(ta, "salt_ssh", salt_ssh), mock.patch.object(
            ta.time, "sleep"
        ):
            with mock.patch("builtins.print"):
                code = ta.main(["ffmuc-turn-apply", *argv])
        return code, calls

    def test_turn2_first_then_turn1(self):
        code, calls = self.run_main(
            lambda r, *a: True if a[0] == "service.status" else CLEAN
        )
        self.assertEqual(code, 0)
        self.assertEqual(
            [(c[0], c[1]) for c in calls],
            [
                ("turn2", "state.apply"),
                ("turn2", "service.status"),
                ("turn1", "state.apply"),
                ("turn1", "service.status"),
            ],
        )

    def test_failure_on_turn2_leaves_turn1_alone(self):
        code, calls = self.run_main(
            lambda r, *a: result(state("cmd", "x", result=False))
        )
        self.assertEqual(code, 1)
        self.assertEqual({c[0] for c in calls}, {"turn2"})

    def test_coturn_down_on_turn2_stops(self):
        code, calls = self.run_main(
            lambda r, *a: False if a[0] == "service.status" else CLEAN
        )
        self.assertEqual(code, 1)
        self.assertEqual({c[0] for c in calls}, {"turn2"})

    def test_dry_run(self):
        code, calls = self.run_main(lambda r, *a: CLEAN, "--test")
        self.assertEqual(code, 0)
        self.assertEqual(len(calls), 2)
        self.assertTrue(all("test=True" in c for c in calls))


if __name__ == "__main__":
    unittest.main()
