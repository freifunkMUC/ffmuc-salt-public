"""dnsdist-check: a configuration with a certificate dnsdist cannot read is refused.

Run: python3 -m unittest discover -s dnsdist/tests
"""

import os
import shutil
import subprocess
import tempfile
import unittest

CHECK = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "dnsdist-check"
)


class CheckTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.cert = self.file("cert.pem", "x")
        self.key = self.file("key.pem", "x")

    def file(self, name, text):
        path = os.path.join(self.tmp, name)
        with open(path, "w") as f:
            f.write(text)
        return path

    def check(self, text, dnsdist="true"):
        env = dict(os.environ, DNSDIST=shutil.which(dnsdist), DNSDIST_RUN_AS="")
        return subprocess.run(
            [CHECK, self.file("conf", text)], env=env, capture_output=True, text=True
        )

    def test_readable_certificates(self):
        text = 'ssl_cert="%s"\naddTLSLocal("::", ssl_cert, "%s")\n'
        self.assertEqual(self.check(text % (self.cert, self.key)).returncode, 0)

    def test_missing_key_is_refused_and_named(self):
        result = self.check('ssl_key="%s/gone.pem"\n' % self.tmp)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("gone.pem", result.stderr)

    def test_refused_by_dnsdist(self):
        self.assertNotEqual(self.check("", dnsdist="false").returncode, 0)

    def test_comments_and_configs_without_certificates(self):
        self.assertEqual(self.check('-- old: "/nowhere/key.pem"\n').returncode, 0)


if __name__ == "__main__":
    unittest.main()
