"""What check_firmware_trust reports for a changed site.conf."""

import datetime
import importlib.machinery
import importlib.util
import io
import json
import pathlib
import tarfile
import unittest

PLUGIN = (
    pathlib.Path(__file__).resolve().parents[1] / "plugins" / "check_firmware_trust"
)
loader = importlib.machinery.SourceFileLoader("check_firmware_trust", str(PLUGIN))
check = importlib.util.module_from_spec(
    importlib.util.spec_from_loader("check_firmware_trust", loader)
)
loader.exec_module(check)

KEYS = ["a" * 64, "b" * 64]
CONF = """
-- comment with autoupdater = {
{
  site_name = 'Example', n = -0.5, list = { 'x', "y" }, on = true,
  autoupdater = {
    enabled = 1,
    branch = 'stable',
    branches = {
      stable = {
        name = 'stable',
        mirrors = { 'https://firmware.example.org/stable', '//192.0.2.1/stable' },
        good_signatures = 2,
        pubkeys = {
          '%s', -- alice
          '%s', -- bob
        },
      },
    },
  },
}
""" % tuple(KEYS)
WANTED = {
    "default": "stable",
    "good": {"stable": 2},
    "keys": KEYS,
    "mirrors": ["https://firmware.example.org/{branch}", "//192.0.2.1/{branch}"],
}


def diff(conf):
    return check.differences(check.parse(conf), WANTED)


class Differences(unittest.TestCase):
    def test_wanted(self):
        self.assertEqual(diff(CONF), [])
        self.assertEqual(diff("return " + CONF.replace("-- alice", "-- al")), [])
        self.assertEqual(diff(CONF.replace("'//192", "'http://192")), [])

    def test_takeover(self):
        evil = "c" * 64
        for old, new, expected in (
            ("good_signatures = 2", "good_signatures = 1", "stable: 1 signatures"),
            ("good_signatures = 2,", "", "stable: None signatures"),
            (KEYS[0], evil, "unknown key " + "c" * 16),
            (KEYS[0], evil, "key " + "a" * 16 + " is missing"),
            ("//192.0.2.1/", "//192.0.2.66/", "unknown update server //192.0.2.66"),
            ("/stable'", "/evil'", "is missing"),
            ("branch = 'stable'", "branch = 'beta'", "default branch is beta"),
            ("stable = {", "beta = {", "beta: unknown branch"),
            ("name = 'stable'", "name = 'beta'", "is called beta"),
            (KEYS[1], KEYS[0], "a key is listed twice"),
        ):
            with self.subTest(new=new):
                changed = CONF.replace(old, new)
                self.assertNotEqual(changed, CONF)
                self.assertIn(expected, "; ".join(diff(changed)))

    def test_known(self):
        old = CONF.replace(
            "branches = {",
            "branches = { old = { name = 'old', good_signatures = 1 },",
        )
        known = [diff(old)[0]]
        self.assertIn("old: unknown branch ", known[0])
        self.assertEqual(check.unexpected(["v1: " + diff(old)[0]], known), [])
        changed = diff(old.replace("good_signatures = 1", "good_signatures = 0"))
        self.assertEqual(
            check.unexpected(["v1: " + changed[0]], known), ["v1: " + changed[0]]
        )
        known = ["v1: default branch is x"]
        self.assertEqual(check.unexpected(known, known), [])
        other = ["v2: default branch is x"]
        self.assertEqual(check.unexpected(other, known), other)

    def test_hidden_changes(self):
        """Whatever computes or repeats a value is refused, not guessed."""
        for old, new in (
            ("{\n  site_name", "{ ['auto'..'updater'] = {},\n  site_name"),
            ("{\n  site_name", "{ ['\\97utoupdater'] = {},\n  site_name"),
            ("{\n  site_name", "{ ['autoupdater'] = {},\n  site_name"),
            ("-- comment", "--[[ comment ]] x = 1 --"),
            ("'Example'", "os.getenv('x')"),
            ("'Example'", "(function() end)()"),
            ("'Example'", "[[x]]"),
            ("enabled = 1", "enabled = 1, branches = {}"),
            ("good_signatures = 2", "good_signatures = 2 - 1"),
        ):
            with self.subTest(new=new):
                changed = CONF.replace(old, new, 1)
                self.assertNotEqual(changed, CONF)
                with self.assertRaises(check.Unreadable):
                    diff(changed)
        hidden = "', -- x\r '" + "c" * 64 + "', -- "
        for conf in (
            CONF.replace("', -- bob", hidden),
            CONF.replace("-- comment", "--\x00"),
            CONF.replace("n = -0.5", "n = " + "9" * 5000),
            CONF.replace("'Example'", "\u00a0'Example'"),
        ):
            self.assertNotEqual(conf, CONF)
            with self.assertRaises(check.Unreadable):
                diff(conf)
        self.assertEqual(diff(CONF.replace("\n", "\r\n")), [])
        for broken in (
            "",
            "{",
            CONF + "x",
            CONF.replace("pubkeys", "keys"),
            "{}",
            "'x'",
        ):
            with self.assertRaises(check.Unreadable):
                diff(broken)


