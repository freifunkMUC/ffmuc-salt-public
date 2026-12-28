#!/usr/bin/env python3
"""Retention of firmware-downloader when something goes wrong, on a tree with the mirror's kinds of links."""

import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "firmware-downloader"

LINKED = {
    "gluon-old/{branch}": "../v2022.5.8",
    "gluon-older/{branch}": "../v2024.11.1_v2022.5.8",
    "gluon-classic/{branch}": "../v2026.3.1_v2024.11.4",
    "gluon-parker/{branch}": "../v2026.3.1-parker16",
    "gluon-main/{branch}": "../v2026.3.1-main8",
}
# release, has a manifest
RELEASES = {
    "v2022.5.8": True,
    "v2024.11.1_v2022.5.8": True,
    "v2024.11.4": True,
    "v2025.0.0": False,
    "v2025.12.x-upgrade-tests": True,
    "v2026.1.1": True,
    "v2026.1.1_v2024.11.4": True,
    "v2026.2.1": True,
    "v2026.2.1_v2024.11.4": True,
    "v2026.3.1": True,
    "v2026.3.1_v2024.11.4": True,
    "v2026.3.1-main6": True,
    "v2026.3.1-main7": True,
    "v2026.3.1-main8": True,
    "v2026.3.1-parker14": True,
    "v2026.3.1-parker15": True,
    "v2026.3.1-parker16": True,
    "v2026.3.1-parker17": True,
    "v2026.3.1-parker-next3": True,
}
# neither linked, pinned, half of a kept merge nor among the newest two of their kind; oldest first
OLD = ["v2026.1.1", "v2026.1.1_v2024.11.4", "v2026.3.1-main6", "v2026.3.1-parker14"]


class Mirror(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.www = Path(tmp.name) / "www"
        self.root = self.www / "firmware"
        self.bin = Path(tmp.name) / "bin"
        self.bin.mkdir()
        for name, manifest in RELEASES.items():
            (self.root / name / "sysupgrade").mkdir(parents=True)
            (self.root / name / "packages").mkdir()
            (self.root / name / "sysupgrade" / "image.bin").write_text(name)
            if manifest:
                (self.root / name / "sysupgrade" / "stable.manifest").write_text(name)
        for branch in ("stable", "testing", "experimental"):
            for path, target in LINKED.items():
                self.link(path.format(branch=branch), target)
            self.link(branch, f"./gluon-classic/{branch}")
        self.link("parker", "v2026.3.1-parker15")
        self.link("parker-next", "v2026.3.1-parker-next3")
        # a link to itself, links between pictures in a hidden directory, an empty directory nodes are sent to
        self.link("v2026.2.1/stable", "./")
        (self.root / ".selector").mkdir()
        (self.root / ".selector" / "a.jpg").touch()
        self.link(".selector/b.jpg", "a.jpg")
        self.link("index.html", ".selector/a.jpg")
        (self.root / "gluon-next").mkdir()

    def link(self, path, target, base=None):
        link = (base or self.root) / path
        link.parent.mkdir(parents=True, exist_ok=True)
        link.symlink_to(target)

    def shim(self, name, body):
        """A command that runs instead of the real one, which it finds as $REAL."""
        path = self.bin / name
        path.write_text(f"#!/bin/bash\nREAL={shutil.which(name)}\n{body}\n")
        path.chmod(0o755)

    def prune(self, *args, **env):
        env = {
            **os.environ,
            "FIRMWARE_ROOT": str(self.root),
            "FIRMWARE_LOCK": str(self.www / "lock"),
            "PATH": f"{self.bin}:{os.environ['PATH']}",
            **env,
        }
        return subprocess.run(
            ["bash", str(SCRIPT), "prune", *args],
            env=env,
            capture_output=True,
            text=True,
            timeout=60,
        )

    def left(self):
        return sorted(p.name for p in self.root.iterdir() if p.name.startswith("v"))

    def hidden(self):
        return sorted(p.name for p in self.root.glob(".pruning-*"))

    def assert_refused(self, message, **env):
        result = self.prune("--delete", **env)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(message, result.stderr)
        self.assertEqual(self.left(), sorted(RELEASES))
        return result

    def assert_dangling(self, count=0):
        links = [p for p in self.www.rglob("*") if p.is_symlink() and not p.exists()]
        self.assertEqual(len(links), count, links)


class Selection(Mirror):
    def test_report_and_delete_agree(self):
        report = self.prune()
        self.assertEqual(report.returncode, 0, report.stderr)
        self.assertEqual(self.left(), sorted(RELEASES))
        named = [
            line.rsplit("/", 1)[1]
            for line in report.stdout.splitlines()
            if line.startswith("Would remove ")
        ]
        self.assertEqual(named, OLD)
        result = self.prune("--delete")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.left(), sorted(set(RELEASES) - set(OLD)))
        self.assertEqual(self.hidden(), [])
        self.assert_dangling()

    def test_second_run_removes_nothing(self):
        self.prune("--delete")
        before = self.left()
        result = self.prune("--delete")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("Removing", result.stdout)
        self.assertEqual(self.left(), before)

    def test_moving_a_link_frees_the_old_target_and_its_halves(self):
        for branch in ("stable", "testing", "experimental"):
            (self.root / "gluon-old" / branch).unlink()
            self.link(f"gluon-old/{branch}", "../v2026.3.1-parker16")
            (self.root / "gluon-classic" / branch).unlink()
            self.link(f"gluon-classic/{branch}", "../v2026.2.1_v2024.11.4")
        self.assertEqual(self.prune("--delete").returncode, 0)
        # pinned although no link is left, and the merge that lost its links is still one of the newest two
        self.assertIn("v2022.5.8", self.left())
        self.assertIn("v2026.3.1_v2024.11.4", self.left())
        self.assert_dangling()


