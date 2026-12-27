#!/usr/bin/env python3
import base64
import datetime
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

SCRIPT = Path(__file__).resolve().parents[1] / "web-fetch"
BASE = "https://github.com/example/site/releases/download/web-build/"

MOCK_CURL = r"""#!/usr/bin/env python3
import os
from pathlib import Path
import shutil
import sys

args = sys.argv[1:]
if args[-1] == "https://api.github.com/repositories/42":
    Path(args[args.index("--output") + 1]).write_text('{"full_name": "%s"}' % os.environ["MOCK_NAME"])
    sys.exit(0)
src = Path(os.environ["MOCK_RELEASE"]) / args[-1].removeprefix(os.environ["MOCK_BASE"])
with open(os.environ["MOCK_LOG"], "a") as log:
    log.write(src.name + "\n")
if not src.is_file():
    sys.exit(22)
shutil.copy(src, args[args.index("--output") + 1])
"""

# Accepts the archive if the bundle holds the identity that the script asks for.
MOCK_COSIGN = r"""#!/usr/bin/env python3
import json
from pathlib import Path
import sys

args = sys.argv[1:]
bundle = json.loads(Path(args[args.index("--bundle") + 1]).read_text())
ok = (
    args[0] == "verify-blob-attestation"
    and "--new-bundle-format" in args
    and args[args.index("--type") + 1] == "slsaprovenance1"
    and args[args.index("--certificate-oidc-issuer") + 1] == "https://token.actions.githubusercontent.com"
    and args[args.index("--certificate-identity") + 1] == bundle["identity"]
    and Path(args[-1]).is_file()
)
sys.exit(0 if ok else 1)
"""


def certificate(hour):
    """Self-signed certificate that starts at the given hour of a day."""
    start = datetime.datetime(2026, 1, 1, hour, tzinfo=datetime.timezone.utc)
    key = ec.generate_private_key(ec.SECP256R1())
    cert = (
        x509.CertificateBuilder()
        .subject_name(x509.Name([]))
        .issuer_name(x509.Name([]))
        .public_key(key.public_key())
        .serial_number(1)
        .not_valid_before(start)
        .not_valid_after(start + datetime.timedelta(minutes=10))
        .sign(key, hashes.SHA256())
    )
    return base64.b64encode(cert.public_bytes(serialization.Encoding.DER)).decode()


IDENTITY = "https://github.com/example/site/.github/workflows/deploy.yml@refs/heads/"


class WebFetchTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for name in ("bin", "release", "state", "a", "b"):
            (self.root / name).mkdir()
        for tool, code in (("curl", MOCK_CURL), ("cosign", MOCK_COSIGN)):
            (self.root / "bin" / tool).write_text(code)
            (self.root / "bin" / tool).chmod(0o755)
        self.name = "example/site"
        self.log = self.root / "log"

    def publish(self, run, files, links=(), branch="main", attested=None, **override):
        src = self.root / f"src-{run}"
        for name, content in files.items():
            (src / name).parent.mkdir(parents=True, exist_ok=True)
            (src / name).write_text(content)
            (src / name).chmod(0o600)
            (src / name).parent.chmod(0o700)
        for name, target in links:
            (src / name).symlink_to(target)
        asset = f"build-{run}-1.tar.zst"
        archive = self.root / "release" / asset
        subprocess.run(
            ["tar", "--create", "--zstd", "--file", archive, "--directory", src, "."],
            check=True,
        )
        (self.root / "release" / f"{asset}.sigstore.json").write_text(
            json.dumps(
                {
                    "identity": IDENTITY + branch,
                    "verificationMaterial": {
                        "certificate": {"rawBytes": certificate(attested or run)}
                    },
                }
            )
        )
        manifest = {
            "asset": asset,
            "sha256": hashlib.sha256(archive.read_bytes()).hexdigest(),
            "commit": "a" * 40,
        }
        manifest.update(override)
        (self.root / "release" / "latest.json").write_text(json.dumps(manifest))

    def run_script(self, *pairs):
        self.log.write_text("")
        env = dict(
            os.environ,
            PATH=f"{self.root / 'bin'}:{os.environ['PATH']}",
            STATE_DIRECTORY=str(self.root / "state"),
            MOCK_RELEASE=str(self.root / "release"),
            MOCK_BASE=BASE,
            MOCK_NAME=self.name,
            MOCK_LOG=str(self.log),
        )
        pairs = pairs or (
            f"a.example={self.root / 'a'}",
            f"b.example={self.root / 'b'}",
        )
        return subprocess.run(
            [SCRIPT, "example/site", "42", "deploy.yml", *pairs],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )

    def assert_refused(self, result, message):
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(message, result.stderr)
        self.assertFalse((self.root / "state" / "last-success").exists())
        self.assertFalse((self.root / "state" / "installed").exists())

    def test_installs_both_trees_and_cleans_up(self):
        (self.root / "a" / ".ssh").mkdir()
        (self.root / "a" / ".ssh" / "key").write_text("keep")
        (self.root / "a" / "old.js").write_text("old")
        (self.root / "a" / ".cache").mkdir()
        self.publish(
            1,
            {
                "a.example/index.html": "A",
                "a.example/x/y.js": "y",
                "b.example/index.html": "B",
            },
        )
        result = self.run_script()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.root / "a" / "index.html").read_text(), "A")
        self.assertEqual((self.root / "a" / "x" / "y.js").read_text(), "y")
        self.assertEqual((self.root / "b" / "index.html").read_text(), "B")
        self.assertEqual((self.root / "a" / ".ssh" / "key").read_text(), "keep")
        self.assertTrue((self.root / "a" / ".cache").is_dir())
        self.assertFalse((self.root / "a" / "old.js").exists())
        self.assertEqual((self.root / "a" / "x" / "y.js").stat().st_mode & 0o777, 0o644)
        self.assertEqual((self.root / "a" / "x").stat().st_mode & 0o777, 0o755)
        self.assertTrue((self.root / "state" / "last-success").exists())

    def test_same_build_is_not_downloaded_again(self):
        self.publish(1, {"a.example/index.html": "A", "b.example/index.html": "B"})
        self.run_script()
        result = self.run_script()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.log.read_text().split(), ["latest.json"])

    def test_update_and_rollback(self):
        first = {"a.example/index.html": "1", "b.example/index.html": "1"}
        self.publish(1, first)
        self.run_script()
        self.publish(2, {"a.example/index.html": "2", "b.example/index.html": "2"})
        self.run_script()
        self.assertEqual((self.root / "a" / "index.html").read_text(), "2")
        self.publish(1, first, attested=3)
        self.run_script()
        self.assertEqual((self.root / "a" / "index.html").read_text(), "1")

    def test_old_attestation_is_refused(self):
        first = {"a.example/index.html": "1", "b.example/index.html": "1"}
        self.publish(1, first)
        self.run_script()
        self.publish(2, {"a.example/index.html": "2", "b.example/index.html": "2"})
        self.run_script()
        self.publish(1, first)
        result = self.run_script()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("attested before the installed build", result.stderr)
        self.assertEqual((self.root / "a" / "index.html").read_text(), "2")

    def test_wrong_checksum(self):
        self.publish(
            1,
            {"a.example/index.html": "A", "b.example/index.html": "B"},
            sha256="0" * 64,
        )
        self.assert_refused(self.run_script(), "Checksum mismatch")
        self.assertEqual(list((self.root / "a").iterdir()), [])

    def test_attestation_of_another_branch(self):
        self.publish(
            1, {"a.example/index.html": "A", "b.example/index.html": "B"}, branch="evil"
        )
        self.assert_refused(
            self.run_script(), "was not built by deploy.yml on the main branch"
        )
        self.assertEqual(list((self.root / "a").iterdir()), [])

    def test_missing_attestation(self):
        self.publish(1, {"a.example/index.html": "A", "b.example/index.html": "B"})
        (self.root / "release" / "build-1-1.tar.zst.sigstore.json").unlink()
        self.assert_refused(self.run_script(), "Download of")

    def test_repository_id_has_another_name(self):
        self.publish(1, {"a.example/index.html": "A", "b.example/index.html": "B"})
        self.name = "example/renamed"
        self.assert_refused(self.run_script(), "not example/site")

    def test_missing_tree_leaves_all_roots_alone(self):
        self.publish(1, {"a.example/index.html": "A"})
        self.assert_refused(self.run_script(), "has no b.example/index.html")
        self.assertEqual(list((self.root / "a").iterdir()), [])

    def test_symlink(self):
        self.publish(
            1,
            {"a.example/index.html": "A", "b.example/index.html": "B"},
            links=[("a.example/passwd", "/etc/passwd")],
        )
        self.assert_refused(self.run_script(), "neither a file nor a directory")

    def test_asset_name_with_path(self):
        self.publish(
            1, {"a.example/index.html": "A"}, asset="../../../evil/build-1-1.tar.zst"
        )
        self.assert_refused(self.run_script(), "no valid asset")

    def test_release_missing(self):
        self.assert_refused(self.run_script(), "Download of")

    def test_failed_sync_is_repeated(self):
        self.publish(1, {"a.example/index.html": "A", "b.example/index.html": "B"})
        self.run_script()
        self.publish(2, {"a.example/index.html": "A2", "b.example/index.html": "B2"})
        rsync = self.root / "bin" / "rsync"
        rsync.write_text("#!/bin/sh\nexit 23\n")
        rsync.chmod(0o755)
        self.assertNotEqual(self.run_script().returncode, 0)
        self.assertFalse((self.root / "state" / "installed").exists())
        rsync.unlink()
        self.assertEqual(self.run_script().returncode, 0)
        self.assertEqual((self.root / "b" / "index.html").read_text(), "B2")

    def test_missing_destination(self):
        self.publish(1, {"a.example/index.html": "A"})
        self.assert_refused(
            self.run_script(f"a.example={self.root / 'nope'}"), "does not exist"
        )


if __name__ == "__main__":
    unittest.main()
