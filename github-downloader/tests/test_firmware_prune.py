#!/usr/bin/env python3
"""Retention of firmware-downloader on a rebuilt copy of the mirror's link layout."""

import os
from pathlib import Path
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "firmware-downloader"

# (directory, has a manifest)
OLD = ["v2026.1.1", "v2026.2.1"]
NEW = ["v2026.3.1", "v2026.4.1"]


class PruneTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.www = Path(tmp.name)
        self.root = self.www / "firmware"
        for name in OLD + NEW + ["v2022.5.8", "v2024.11.1_v2022.5.8"]:
            self.release(name)
        for branch in ("stable", "testing", "experimental"):
            self.link(f"gluon-a/{branch}", "../v2026.4.1")
            self.link(branch, f"./gluon-a/{branch}")

    def release(self, name, manifest=True):
        (self.root / name / "sysupgrade").mkdir(parents=True)
        (self.root / name / "sysupgrade" / "image.bin").write_text(name)
        if manifest:
            (self.root / name / "sysupgrade" / "stable.manifest").write_text(name)

    def link(self, path, target, base=None):
        link = (base or self.root) / path
        link.parent.mkdir(parents=True, exist_ok=True)
        link.symlink_to(target)

    def prune(self, *args):
        env = dict(
            os.environ,
            FIRMWARE_ROOT=str(self.root),
            KEEP="2",
            FIRMWARE_LOCK=str(self.www / "lock"),
        )
        return subprocess.run(
            ["bash", str(SCRIPT), "prune", *args],
            env=env,
            capture_output=True,
            text=True,
            timeout=60,
        )

    def left(self):
        return sorted(p.name for p in self.root.glob("v*"))

    def assert_refused(self, message):
        before = self.left()
        result = self.prune("--delete")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(message, result.stderr)
        self.assertEqual(self.left(), before)

    def test_without_switch_nothing_is_removed(self):
        before = self.left()
        result = self.prune()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.left(), before)
        for name in OLD:
            self.assertIn(f"Would remove {self.root}/{name}\n", result.stdout)

    def test_environment_does_not_enable_deletion(self):
        os.environ["DRY_RUN"] = ""
        self.addCleanup(os.environ.pop, "DRY_RUN")
        before = self.left()
        self.prune()
        self.assertEqual(self.left(), before)

    def test_unknown_argument(self):
        before = self.left()
        self.assertEqual(self.prune("--yes").returncode, 1)
        self.assertEqual(self.left(), before)

    def test_delete(self):
        result = self.prune("--delete")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            self.left(), sorted(NEW + ["v2022.5.8", "v2024.11.1_v2022.5.8"])
        )
        for branch in ("stable", "testing", "experimental"):
            self.assertTrue(
                (self.root / branch / "sysupgrade" / "stable.manifest").is_file()
            )

    def assert_kept(self, name):
        result = self.prune("--delete")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(name, self.left())

    def test_link_to_single_file(self):
        self.link("archive/old.bin", "../v2026.1.1/sysupgrade/image.bin")
        self.assert_kept("v2026.1.1")

    def test_link_in_hidden_directory(self):
        self.link(".selector/old", "../v2026.1.1")
        self.assert_kept("v2026.1.1")

    def test_absolute_link_from_another_web_root(self):
        self.link("map/fw", str(self.root / "v2026.1.1"), base=self.www)
        self.assert_kept("v2026.1.1")

    def test_chain_through_an_old_release(self):
        (self.root / "v2026.1.1" / "hop").symlink_to("../v2026.4.1")
        self.link("parker", "v2026.1.1/hop")
        self.assert_kept("v2026.1.1")

    def test_chain_through_a_linked_directory(self):
        self.link("next/release", "../v2026.2.1")
        self.link("alias", "next")
        self.link("parker", "alias/release/sysupgrade")
        self.assert_kept("v2026.2.1")

    def test_link_within_a_release_does_not_keep_it(self):
        (self.root / "v2026.1.1" / "stable").symlink_to("./")
        self.assertEqual(self.prune("--delete").returncode, 0)
        self.assertNotIn("v2026.1.1", self.left())

    def test_broken_link(self):
        self.link("modules/x", "../v2018.1/modules/x")
        self.assert_refused("broken link")

    def test_broken_link_from_another_web_root(self):
        self.link("map/fw", "../firmware/v2000.1.1", base=self.www)
        self.assert_refused("broken link")

    def test_unrelated_broken_link_elsewhere(self):
        self.link("map/data", "../nowhere", base=self.www)
        self.assertEqual(self.prune("--delete").returncode, 0)
        self.assertNotIn("v2026.1.1", self.left())

    def test_link_leaving_the_tree(self):
        (self.www / "outside").mkdir()
        (self.root / "v2026.1.1" / "out").symlink_to(self.www / "outside")
        self.assert_refused("link leaving the tree")
        self.assertTrue((self.www / "outside").is_dir())

    def test_link_loop(self):
        self.link("a", "b")
        self.link("b", "a")
        self.assert_refused("link loop")

    def test_dangling_stable(self):
        (self.root / "gluon-a" / "stable").unlink()
        self.assert_refused("missing or dangling")

    def test_delete_does_not_follow_links(self):
        (self.root / "v2026.1.1" / "keep").symlink_to("../v2026.4.1")
        self.assertEqual(self.prune("--delete").returncode, 0)
        self.assertTrue(
            (self.root / "v2026.4.1" / "sysupgrade" / "image.bin").is_file()
        )

    def test_keep_file_and_no_manifest(self):
        (self.root / "v2026.1.1" / ".keep").touch()
        self.release("v2025.0.0", manifest=False)
        self.assertEqual(self.prune("--delete").returncode, 0)
        self.assertIn("v2026.1.1", self.left())
        self.assertIn("v2025.0.0", self.left())


if __name__ == "__main__":
    unittest.main()
