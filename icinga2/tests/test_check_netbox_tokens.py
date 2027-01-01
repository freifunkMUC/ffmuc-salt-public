"""check_netbox_tokens: states by days left, against a fake docker."""

import os
import pathlib
import subprocess
import tempfile
import unittest

PLUGIN = pathlib.Path(__file__).resolve().parents[1] / "plugins/check_netbox_tokens"


class Check(unittest.TestCase):
    def run_check(self, rows, code=0):
        with tempfile.TemporaryDirectory() as tmp:
            fake = pathlib.Path(tmp) / "docker"
            fake.write_text(f"#!/bin/sh\nprintf '{rows}'\nexit {code}\n")
            fake.chmod(0o755)
            script = pathlib.Path(tmp) / "check"
            script.write_text(PLUGIN.read_text().replace("/usr/bin/docker", str(fake)))
            done = subprocess.run(
                ["bash", str(script)], capture_output=True, text=True, env=os.environ
            )
            return done.returncode, done.stdout

    def test_states(self):
        for rows, state in (
            ("3 300\\n4 42\\n", 0),
            ("3 41\\n", 1),
            ("3 300\\n6 -\\n", 1),
            ("3 13\\n6 -\\n", 2),
            ("3 -1\\n", 2),
            ("", 3),
            ("nonsense\\n", 3),
        ):
            with self.subTest(rows=rows):
                self.assertEqual(self.run_check(rows)[0], state)

    def test_failed_query(self):
        self.assertEqual(self.run_check("3 300\\n", code=2)[0], 3)

    def test_names_due_ids(self):
        line = self.run_check("3 300\\n9 20\\n")[1]
        self.assertIn("ends in 20 days", line)
        self.assertIn("id 9: 20 d", line)
