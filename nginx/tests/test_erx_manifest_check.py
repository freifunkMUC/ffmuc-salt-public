"""Tests for nginx/erx-manifest-check.py. Synthetic manifests only."""

import importlib.util
import os
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location(
    "check", os.path.join(os.path.dirname(HERE), "erx-manifest-check.py")
)
check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check)

C7 = "tp-link-archer-c7-v5"
REGULAR = {
    "ubiquiti-edgerouter-x": ("2026.1", "h1", "erx.bin"),
    "ubiquiti-edgerouter-x-sfp": ("2026.1", "h2", "sfp.bin"),
    C7: ("2026.1", "h3", "c7.bin"),
}
STAGE1 = {
    "ubiquiti-edgerouter-x": ("2025.9", "s1", "erx.bin"),
    "ubiquiti-edgerouter-x-sfp": ("2025.9", "s2", "sfp.bin"),
}


class CheckTest(unittest.TestCase):
    def test_erx_only_ok(self):
        self.assertEqual(check.check(STAGE1, REGULAR), [])
        self.assertEqual(check.check(STAGE1), [])

    def test_other_model_rejected(self):
        stage1 = {**STAGE1, C7: ("1", "x", "y")}
        self.assertEqual(check.check(stage1, REGULAR), [C7 + ": not an ER-X model"])

    def test_stage1_line_missing_or_regular(self):
        self.assertEqual(len(check.check({}, REGULAR)), 2)
        self.assertEqual(len(check.check(REGULAR, REGULAR)), 3)

    def test_aliases_allowed(self):
        stage1 = {
            **STAGE1,
            "ubnt-erx": ("2025.9", "s1", "1", "erx.bin"),
            "ubnt-erx-sfp": ("2025.9", "s2", "1", "sfp.bin"),
        }
        self.assertEqual(check.check(stage1, REGULAR), [])

    def test_primary_names_required(self):
        stage1 = {
            "ubnt-erx": ("2025.9", "s1", "erx.bin"),
            "ubnt-erx-sfp": ("2025.9", "s2", "sfp.bin"),
        }
        self.assertEqual(len(check.check(stage1)), 2)

    def test_parse_five_fields_like_package_6(self):
        # shape of firmware-erx-stage1 output: header, model version sha256 size file for all four names
        text = "BRANCH=stable\nDATE=2026-12-01 00:00:00+00:00\nPRIORITY=3\n\n"
        for model in (
            "ubiquiti-edgerouter-x",
            "ubiquiti-edgerouter-x-sfp",
            "ubnt-erx",
            "ubnt-erx-sfp",
        ):
            text += (
                "%s 2025.12.4-erx-migrate %s 7000000 gluon-ffmuc-%s-sysupgrade.bin\n"
                % (model, "ab" * 32, model)
            )
        text += "---\nsig\n"
        with tempfile.NamedTemporaryFile("w", suffix=".manifest") as f:
            f.write(text)
            f.flush()
            parsed = check.lines(f.name)
        self.assertEqual(len(parsed), 4)
        self.assertEqual(check.check(parsed), [])

    def test_parse(self):
        with tempfile.NamedTemporaryFile("w", suffix=".manifest") as f:
            f.write("BRANCH=stable\nDATE=x\n\nm 1 h file\n---\nsig\n")
            f.flush()
            self.assertEqual(check.lines(f.name), {"m": ("1", "h", "file")})

    def test_duplicate_model_and_missing_separator(self):
        for text in (
            "BRANCH=stable\n\nm 1 h file\nm 2 h file\n---\n",
            "BRANCH=stable\n\nm 1 h file\n",
        ):
            with tempfile.NamedTemporaryFile("w", suffix=".manifest") as f:
                f.write(text)
                f.flush()
                with self.assertRaises(ValueError):
                    check.lines(f.name)


if __name__ == "__main__":
    unittest.main()
