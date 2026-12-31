"""How check_ffmuc_ca_expiry judges valid, expiring, expired and missing certificate files."""

import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

PLUGIN = (
    pathlib.Path(__file__).resolve().parents[1] / "plugins" / "check_ffmuc_ca_expiry"
)


@unittest.skipUnless(shutil.which("openssl"), "openssl is missing")
class CaExpiryTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.dir = pathlib.Path(cls.tmp.name)
        cls.key = cls.dir / "key.pem"
        subprocess.run(
            ["openssl", "genpkey", "-algorithm", "ed25519", "-out", cls.key],
            check=True,
            capture_output=True,
        )
        cls.valid = cls.certificate("valid", days=1000)
        cls.year = cls.certificate("within-a-year", days=300)
        cls.soon = cls.certificate("soon", days=30)
        cls.expired = cls.certificate("expired", days=-1)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    @classmethod
    def certificate(cls, name, days):
        """A self-signed certificate; "openssl ca" allows an end date in the past."""
        csr = cls.dir / f"{name}.csr"
        crt = cls.dir / f"{name}.pem"
        config = cls.dir / f"{name}.cnf"
        (cls.dir / f"{name}.db").write_text("")
        config.write_text(
            "[ca]\ndefault_ca=d\n[d]\n"
            f"database={cls.dir}/{name}.db\nnew_certs_dir={cls.dir}\n"
            "default_md=default\npolicy=p\nrand_serial=yes\n[p]\ncommonName=supplied\n"
        )
        subprocess.run(
            ["openssl", "req", "-new", "-key", cls.key, "-subj", f"/CN={name}"]
            + ["-out", csr],
            check=True,
            capture_output=True,
        )
        end = subprocess.run(
            ["date", "-u", "-d", f"{days} days 1 hour", "+%Y%m%d%H%M%SZ"],
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
        subprocess.run(
            ["openssl", "ca", "-batch", "-selfsign", "-notext", "-config", config]
            + ["-keyfile", cls.key, "-in", csr, "-out", crt]
            + ["-startdate", "20200101000000Z", "-enddate", end],
            check=True,
            capture_output=True,
        )
        return str(crt)

    def run_check(self, *args):
        result = subprocess.run(
            [sys.executable, str(PLUGIN), *args], capture_output=True, text=True
        )
        return result.returncode, result.stdout

    def test_valid(self):
        code, out = self.run_check("--file", self.valid)
        self.assertEqual(code, 0, out)
        self.assertIn("valid ends", out)

    def test_expiring_within_the_warning_time(self):
        code, out = self.run_check("--file", self.year)
        self.assertEqual(code, 1, out)

    def test_expiring_within_the_critical_time(self):
        code, out = self.run_check("--file", self.soon)
        self.assertEqual(code, 2, out)

    def test_expired(self):
        code, out = self.run_check("--file", self.expired)
        self.assertEqual(code, 2, out)
        self.assertIn("expired on", out)

    def test_the_worst_certificate_of_a_bundle_counts(self):
        bundle = self.dir / "bundle.pem"
        bundle.write_text(
            pathlib.Path(self.valid).read_text() + pathlib.Path(self.soon).read_text()
        )
        code, out = self.run_check("--file", str(bundle))
        self.assertEqual(code, 2, out)
        self.assertIn("soon ends", out)

    def test_missing_file(self):
        code, out = self.run_check("--file", str(self.dir / "none.pem"))
        self.assertEqual(code, 2, out)

    def test_dangling_link(self):
        link = self.dir / "link.pem"
        os.symlink(self.dir / "gone.pem", link)
        for option in ("--file", "--optional"):
            code, out = self.run_check("--file", self.valid, option, str(link))
            self.assertEqual(code, 2, out)

    def test_absent_optional_file_is_skipped(self):
        code, out = self.run_check(
            "--file", self.valid, "--optional", str(self.dir / "none.pem")
        )
        self.assertEqual(code, 0, out)

    def test_file_without_certificate(self):
        empty = self.dir / "empty.pem"
        empty.write_text("")
        code, out = self.run_check("--file", str(empty))
        self.assertEqual(code, 2, out)

    def test_no_file_argument_is_unknown(self):
        code, out = self.run_check()
        self.assertEqual(code, 3, out)


if __name__ == "__main__":
    unittest.main()
