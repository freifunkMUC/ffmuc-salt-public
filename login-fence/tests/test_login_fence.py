"""Offline tests of the login fence. Run with python3 -m unittest discover -s login-fence/tests."""

import os
from pathlib import Path
import subprocess
import tempfile
import time
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "files/ffmuc-login-fence.sh"

STUBS = {
    # prints the pillar value of $ANSWER, fails when empty (master unreachable)
    "salt-call": '[ -n "$ANSWER" ] || exit 1; echo "{\\"local\\": \\"$ANSWER\\"}"',
    "iptables": 'case "$*" in *" -C "*) [ -e "$D/rule" ];; *" -I "*) touch "$D/rule";; *" -D "*) rm "$D/rule";; esac',
    "docker": 'case $1 in info) [ ! -e "$D/nodocker" ];; inspect) [ -e "$D/run-${4}" ] && echo true || echo false;;'
    ' stop) rm "$D/run-$2";; start) shift; for c; do touch "$D/run-$c"; done;; esac',
}


class Fence(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        for name, body in STUBS.items():
            path = self.dir / name
            path.write_text("#!/bin/sh\n" + body + "\n")
            path.chmod(0o755)
        for container in ("keycloak-keycloak-1", "vaultwarden"):
            (self.dir / f"run-{container}").touch()

    def run_fence(self, answer):
        env = dict(
            os.environ,
            PATH=f"{self.dir}:{os.environ['PATH']}",
            D=str(self.dir),
            STATE=str(self.dir / "state"),
            ANSWER=answer,
        )
        subprocess.run(["bash", str(SCRIPT)], env=env, check=True, capture_output=True)

    def fenced(self):
        return (self.dir / "rule").exists()

    def running(self):
        return (self.dir / "run-vaultwarden").exists()

    def age_heartbeat(self):
        old = time.time() - 3600
        os.utime(self.dir / "state/alive", (old, old))

    def test_home_host_stays_open(self):
        self.run_fence("docker07")
        self.assertFalse(self.fenced())
        self.assertTrue(self.running())

    def test_other_host_closes_and_back_reopens(self):
        self.run_fence("docker07")
        self.run_fence("docker04")
        self.assertTrue(self.fenced())
        self.assertFalse(self.running())
        self.run_fence("docker07")
        self.assertFalse(self.fenced())
        self.assertTrue(self.running())

    def test_master_unreachable_shortly_after_running_keeps_state(self):
        self.run_fence("docker07")
        self.run_fence("")
        self.assertFalse(self.fenced())

    def test_master_unreachable_after_long_outage_closes(self):
        self.run_fence("docker07")
        self.age_heartbeat()
        (self.dir / "nodocker").touch()  # at boot, before docker
        self.run_fence("")
        self.assertTrue(self.fenced())
        self.run_fence("docker07")
        self.assertFalse(self.fenced())

    def test_fenced_stays_fenced_without_master(self):
        self.run_fence("docker07")
        self.run_fence("docker04")
        self.age_heartbeat()
        self.run_fence("")
        self.assertTrue(self.fenced())

    def test_override(self):
        (self.dir / "state").mkdir()
        (self.dir / "state/override").touch()
        self.run_fence("docker04")
        self.assertFalse(self.fenced())


if __name__ == "__main__":
    unittest.main()