def archive(files, link=None):
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as tar:
        for name, text in files.items():
            member = tarfile.TarInfo("r-1/" + name)
            member.size = len(text.encode())
            tar.addfile(member, io.BytesIO(text.encode()))
        if link:
            member = tarfile.TarInfo("r-1/" + link)
            member.type, member.linkname = tarfile.SYMTYPE, "other"
            tar.addfile(member)
    return out.getvalue()


NOW = datetime.datetime(2026, 1, 31, tzinfo=datetime.timezone.utc)
DOMAIN = "{ domain_names = { a = 'A' }, }"
MAKE = "ifneq (,$(TAG))\n\tGLUON_AUTOUPDATER_BRANCH := stable\nelse\n\tX := 1\nendif\n"
GOOD = {"site.conf": CONF, "domains/a.conf": DOMAIN, "Makefile": MAKE}
WANTED["build"] = check.build_digest(GOOD)


def releases(*days):
    """v0, v1, ... published that many days ago."""
    return json.dumps(
        [
            {
                "tag_name": f"v{n}",
                "published_at": f"{NOW - datetime.timedelta(days=d):%Y-%m-%dT%H:%M:%SZ}",
            }
            for n, d in enumerate(days)
        ]
    )


class Inspect(unittest.TestCase):
    def run_with(self, repo_id=7, **answers):
        base = {
            "repos/o/r": json.dumps({"id": 7, "default_branch": "main"}),
            "releases?per_page=20": releases(1),
            "refs/heads/main": archive(GOOD),
            "refs/heads/next": archive(GOOD),
            "refs/tags/v0": archive(GOOD),
        } | answers
        self.asked = []

        def get(url):
            self.asked.append(url)
            for part, answer in base.items():
                if url.endswith(part):
                    if isinstance(answer, Exception):
                        raise answer
                    return answer
            raise AssertionError(url)

        return check.inspect("o/r", repo_id, ["next"], WANTED, get, NOW)

    def test_all_versions(self):
        self.assertEqual(self.run_with(), ([], [], 3))
        bad = CONF.replace("good_signatures = 2", "good_signatures = 1")
        for name in ("heads/main", "heads/next", "tags/v0"):
            files = GOOD | {"site.conf": bad}
            critical, _, _ = self.run_with(**{f"refs/{name}": archive(files)})
            self.assertEqual(len(critical), 1)
            self.assertIn(name.partition("/")[2], critical[0])

    def test_files(self):
        for files, link, expected in (
            ({"domains/a.conf": DOMAIN}, None, "no site.conf"),
            (GOOD | {"domains/b.conf": "{ autoupdater = {} }"}, None, "b.conf changes"),
            (GOOD | {"domains/b.conf": "{ x = f() }"}, None, "b.conf cannot be read"),
            ({"domains/a.conf": DOMAIN}, "site.conf", "not a plain file"),
            (GOOD, "domains/b.conf", "not a plain file"),
            (GOOD, "domains", "not a plain file"),
            (GOOD, "site.mk", "not a plain file"),
            (GOOD | {"site.conf": CONF + " " * check.FILE}, None, "too large"),
            (GOOD | {"Makefile": MAKE.replace("ifneq", "ifeq")}, None, "make files"),
            (GOOD | {"Makefile": MAKE.replace("stable", "beta")}, None, "make files"),
            (GOOD | {"site.mk": "GLUON_AUTOUPDATER_BRANCH=beta"}, None, "make files"),
            (
                GOOD | {"site.mk": "P := GLUON_AUTO\n$(P)UPDATER_BRANCH := beta\n"},
                None,
                "make files",
            ),
            (
                GOOD
                | {"site.mk": "P := GLUON_AUTO\noverride $(P)UPDATER_BRANCH := beta\n"},
                None,
                "make files",
            ),
            (
                GOOD | {"site.mk": "P=BRANCH\nGLUON_AUTO${Q}UPDATER_$P ?= beta\n"},
                None,
                "make files",
            ),
            (GOOD | {"Makefile": MAKE + "-include extra.mk\n"}, None, "make files"),
            (GOOD | {"Makefile": MAKE + "X := $(eval $(Y))\n"}, None, "make files"),
            (
                GOOD | {f"domains/{i}.conf": " " * check.FILE for i in range(5)},
                None,
                "all files together",
            ),
        ):
            with self.subTest(expected=expected, link=link):
                found = self.run_with(**{"refs/heads/main": archive(files, link)})
                self.assertIn(expected, "; ".join(found[0]))
        for broken in (b"", b"x", archive(GOOD)[:-20]):
            found = self.run_with(**{"refs/heads/main": broken})
            self.assertIn("main: cannot be read", found[0][0])

    def test_harmless_make_change(self):
        files = GOOD | {"Makefile": MAKE.replace("X := 1", "X := 2") + "\nall:\n"}
        self.assertEqual(self.run_with(**{"refs/heads/main": archive(files)})[0], [])

    def test_hidden_make_changes(self):
        for text in (
            MAKE.replace("else", "# tidy \\\nelse"),
            MAKE.replace("else", "# tidy \\\r\nelse"),
            MAKE.replace("\tGLUON", "Y := 1 \\\n\tGLUON"),
            MAKE + "P := GLUON_AUTO\n%: $(P)UPDATER_BRANCH := testing\n",
            MAKE + "all: private ${P}_BRANCH = testing\n",
            MAKE + "SHELL := ./sh\n",
            MAKE + ".SHELLFLAGS = -c ./sh\n",
            MAKE + "X" * 200000 + "\n",
        ):
            with self.subTest(text):
                files = GOOD | {"Makefile": text}
                critical, _, _ = self.run_with(**{"refs/heads/main": archive(files)})
                self.assertEqual(len(critical), 1)

    def test_decoys(self):
        """New releases do not push an older one of the same week out of sight."""
        many = {f"refs/tags/v{n}": archive(GOOD) for n in range(40)}
        self.run_with(**many, **{"releases?per_page=20": releases(0, 0, 0, 0, 6, 8)})
        self.assertTrue(any(u.endswith("refs/tags/v4") for u in self.asked))
        self.assertFalse(any(u.endswith("refs/tags/v5") for u in self.asked))
        found = self.run_with(**many, **{"releases?per_page=20": releases(*[0] * 20)})
        self.assertIn("20 or more releases", found[0][0])

    def test_repository(self):
        self.assertIn("another", self.run_with(repo_id=8)[0][0])
        gone = self.run_with(**{"repos/o/r": check.Gone("HTTP 404")})
        self.assertIn("not there", gone[0][0])

    def test_no_network(self):
        critical, unknown, _ = self.run_with(
            **{"repos/o/r": OSError(), "refs/heads/next": OSError()}
        )
        self.assertEqual((critical, len(unknown)), ([], 2))
        large = self.run_with(**{"releases?per_page=20": check.Unreadable("too large")})
        self.assertIn("too large", large[0][0])


if __name__ == "__main__":
    unittest.main()
