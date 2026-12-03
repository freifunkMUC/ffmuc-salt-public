"""ER-X stage 1 routing tests for nginx/domains/firmware.ffmuc.net.conf.

Cases only; the harness (render, nginx or docker transport) is in test_firmware_redirects.py.
Run: python3 -m unittest discover -s nginx/tests   or   nginx/tests/run-offline.sh
"""

import unittest

import test_firmware_redirects as base
from test_firmware_redirects import CANARY_ADDRESS, CLASSIC, ERX_ADDRESS, render

ERX = "gluon-v2023.2.x_erx"
RELEASE = (
    "v2025.12.4-erx-migrate"  # stage 1 release string, must map to base gluon-v2023.2.x
)
ERX_OLD = "-ubiquiti-edgerouter-x-sysupgrade.bin"
ERX_KA = "-ubiquiti-edgerouter-x-ka-sysupgrade.bin"
OTHER = "-tp-link-archer-c7-v5-sysupgrade.bin"
FILES = [
    "%s/stable/sysupgrade/gluon-ffmuc-1-1%s" % (d, n)
    for d in (ERX, CLASSIC)
    for n in (ERX_OLD, ERX_KA, OTHER)
] + ["stable/sysupgrade/stable.manifest"]


@unittest.skipUnless(base.NGINX or base.DOCKER_IMAGE, "nginx not installed")
class Stage1(base.HARNESS[0]):
    """Base for the cases; mode and lists come from the subclasses."""

    files = FILES
    erx_nodes = [{"hostname": "erx", "addresses": [ERX_ADDRESS]}]

    def image(self, directory, suffix, version):
        path = "/%s/stable/sysupgrade/gluon-ffmuc-1-1%s" % (directory, suffix)
        return self.get(path, version)[0]

    def check_images(self):
        # the 409 rule stays: old-name ER-X images of the 2025.1 directory are blocked for v2023.x
        self.assertEqual(self.image(CLASSIC, ERX_OLD, "v2025.3.1"), 409)
        # migrated -ka nodes (2025.1 base) and other models are served
        self.assertEqual(self.image(CLASSIC, ERX_KA, "v2026.11.3"), 200)
        self.assertEqual(self.image(CLASSIC, ERX_OLD, "v2026.11.3"), 200)
        self.assertEqual(self.image(CLASSIC, OTHER, "v2025.3.1"), 200)
        # the stage 1 directory is not covered by the 409 rule
        self.assertEqual(self.image(ERX, ERX_OLD, "v2025.3.1"), 200)

    def check_unaffected(self, client="192.0.2.1", listed=False):
        """Everything that is not a v2023.x base keeps its path, in every mode (listed: v2023.1 base moves)."""
        for version, directory in [
            (None, "gluon-v2021.1.x"),  # no header: pre-2021 chain
            ("v2020.3.4", "gluon-v2021.1.x"),
            ("v2021.8.2", "gluon-v2023.1.x_v2021.1.x"),
            ("v2022.10.1", "gluon-v2023.1.x_v2021.1.x"),
            ("v2023.5.1", "gluon-v2023.1.x_v2021.1.x"),
            ("v2026.10.1", CLASSIC),
            ("v2026.11.3", CLASSIC),  # v2025.1 base, incl. migrated -ka nodes
            ("v2026.11.3-next", "gluon-next"),
            ("v2026.11.2-parker11", "gluon-v2025.1.x-parker"),
        ]:
            self.assertTarget(version, directory, client=client)
        if not listed:
            self.assertTarget("v2023.8.1", CLASSIC, client=client)  # v2023.1 base
            self.assertTarget("v2024.11.2", CLASSIC, client=client)

    def check_chain(self, client="192.0.2.1"):
        """Start versions of the upgrade chain (package 8, R8) that must never reach stage 1 or Parker."""
        for version, directory in [
            (None, "gluon-v2021.1.x"),
            ("v2020.3.5.0", "gluon-v2021.1.x"),
            ("v2021.12.1", "gluon-v2023.1.x_v2021.1.x"),
            ("v2022.10.5", "gluon-v2023.1.x_v2021.1.x"),
            ("v2023.5.1", "gluon-v2023.1.x_v2021.1.x"),
            ("v2025.12.3-parker", "gluon-v2025.1.x-parker"),
            ("v2026.11.3-parker15", "gluon-v2025.1.x-parker"),
        ]:
            self.assertTarget(version, directory, client=client)

    def test_gluon_2018_2_gets_no_update(self):
        for version in ["v2019.0.3", "v2019.0.x"]:
            for client in ["192.0.2.1", ERX_ADDRESS]:
                self.assertEqual(
                    self.get(
                        "/stable/sysupgrade/stable.manifest", version, client=client
                    )[0],
                    404,
                )
        # a browser (no autoupdater UA) is not affected
        self.assertEqual(
            self.get("/stable/sysupgrade/stable.manifest", "v2019.0.3", agent="curl")[
                0
            ],
            200,
        )

    def test_chain(self):
        for client in ["192.0.2.1", ERX_ADDRESS]:
            self.check_chain(client)


