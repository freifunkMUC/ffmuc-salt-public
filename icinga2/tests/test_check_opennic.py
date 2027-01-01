"""How check_opennic judges the OpenNIC resolver: trust anchor, validation and reachability."""

import importlib.machinery
import importlib.util
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
loader = importlib.machinery.SourceFileLoader(
    "check_opennic", str(ROOT / "icinga2" / "plugins" / "check_opennic")
)
check = importlib.util.module_from_spec(
    importlib.util.spec_from_loader("check_opennic", loader)
)
loader.exec_module(check)

OLD, NEW = (1, "A" * 64), (2, "B" * 64)


class Judge(unittest.TestCase):
    def code(self, keys, *states):
        names = {f"n{i}": s for i, s in enumerate(states)}
        return check.judge(OLD, keys, names)[0]

    def test_ok(self):
        self.assertEqual(self.code({OLD: b""}, "validated", "validated"), check.OK)

    def test_trust_anchor(self):
        # the expected key is gone, even while cached answers still validate
        self.assertEqual(self.code({NEW: b""}, "validated"), check.CRITICAL)
        # a new key next to it: time to update
        self.assertEqual(self.code({OLD: b"", NEW: b""}, "validated"), check.WARNING)

    def test_validation(self):
        self.assertEqual(self.code({OLD: b""}, "bogus", "bogus"), check.CRITICAL)
        self.assertEqual(self.code({OLD: b""}, "unvalidated"), check.CRITICAL)
        self.assertEqual(self.code({OLD: b""}, "validated", "bogus"), check.WARNING)
        # OpenNIC itself down: nothing for us to fix at night
        self.assertEqual(self.code(None, "failed", "failed"), check.WARNING)
        self.assertEqual(self.code(None, "validated"), check.WARNING)


class Config(unittest.TestCase):
    def test_reads_the_recursor_config(self):
        tag, digest = check.trust_anchor(
            ROOT / "pdns-recursor" / "recursor-opennic.yml"
        )
        self.assertEqual((tag, len(digest)), (60820, 64))


if __name__ == "__main__":
    unittest.main()
