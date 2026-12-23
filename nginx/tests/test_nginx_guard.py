"""nginx-guard: a configuration that nginx refuses is replaced by the previous one.

Skipped without an nginx binary. Run: python3 -m unittest discover -s nginx/tests
"""

import os
import shutil
import subprocess
import tempfile
import unittest

GUARD = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "files", "nginx-guard"
)
NGINX = shutil.which("nginx") or (
    "/usr/sbin/nginx" if os.path.exists("/usr/sbin/nginx") else None
)


@unittest.skipUnless(NGINX, "nginx not installed")
class GuardTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.conf = os.path.join(self.tmp, "nginx")
        os.mkdir(self.conf)
        self.main = os.path.join(self.conf, "nginx.conf")
        self.write("error_log stderr;\npid %s/nginx.pid;\nevents {}\n" % self.tmp)
        self.env = dict(
            os.environ,
            NGINX_CONF_DIR=self.conf,
            NGINX_GUARD_DIR=os.path.join(self.tmp, "state"),
            NGINX_TEST="%s -t -q -e stderr -c %s" % (NGINX, self.main),
        )

    def write(self, text):
        with open(self.main, "w") as f:
            f.write(text)

    def read(self):
        with open(self.main) as f:
            return f.read()

    def guard(self, action):
        return subprocess.run(
            [GUARD, action], env=self.env, capture_output=True, text=True
        )

    def test_broken_config_is_refused(self):
        good = self.read()
        self.assertEqual(self.guard("snapshot").returncode, 0)
        self.write(good + "no_such_directive on;\n")
        self.assertEqual(self.guard("restore").returncode, 0)
        self.assertEqual(self.read(), good)
        with open(os.path.join(self.tmp, "state", "rejected", "nginx.conf")) as f:
            self.assertIn("no_such_directive", f.read())

    def test_no_snapshot_of_a_broken_config(self):
        self.assertEqual(self.guard("snapshot").returncode, 0)
        self.write("broken {\n")
        # a second run must not keep the older snapshot around
        self.assertIn("no snapshot", self.guard("snapshot").stdout)
        self.assertEqual(self.guard("restore").returncode, 1)
        self.assertEqual(self.read(), "broken {\n")

    def test_half_copied_snapshot_is_not_restored(self):
        bin_dir = os.path.join(self.tmp, "bin")
        os.mkdir(bin_dir)
        fake = os.path.join(bin_dir, "cp")
        with open(fake, "w") as f:
            # copies nginx.conf only, then fails like a full disk
            f.write(
                '#!/bin/sh\nmkdir -p "$3" && /bin/cp "$2/nginx.conf" "$3/"\nexit 1\n'
            )
        os.chmod(fake, 0o755)
        os.mkdir(os.path.join(self.conf, "sites"))
        self.env["PATH"] = bin_dir + os.pathsep + self.env["PATH"]
        self.assertNotEqual(self.guard("snapshot").returncode, 0)
        self.assertEqual(self.guard("restore").returncode, 1)
        self.assertTrue(os.path.isdir(os.path.join(self.conf, "sites")))


if __name__ == "__main__":
    unittest.main()
