"""nginx/init.sls: what makes the config test run.

Run: python3 -m unittest discover -s nginx/tests
"""

import os
import unittest

import jinja2
import yaml

SLS = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "init.sls"
)


class ConfigtestTest(unittest.TestCase):
    def test_runs_after_a_package_change(self):
        pillar = {
            "netbox:role:name": "webserver",
            "netbox:config_context:webserver:domains": [],
            "netbox:config_context:webserver:streams": [],
        }
        salt = {"pillar.get": lambda key, default=None: pillar.get(key, default)}
        with open(SLS) as f:
            states = yaml.safe_load(
                jinja2.Environment().from_string(f.read()).render(salt=salt)
            )
        args = states["nginx-configtest"]["cmd.run"]
        self.assertIn({"onchanges": [{"pkg": "nginx-pkg"}]}, args)


if __name__ == "__main__":
    unittest.main()
