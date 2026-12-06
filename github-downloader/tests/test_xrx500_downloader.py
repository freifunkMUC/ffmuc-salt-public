#!/usr/bin/env python3
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
import zipfile

SCRIPT = Path(__file__).resolve().parents[1] / "xrx500-downloader"
SHA = "a" * 40
REVISION = "r123-aaaaaaaaaa"

MOCK_CURL = r"""#!/usr/bin/env python3
import json
import os
from pathlib import Path
import shutil
import sys

args = sys.argv[1:]
out = Path(args[args.index("--output") + 1])
url = args[-1]
root = Path(os.environ["MOCK_ROOT"])
case = os.environ.get("MOCK_CASE", "")
sha = "a" * 40
revision = "r123-aaaaaaaaaa"
if url.endswith("/releases/tags/xrx500-latest"):
    data = {"assets": [{"name": "latest.json", "id": 99}]}
elif url.endswith("/releases/assets/99"):
    count = root / "latest-count"
    n = int(count.read_text()) + 1 if count.exists() else 1
    count.write_text(str(n))
    data = {"run_id": 123, "ci_sha": sha, "revision": revision}
    if case == "changed-promotion" and n > 1:
        data["run_id"] = 124
elif url.endswith("/git/ref/heads/intel-mips-xrx500-ci"):
    data = {"object": {"sha": "b" * 40 if case == "wrong-branch" else sha}}
elif url.endswith("/actions/runs/123"):
    data = {"path": ".github/workflows/xrx500.yml", "conclusion": "success",
            "status": "completed", "event": "workflow_dispatch",
            "head_repository": {"full_name": "grische/openwrt"},
            "head_branch": "intel-mips-xrx500-ci-next",
            "head_sha": "b" * 40 if case == "wrong-run-sha" else sha,
            "html_url": "https://github.com/grische/openwrt/actions/runs/123"}
    if case == "failed-run":
        data["conclusion"] = "failure"
    if case == "running-run":
        data["status"] = "in_progress"
    if case == "wrong-event":
        data["event"] = "push"
    if case == "wrong-repository":
        data["head_repository"]["full_name"] = "other/openwrt"
elif "/actions/runs/123/artifacts?" in url:
    data = {"total_count": 2, "artifacts": [
        {"id": 1, "size_in_bytes": 100, "expired": False,
         "name": "openwrt-" + revision + "-intel-mips-xrx500-targets"},
        {"id": 2, "size_in_bytes": 100, "expired": False,
         "name": "openwrt-" + revision + "-intel-mips-xrx500-packages"}]}
elif "/actions/artifacts/" in url:
    kind = "targets" if "/1/" in url else "packages"
    shutil.copyfile(root / (kind + ".zip"), out)
    print("200", end="")
    sys.exit(0)
else:
    print("unexpected URL: " + url, file=sys.stderr)
    sys.exit(1)
out.write_text(json.dumps(data))
print("200", end="")
"""


class DownloaderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        bindir = self.root / "bin"
        bindir.mkdir()
        curl = bindir / "curl"
        curl.write_text(MOCK_CURL)
        curl.chmod(0o755)
        for kind, path in (
            ("targets", "targets/intel-mips/xrx500/packages/packages.adb"),
            ("packages", "packages/mips_24kc/base/packages.adb"),
        ):
            with zipfile.ZipFile(self.root / f"{kind}.zip", "w") as archive:
                archive.writestr(path, "index")
        self.dest = self.root / "xrx500"
        self.env = dict(
            os.environ,
            PATH=f"{bindir}:{os.environ['PATH']}",
            GITHUB_TOKEN="test-token",
            MOCK_ROOT=str(self.root),
        )

    def run_downloader(self, run="latest", case=""):
        env = dict(self.env, MOCK_CASE=case)
        return subprocess.run(
            ["bash", str(SCRIPT), run, str(self.dest)],
            env=env,
            text=True,
            capture_output=True,
        )

    def test_promoted_build_is_installed(self):
        result = self.run_downloader()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(self.dest.is_symlink())
        self.assertIn(
            f"revision={REVISION}", (self.dest / ".installed-run").read_text()
        )

    def test_unpromoted_explicit_run_is_rejected(self):
        result = self.run_downloader("124")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("not the currently promoted run", result.stderr)
        self.assertFalse(self.dest.exists())

    def test_failed_or_mismatched_run_is_rejected(self):
        for case in (
            "failed-run",
            "running-run",
            "wrong-event",
            "wrong-repository",
            "wrong-run-sha",
            "wrong-branch",
        ):
            with self.subTest(case=case):
                result = self.run_downloader(case=case)
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(self.dest.exists())

    def test_changed_promotion_keeps_existing_deployment(self):
        first = self.run_downloader()
        self.assertEqual(first.returncode, 0, first.stderr)
        original = self.dest.resolve()
        (self.dest / ".installed-run").unlink()
        (self.root / "latest-count").unlink()
        result = self.run_downloader(case="changed-promotion")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("promoted build changed", result.stderr)
        self.assertEqual(self.dest.resolve(), original)
        self.assertTrue(
            (self.dest / "targets/intel-mips/xrx500/packages/packages.adb").is_file()
        )


if __name__ == "__main__":
    unittest.main()
