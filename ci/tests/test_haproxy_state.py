"""haproxy/init.sls: the config is checked before it is written, with the files it loads already there.

Run: python3 -m unittest discover -s ci/tests
"""

import os
import unittest

import jinja2
import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


class Dotted(dict):
    __getattr__ = dict.__getitem__


def argument(state, name):
    return next(a[name] for a in state if name in a)


class HaproxyTest(unittest.TestCase):
    def setUp(self):
        config = {"netbox:tag_list": ["haproxy", "packetyeeter-collector"]}
        salt = {
            "config.get": lambda key, default=None: config.get(key, default),
            "http.query": lambda url: {"body": ""},
        }
        env = jinja2.Environment(
            loader=jinja2.FileSystemLoader(ROOT), extensions=["jinja2.ext.do"]
        )
        env.filters["regex_replace"] = lambda value, *args, **kwargs: value
        env.filters["yaml_encode"] = lambda value: '"%s"' % value
        text = env.get_template("haproxy/init.sls").render(
            salt=salt, grains=Dotted(id="webfrontend03", osrelease="26.04")
        )
        self.states = yaml.safe_load(text)

    def test_config_is_checked_before_it_replaces_the_running_one(self):
        config = self.states["/etc/haproxy/haproxy.cfg"]["file.managed"]
        self.assertEqual(argument(config, "check_cmd"), "/usr/sbin/haproxy -c -f")

    def test_every_file_of_the_config_test_comes_first(self):
        config = self.states["/etc/haproxy/haproxy.cfg"]["file.managed"]
        tested = argument(self.states["haproxy-configtest"]["cmd.run"], "onchanges")
        for item in tested:
            if item != {"file": "/etc/haproxy/haproxy.cfg"}:
                self.assertIn(item, argument(config, "require"))


if __name__ == "__main__":
    unittest.main()
