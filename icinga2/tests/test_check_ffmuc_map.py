"""How check_ffmuc_map judges age, node count, sources and a drop."""

import importlib.machinery
import importlib.util
import json
import pathlib
import tempfile
import time
import unittest

PLUGIN = pathlib.Path(__file__).resolve().parents[1] / "plugins" / "check_ffmuc_map"
loader = importlib.machinery.SourceFileLoader("check_ffmuc_map", str(PLUGIN))
check = importlib.util.module_from_spec(
    importlib.util.spec_from_loader("check_ffmuc_map", loader)
)
loader.exec_module(check)

NOW = 1_800_000_000


class Map(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = pathlib.Path(tmp.name)

    def judge(self, online, age=30, now=NOW, offline=0, args=()):
        stamp = time.strftime("%Y-%m-%dT%H:%M:%S+0000", time.gmtime(now - age))
        nodes = [{"domain": d, "is_online": True} for d in online]
        nodes += [{"domain": "x", "is_online": False}] * offline
        path = self.dir / "meshviewer.json"
        path.write_text(json.dumps({"timestamp": stamp, "nodes": nodes}))
        return check.judge(check.parse_args(["--file", str(path), *args]), now)

    def test_age(self):
        for age, code in ((30, check.OK), (400, check.WARNING), (3600, check.CRITICAL)):
            with self.subTest(age=age):
                self.assertEqual(self.judge(["a"], age=age)[0], code)

    def test_minimum(self):
        args = ("--min-warning", "10", "--min-critical", "5")
        for count, code in ((10, check.OK), (7, check.WARNING), (4, check.CRITICAL)):
            with self.subTest(count=count):
                self.assertEqual(self.judge(["a"] * count, args=args)[0], code)

    def test_missing_source(self):
        args = (
            "--source",
            "mesh=2=^ffmuc_(?!.*fallback)",
            "--source",
            "parker=1=^ffmuc$",
        )
        self.assertEqual(
            self.judge(["ffmuc_a", "ffmuc_b", "ffmuc"], args=args)[0], check.OK
        )
        code, text, _ = self.judge(
            ["ffmuc", "ffmuc_unifi_respondd_fallback", None], args=args
        )
        self.assertEqual(code, check.CRITICAL)
        self.assertIn("source mesh: 0 online", text)

    def test_drop_against_history(self):
        args = ("--state", str(self.dir / "state"))
        for step, (count, code) in enumerate(
            ((100, check.OK), (95, check.OK), (85, check.WARNING), (70, check.CRITICAL))
        ):
            with self.subTest(count=count):
                got = self.judge(["a"] * count, now=NOW + 120 * step, args=args)
                self.assertEqual(got[0], code)
        # outside the window the old peak is forgotten
        self.assertEqual(
            self.judge(["a"] * 70, now=NOW + 30000, args=args)[0], check.OK
        )

    def test_stale_data_keeps_the_history(self):
        state = self.dir / "state"
        self.judge(["a"] * 100, args=("--state", str(state)))
        before = state.read_text()
        self.judge(["a"], age=3600, args=("--state", str(state)))
        self.assertEqual(state.read_text(), before)

    def test_unreadable(self):
        for content in ("", "[]", '{"timestamp": "x", "nodes": []}', '{"nodes": []}'):
            with self.subTest(content=content):
                path = self.dir / "bad.json"
                path.write_text(content)
                args = check.parse_args(["--file", str(path)])
                self.assertEqual(check.judge(args, NOW)[0], check.CRITICAL)


if __name__ == "__main__":
    unittest.main()