class Failures(Mirror):
    def test_release_list_fails(self):
        self.shim("sort", "exit 1")
        self.assert_refused("could not be listed")

    def test_release_list_is_cut_off(self):
        self.shim("sort", '"$REAL" "$@" | head -z -n 3; exit 1')
        self.assert_refused("could not be listed")

    def test_link_search_fails_half_way(self):
        self.shim(
            "find",
            'if [[ " $* " == *" -type l "* ]]; then "$REAL" "$@" | head -z -n 2; exit 1; fi\nexec "$REAL" "$@"',
        )
        self.assert_refused("could not be listed")

    def test_link_search_is_killed(self):
        self.shim(
            "find",
            'if [[ " $* " == *" -type l "* ]]; then kill -9 $$; fi\nexec "$REAL" "$@"',
        )
        self.assert_refused("could not be listed")

    def test_link_name_ending_in_a_blank(self):
        self.link("old ", "v2026.1.1")
        self.link("map/fw ", "../firmware/v2026.3.1-main6", base=self.www)
        result = self.prune("--delete")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("v2026.1.1", self.left())
        self.assertIn("v2026.3.1-main6", self.left())
        self.assert_dangling()

    def test_link_name_with_a_line_break(self):
        self.link("two\nlines", "v2026.1.1")
        self.assert_refused("line break")

    def test_link_target_with_a_line_break(self):
        self.link("odd", "x\n/../v2026.1.1")
        self.assert_refused("Check by hand")

    def test_names_with_blanks_and_wildcards(self):
        self.link("a b/c *", "../v2026.1.1/sysupgrade/image.bin")
        (self.root / "v2026.1.1" / "sysupgrade" / "with blank $(x) *").touch()
        result = self.prune("--delete")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("v2026.1.1", self.left())
        self.assertNotIn("v2026.3.1-main6", self.left())

    def test_link_appears_during_the_run(self):
        # while the first release is removed somebody links the next one
        self.shim(
            "rm",
            f'[[ -L "{self.root}/late" ]] || ln -s {OLD[1]} "{self.root}/late"\nexec "$REAL" "$@"',
        )
        result = self.prune("--delete")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn(OLD[0], self.left())
        self.assertIn(OLD[1], self.left())
        self.assertIn("needed by now", result.stdout)
        self.assert_dangling()

    def test_link_breaks_during_the_run(self):
        self.shim(
            "rm",
            f'[[ -L "{self.root}/late" ]] || ln -s gone "{self.root}/late"\nexec "$REAL" "$@"',
        )
        result = self.prune("--delete")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("links changed during the run", result.stderr)
        self.assertEqual(self.left(), sorted(set(RELEASES) - {OLD[0]}))

    def test_release_is_out_of_sight_before_it_is_removed(self):
        self.shim("rm", f'echo "$@" >>"{self.www}/rm.log"\nexec "$REAL" "$@"')
        self.assertEqual(self.prune("--delete").returncode, 0)
        calls = (self.www / "rm.log").read_text().splitlines()
        self.assertEqual(len(calls), len(OLD))
        for call in calls:
            self.assertIn("/.pruning-v", call)

    def test_interrupted_run_is_finished(self):
        # the removal dies in the first release
        self.shim("rm", "kill -9 $PPID; sleep 2")
        result = self.prune("--delete")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.hidden(), [f".pruning-{OLD[0]}"])
        self.assertEqual(self.left(), sorted(set(RELEASES) - {OLD[0]}))
        self.assert_dangling()
        (self.bin / "rm").unlink()
        report = self.prune()
        self.assertIn(
            f"Would finish the removal of {self.root}/.pruning-{OLD[0]}", report.stdout
        )
        self.assertEqual(self.hidden(), [f".pruning-{OLD[0]}"])
        result = self.prune("--delete")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.hidden(), [])
        self.assertEqual(self.left(), sorted(set(RELEASES) - set(OLD)))

    def test_links_in_a_half_removed_release_do_not_block(self):
        aside = self.root / ".pruning-v2020.1.1"
        aside.mkdir()
        (aside / "dead").symlink_to("removed-already")
        result = self.prune("--delete")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.hidden(), [])

    def test_more_than_the_limit(self):
        result = self.assert_refused("more than MAX_REMOVE=3", MAX_REMOVE="3")
        for name in OLD:
            self.assertIn(f"Would remove {self.root}/{name}\n", result.stderr)

    def test_within_the_limit(self):
        result = self.prune("--delete", MAX_REMOVE="4")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.left(), sorted(set(RELEASES) - set(OLD)))

    def test_limit_is_not_a_number(self):
        self.assert_refused("MAX_REMOVE must be a number", MAX_REMOVE="all")

    def test_keep_is_not_a_number(self):
        for value in ("0", "-1", "two", " "):
            self.assert_refused("KEEP must be a positive number", KEEP=value)

    def test_root_is_missing(self):
        result = self.prune("--delete", FIRMWARE_ROOT=str(self.www / "nowhere"))
        self.assertEqual(result.returncode, 1)
        self.assertEqual(self.left(), sorted(RELEASES))

    def test_root_is_empty(self):
        # a mirror whose file system is not mounted
        empty = self.www / "empty"
        empty.mkdir()
        result = self.prune("--delete", FIRMWARE_ROOT=str(empty))
        self.assertEqual(result.returncode, 1)
        self.assertIn("missing or dangling", result.stderr)

    def test_releases_are_gone_but_links_are_there(self):
        for name in RELEASES:
            shutil.rmtree(self.root / name)
        result = self.prune("--delete")
        self.assertEqual(result.returncode, 1)

    def test_second_run_waits_for_the_first(self):
        import fcntl

        with open(self.www / "lock", "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            with self.assertRaises(subprocess.TimeoutExpired):
                subprocess.run(
                    ["bash", str(SCRIPT), "prune", "--delete"],
                    env=dict(
                        os.environ,
                        FIRMWARE_ROOT=str(self.root),
                        FIRMWARE_LOCK=str(self.www / "lock"),
                    ),
                    capture_output=True,
                    timeout=2,
                )
            self.assertEqual(self.left(), sorted(RELEASES))

    def test_half_download_is_ignored(self):
        partial = self.root / ".partial-v2026.9.9"
        (partial / "sysupgrade").mkdir(parents=True)
        (partial / "dead").symlink_to("not-yet-there")
        result = self.prune("--delete")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(partial.is_dir())


class Grace(Mirror):
    def age(self, name, days):
        mark = self.root / name / ".unneeded"
        then = mark.stat().st_mtime - days * 86400
        os.utime(mark, (then, then))

    def test_first_run_only_marks(self):
        result = self.prune("--delete", GRACE_DAYS="6")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.left(), sorted(RELEASES))
        for name in OLD:
            self.assertTrue((self.root / name / ".unneeded").is_file())
            self.assertIn(f"Keeping {self.root}/{name} for now", result.stdout)
        marks = sorted(p.parent.name for p in self.root.glob("v*/.unneeded"))
        self.assertEqual(marks, sorted(OLD))

    def test_removed_once_the_time_is_over(self):
        self.prune("--delete", GRACE_DAYS="6")
        for name in OLD[:2]:
            self.age(name, 7)
        self.age(OLD[2], 5)
        result = self.prune("--delete", GRACE_DAYS="6")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.left(), sorted(set(RELEASES) - set(OLD[:2])))

    def test_needed_again_starts_anew(self):
        self.prune("--delete", GRACE_DAYS="6")
        self.age(OLD[0], 30)
        self.link("back", OLD[0])
        self.prune("--delete", GRACE_DAYS="6")
        self.assertFalse((self.root / OLD[0] / ".unneeded").exists())
        (self.root / "back").unlink()
        self.prune("--delete", GRACE_DAYS="6")
        self.assertIn(OLD[0], self.left())

    def test_report_writes_no_mark_and_shows_the_date(self):
        self.prune()
        self.assertEqual(list(self.root.glob("v*/.unneeded")), [])
        self.prune("--delete", GRACE_DAYS="6")
        self.assertIn("(not needed since 2", self.prune().stdout)

    def test_limit_counts_what_is_due(self):
        self.prune("--delete", GRACE_DAYS="6")
        for name in OLD[:2]:
            self.age(name, 7)
        result = self.prune("--delete", GRACE_DAYS="6", MAX_REMOVE="2")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.left(), sorted(set(RELEASES) - set(OLD[:2])))

    def test_without_grace_removed_at_once(self):
        result = self.prune("--delete", GRACE_DAYS="0")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.left(), sorted(set(RELEASES) - set(OLD)))

    def test_grace_is_not_a_number(self):
        self.assert_refused("GRACE_DAYS must be a number", GRACE_DAYS="week")

    def test_mark_cannot_be_written(self):
        # read-only tree: nothing is marked, nothing removed, the run fails
        self.shim("touch", "exit 1")
        result = self.prune("--delete", GRACE_DAYS="6")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.left(), sorted(RELEASES))


if __name__ == "__main__":
    unittest.main()
