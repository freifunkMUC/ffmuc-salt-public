"""How check_dnssec judges the answers of the resolvers for a signed zone."""

import importlib.machinery
import importlib.util
import pathlib
import unittest
from unittest import mock

PLUGIN = pathlib.Path(__file__).resolve().parents[1] / "plugins" / "check_dnssec"
loader = importlib.machinery.SourceFileLoader("check_dnssec", str(PLUGIN))
check = importlib.util.module_from_spec(
    importlib.util.spec_from_loader("check_dnssec", loader)
)
loader.exec_module(check)


class State(unittest.TestCase):
    def test_answers(self):
        for normal, unchecked, expected in (
            ((0, True), None, "confirmed"),
            ((0, False), None, "unconfirmed"),
            ((2, False), (0, False), "broken"),
            # the name servers are down, not the signatures
            ((2, False), (2, False), "failed"),
            ((2, False), None, "failed"),
            ((5, False), None, "failed"),
            (None, None, "failed"),
        ):

            def ask(_resolver, _zone, _timeout, checking_disabled=False):
                return unchecked if checking_disabled else normal

            with self.subTest(normal=normal, unchecked=unchecked):
                with mock.patch.object(check, "ask", ask):
                    self.assertEqual(
                        check.state("192.0.2.1", "example.org", 1), expected
                    )


class Judge(unittest.TestCase):
    def test_resolvers(self):
        for states, code in (
            (("confirmed", "confirmed"), check.OK),
            # an old answer in a cache
            (("confirmed", "unconfirmed"), check.OK),
            (("confirmed", "failed"), check.OK),
            (("unconfirmed", "failed"), check.WARNING),
            (("confirmed", "broken"), check.CRITICAL),
            (("failed", "failed"), check.UNKNOWN),
        ):
            with self.subTest(states=states):
                zones = {"example.org": dict(zip("ab", states))}
                self.assertEqual(check.judge(zones)[0], code)

    def test_the_worst_zone_decides(self):
        zones = {
            "a.example": {"r": "failed"},
            "b.example": {"r": "unconfirmed"},
            "c.example": {"r": "broken"},
        }
        code, text = check.judge(zones)
        self.assertEqual(code, check.CRITICAL)
        for zone in zones:
            self.assertIn(zone, text)


if __name__ == "__main__":
    unittest.main()