class Off(Stage1):
    mode = "off"

    def test_release_string_no_stage1(self):
        # same path as any other v2023.2 base version (the base is proven by the redirect in canary)
        for client in ["192.0.2.1", ERX_ADDRESS]:
            self.assertTarget(RELEASE, CLASSIC, client=client)

    def test_nothing_changes(self):
        for client in ["192.0.2.1", ERX_ADDRESS]:
            self.check_unaffected(client)
            self.assertTarget("v2025.3.1", CLASSIC, client=client)
        self.check_images()


class Canary(Stage1):
    mode = "canary"

    def test_release_string(self):
        self.assertTarget(RELEASE, ERX, client=ERX_ADDRESS)
        self.assertTarget(RELEASE, CLASSIC)  # not listed: regular path, not stage 1

    def test_listed_v2023_2_goes_to_stage1(self):
        for version in ["v2025.3.1", "v2025.12.3", "v2024.3.1-next"]:
            self.assertTarget(version, ERX, client=ERX_ADDRESS)

    def test_listed_v2023_1_goes_to_stage1(self):
        # ER-X on a 2023.1 base has no path today (409 loop); the intermediate is 2023.2.x based
        for version in ["v2023.8.1", "v2024.11.2"]:
            self.assertTarget(version, ERX, client=ERX_ADDRESS)
            self.assertTarget(version, CLASSIC)

    def test_other_v2023_2_stays(self):
        # another model, or an ER-X that is not listed
        self.assertTarget("v2025.3.1", CLASSIC)
        self.assertTarget("v2025.3.1", CLASSIC, client="2001:db8:109::2")

    def test_listed_other_bases_stay(self):
        self.check_unaffected(ERX_ADDRESS, listed=True)

    def test_unlisted_unaffected(self):
        self.check_unaffected()

    def test_images(self):
        self.check_images()


class ParkerPrecedence(Stage1):
    mode = "canary"
    canary = [
        {"hostname": "p", "addresses": [CANARY_ADDRESS]},
        {"hostname": "e", "addresses": [ERX_ADDRESS]},
    ]

    def test_parker_canary_keeps_parker(self):
        self.assertTarget("v2025.3.1", "gluon-v2025.1.x-parker", client=CANARY_ADDRESS)

    def test_all_is_not_a_mode(self):
        self.assertIn("$erxStage1 {\n    default 0;\n}", render(mode="all"))

    def test_listed_erx_wins_over_parker(self):
        self.assertTarget("v2025.3.1", ERX, client=ERX_ADDRESS)


