"""dnsdist/init.sls: order of the DNSCrypt certificates and the checked config.

Run: python3 -m unittest discover -s ci/tests
"""

import os
import unittest

import jinja2
import yaml

SLS = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "dnsdist",
    "init.sls",
)


class Grains(dict):
    __getattr__ = dict.__getitem__


class DnsdistTest(unittest.TestCase):
    def test_old_certificates_stay_while_the_config_is_refused(self):
        pillar = {
            "netbox:tag_list": ["dnsdist"],
            "netbox:config_context:dnsdist:dnscrypt_certs": {
                "set": {"cert": "", "key": ""}
            },
        }
        salt = {
            "pillar.get": lambda key, default=None: pillar.get(key, default),
            "config.get": lambda key, default=None: default,
        }
        grains = Grains(
            id="webfrontend03",
            os="Ubuntu",
            osrelease="24.04",
            osarch="amd64",
            oscodename="noble",
            lsb_distrib_id="Ubuntu",
        )
        with open(SLS) as f:
            states = yaml.safe_load(
                jinja2.Environment()
                .from_string(f.read())
                .render(salt=salt, grains=grains)
            )
        args = states["dnsdist-dnscrypt-clean"]["file.directory"]
        requires = next(a["require"] for a in args if "require" in a)
        self.assertIn({"file": "/etc/dnsdist/dnsdist.conf"}, requires)


if __name__ == "__main__":
    unittest.main()
