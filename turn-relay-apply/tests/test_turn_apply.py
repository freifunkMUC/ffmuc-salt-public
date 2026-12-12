"""Tests for the nightly TURN relay run (turn-relay-apply/files/ffmuc-turn-apply.py).

Synthetic salt-ssh results only, no Docker, no SSH.
Run: python3 -m unittest discover -s turn-relay-apply/tests
"""

import importlib.util
import json
import os
import tempfile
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
            {"return": {}, "retcode": 1},
            None,
            {},
            "text",
        ):
            ok, _, _ = ta.summarize(value)
            self.assertFalse(ok, value)


class SaltSsh(unittest.TestCase):
    def call(self, **kw):
        with mock.patch.object(ta.subprocess, "run", **kw) as run:
            out = ta.salt_ssh("turn2.meet.ffmuc.net", 900, "state.apply", "jitsi.turn")
        return out, run

    def test_command_and_result(self):
        proc = mock.Mock(
            returncode=0, stdout=json.dumps({"turn2.meet.ffmuc.net": CLEAN})
        )
        (value, err), run = self.call(return_value=proc)
        self.assertEqual((value, err), (CLEAN, None))
        cmd = run.call_args.args[0]
        self.assertEqual(
            cmd[:6], ["docker", "exec", "-u", "salt", ta.MASTER, "timeout"]
        )
        self.assertEqual(
            cmd[-5:],
            [
                "salt-ssh",
                "turn2.meet.ffmuc.net",
                "state.apply",
                "jitsi.turn",
                "--out=json",
            ],
        )
        self.assertEqual(run.call_args.kwargs["timeout"], 930)

    def test_errors_are_labels_without_output(self):
        cases = [
            ({"side_effect": ta.subprocess.TimeoutExpired("docker", 1)}, "hung"),
            ({"side_effect": FileNotFoundError("docker")}, "not runnable"),
            ({"return_value": mock.Mock(returncode=124, stdout="")}, "timed out"),
            ({"return_value": mock.Mock(returncode=1, stdout=SECRET)}, "no JSON"),
            ({"return_value": mock.Mock(returncode=0, stdout="{}")}, "no JSON"),
        ]
        for kw, word in cases:
            (value, err), _ = self.call(**kw)
            self.assertIsNone(value)
            self.assertIn(word, err)
            self.assertNotIn(SECRET, err)


class Main(unittest.TestCase):
    def run_main(self, fake, *argv):
        calls = []

        def salt_ssh(relay, timeout, *args):
            calls.append((relay.split(".")[0],) + args)
            if args[0] == "cmd.retcode":
                return (1 if getattr(self, "cancel_fails", False) else 0), None
            return fake(relay, *args), None

        with tempfile.TemporaryDirectory() as tmp, mock.patch.multiple(
            ta, salt_ssh=salt_ssh, LOCK=os.path.join(tmp, "lock")
        ), mock.patch.object(ta.time, "sleep") as sleep, mock.patch("builtins.print"):
            code = ta.main(["ffmuc-turn-apply", *argv])
        self.slept = sleep.called
        return code, calls

    def test_turn2_first_then_turn1(self):
        code, calls = self.run_main(
            lambda r, *a: True if a[0] == "service.status" else CLEAN
        )
        self.assertEqual(code, 0)
        self.assertFalse(self.slept)
        self.assertEqual(
            [(c[0], c[1]) for c in calls],
            [
                ("turn2", "state.apply"),
                ("turn2", "cmd.retcode"),
                ("turn2", "service.status"),
                ("turn1", "state.apply"),
                ("turn1", "cmd.retcode"),
                ("turn1", "service.status"),
            ],
        )
        self.assertTrue(all(ta.GUARD in c for c in calls if c[1] == "state.apply"))

    def test_guard_not_cancelled_stops(self):
        self.cancel_fails = True
        code, calls = self.run_main(
            lambda r, *a: True if a[0] == "service.status" else CLEAN
        )
        self.assertEqual(code, 1)
        self.assertEqual([c[1] for c in calls], ["state.apply", "cmd.retcode"])

    def test_guard_cancelled_after_failed_apply(self):
        code, calls = self.run_main(
            lambda r, *a: result(state("cmd", "x", result=False))
        )
        self.assertEqual(code, 1)
        self.assertEqual([c[1] for c in calls], ["state.apply", "cmd.retcode"])

    def test_restart_waits_before_status(self):
        restart = result(
            state("service", "coturn-upstream", changes={"coturn-upstream": True})
        )
        code, _ = self.run_main(
            lambda r, *a: True if a[0] == "service.status" else restart
        )
        self.assertEqual(code, 0)
        self.assertTrue(self.slept)

    def test_failure_on_turn2_leaves_turn1_alone(self):
        code, calls = self.run_main(
            lambda r, *a: result(state("cmd", "x", result=False))
        )
        self.assertEqual(code, 1)
        self.assertEqual({c[0] for c in calls}, {"turn2"})

    def test_pending_outside_dry_run_fails(self):
        code, calls = self.run_main(
            lambda r, *a: result(state("cmd", "x", result=None))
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
        pending = result(state("service", "coturn-upstream", result=None))
        code, calls = self.run_main(lambda r, *a: pending, "--test")
        self.assertEqual(code, 0)
        self.assertEqual(len(calls), 2)
        self.assertTrue(all("test=True" in c for c in calls))

    def test_lock_held(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "lock")
            with open(path, "w") as held, mock.patch.object(ta, "LOCK", path):
                ta.fcntl.flock(held, ta.fcntl.LOCK_EX)
                with mock.patch.object(ta, "run") as run, mock.patch("builtins.print"):
                    self.assertEqual(ta.main(["x"]), 1)
                run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