class KaAlias(Stage1):
    mode = "off"
    manifest = "/erx-ka/stable/sysupgrade/stable.manifest"

    def alias(self, path, **kw):
        return self.get(path, kw.pop("version", None), **kw)

    def test_redirect(self):
        self.assertEqual(
            self.alias(self.manifest, agent="curl"),
            (
                302,
                "https://firmware.ffmuc.net/%s/stable/sysupgrade/stable.manifest"
                % CLASSIC,
            ),
        )
        for branch in ["testing", "experimental"]:
            self.assertEqual(self.alias("/erx-ka/%s/sysupgrade/x.bin" % branch)[0], 302)
        # experimental releases may carry "~" in the file name
        self.assertEqual(
            self.alias(
                "/erx-ka/experimental/sysupgrade/gluon-v2026.1.0~exp1-x-ka-sysupgrade.bin"
            )[0],
            302,
        )

    def test_independent_of_headers_and_lists(self):
        for client in ["192.0.2.1", ERX_ADDRESS]:
            for version in [None, "v2025.3.1", RELEASE, "v2026.11.3"]:
                self.assertEqual(
                    self.alias(self.manifest, version=version, client=client)[0], 302
                )

    def test_unknown_branch_and_other_paths(self):
        for path in [
            "/erx-ka/beta/sysupgrade/stable.manifest",
            "/erx-ka/",
            "/erx-ka/stable/",
            "/erx-ka/stable/sysupgrade/",
            "/erx-ka/stable/other/x.bin",
            "/erx-ka/stable/sysupgrade/a/b",
        ]:
            self.assertEqual(self.alias(path)[0], 404, path)

    def test_traversal(self):
        for path in [
            "/erx-ka/stable/sysupgrade/../../../etc/passwd",
            "/erx-ka/stable/sysupgrade/%2e%2e/x",
            "/erx-ka/stable/sysupgrade/..%2f..%2fx",
            "/erx-ka/stable/sysupgrade/a%0d%0ab",
        ]:
            status, location = self.alias(path)
            self.assertNotEqual(status, 302, path)

    def follow(self, name, version):
        status, location = self.alias(
            "/erx-ka/stable/sysupgrade/gluon-ffmuc-1-1" + name, version=version
        )
        self.assertEqual(status, 302)
        return self.get(location[len("https://firmware.ffmuc.net") :], version)[0]

    def test_409_and_ka_after_redirect(self):
        self.assertEqual(
            self.follow(ERX_OLD, "v2025.3.1"), 409
        )  # old-name ER-X on a v2023.x base
        self.assertEqual(self.follow(ERX_KA, "v2025.3.1"), 200)
        self.assertEqual(self.follow(ERX_KA, None), 200)  # package fetch: no header


class KaAliasMissing(Stage1):
    ka_directory = None

    def test_missing_is_404(self):
        self.assertEqual(self.get("/erx-ka/stable/sysupgrade/stable.manifest")[0], 404)


class KaAliasInvalid(Stage1):
    ka_directory = "a/../b"

    def test_invalid_is_404(self):
        self.assertEqual(self.get("/erx-ka/stable/sysupgrade/stable.manifest")[0], 404)


class Render(unittest.TestCase):
    def test_invalid_ka_directories(self):
        for value in ["", "..", ".x", "a/b", "a b", "a;b", 5, None, ["x"]]:
            self.assertNotIn(
                "rewrite ^/erx-ka", render(ka_directory=value), repr(value)
            )
        self.assertIn("/gluon-v2025.1.x_v2023.1.x/$1", render())

    def test_invalid_mode_is_off(self):
        conf = render(mode="bogus")
        self.assertIn("$erxStage1 {\n    default 0;\n}", conf)

    def test_default_is_off(self):
        self.assertIn("$erxStage1 {\n    default 0;\n}", render())

    def test_missing_mode_is_off(self):
        conf = render(mode="")
        self.assertIn("$erxStage1 {\n    default 0;\n}", conf)

    def test_file_default_is_off(self):
        import yaml

        with open(base.ERX_CANARY_FILE) as f:
            self.assertEqual(yaml.safe_load(f)["mode"], "off")

    def test_empty_erx_list(self):
        self.assertIn("geo $erxCanary {\n    default 0;\n}", render(erx_nodes=[]))


del Stage1

if __name__ == "__main__":
    unittest.main()
