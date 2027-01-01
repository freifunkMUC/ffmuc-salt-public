"""Open TURN connections per source: counted by default, dropped only when switched on."""

from pathlib import Path
import unittest

try:
    import jinja2
except ImportError:
    jinja2 = None

TEMPLATE = Path(__file__).resolve().parents[1] / "turn/nftables.conf.jinja"


def rules(enforce):
    fw = {
        "ssh_allow_v4": ["192.0.2.0/24"],
        "ssh_allow_v6": ["2001:db8::/48"],
        "conn_limit": 200,
        "conn_limit_enforce": enforce,
    }
    turn = {"listening_port": 3478, "tls_listening_port": 443}
    text = jinja2.Template(TEMPLATE.read_text()).render(
        turn=turn, fw=fw, bgp={"v4": [], "v6": []}
    )
    return [line.strip() for line in text.splitlines() if "ct count" in line]


@unittest.skipUnless(jinja2, "jinja2 missing")
class TurnConnectionLimit(unittest.TestCase):
    def test_counts_only_by_default(self):
        for enforce in (False, "true"):
            found = rules(enforce)
            self.assertEqual(len(found), 2)
            for line in found:
                self.assertRegex(
                    line, r"ct count over 200 } counter name turn_over_conn[46]$"
                )

    def test_enforced(self):
        for line in rules(True):
            self.assertTrue(line.endswith(" drop"))


if __name__ == "__main__":
    unittest.main()
