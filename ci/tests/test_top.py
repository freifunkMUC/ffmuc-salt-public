"""top.sls: the gated states never reach both web frontends of a site in one run.

Run: python3 -m unittest discover -s ci/tests
"""

import os
import unittest

import jinja2
import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
HOSTS = ["webfrontend0%d.in.ffmuc.net" % n for n in range(3, 7)]
SITES = [HOSTS[:2], HOSTS[2:]]
GATED = ["nginx", "dnsdist", "bird2"]


class Grains(dict):
    __getattr__ = dict.__getitem__


ON = {"highstate_nginx": True, "highstate_dnsdist": True}


def gated(host, day, probe=0, grains=ON):
    """Gated states of the frontend block for this host on this day of the year."""
    env = jinja2.Environment()
    env.filters["strftime"] = lambda value, fmt: "%03d" % day
    calls = []

    def retcode(cmd, **kwargs):
        calls.append(cmd)
        return probe

    with open(os.path.join(ROOT, "top.sls")) as f:
        text = env.from_string(f.read()).render(
            grains=Grains(grains, id=host), salt={"cmd.retcode": retcode}
        )
    block = yaml.safe_load(text)["base"]["webfrontend0[3-6].in.ffmuc.net"]
    return [s for s in block if s in GATED], calls


class TopTest(unittest.TestCase):
    def test_one_node_per_site_and_day(self):
        for day in (1, 2, 364, 365):
            for site in SITES:
                self.assertEqual(
                    sum(bool(gated(h, day)[0]) for h in site), 1, (day, site)
                )

    def test_both_nodes_get_their_turn(self):
        for host in HOSTS:
            self.assertNotEqual(bool(gated(host, 1)[0]), bool(gated(host, 2)[0]))

    def test_partner_is_probed_not_the_host_itself(self):
        calls = gated(HOSTS[0], 2)[1]
        self.assertEqual(len(calls), 1)
        self.assertIn("@webfrontend04.ext.ffmuc.net", calls[0])
        self.assertNotIn("webfrontend03", calls[0])

    def test_probe_covers_https_dns_and_dot(self):
        probe = gated(HOSTS[0], 2)[1][0]
        self.assertIn("https://ffmuc.net/", probe)
        self.assertIn("dig +short", probe)
        self.assertIn("dig +tls", probe)

    def test_drain_runbook_holds_the_whole_site(self):
        with open(os.path.join(ROOT, "bird2", "README.md")) as f:
            text = f.read()
        drain = text.split("**1. Drain**")[1].split("**2.")[0]
        undrain = text.split("**5. Undrain**")[1].split("**6.")[0]
        self.assertIn('salt -L "$H,$P" grains.setval highstate_hold True', drain)
        self.assertIn('salt -L "$H,$P" grains.delkey highstate_hold', undrain)

    def test_unhealthy_partner_or_held_node(self):
        for host in HOSTS:
            for day in (1, 2):
                self.assertEqual(gated(host, day, probe=1)[0], [])
                self.assertEqual(
                    gated(host, day, grains=dict(ON, highstate_hold=True)), ([], [])
                )

    def test_nothing_without_the_switch(self):
        for host in HOSTS:
            for day in (1, 2):
                for grains in (
                    {},
                    {"highstate_nginx": False, "highstate_dnsdist": False},
                ):
                    self.assertEqual(gated(host, day, grains=grains), ([], []))

    def test_each_switch_adds_only_its_state(self):
        for name in ("nginx", "dnsdist"):
            days = [
                gated(HOSTS[0], day, grains={"highstate_" + name: True})[0]
                for day in (1, 2)
            ]
            self.assertEqual(sorted(days), [[], [name]])

    def test_other_hosts_run_no_probe(self):
        self.assertEqual(gated("gw04.in.ffmuc.net", 1), ([], []))


if __name__ == "__main__":
    unittest.main()
