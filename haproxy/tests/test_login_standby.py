"""The NetBox key login_standby.active moves the Keycloak and Vaultwarden backends."""

import re
import unittest

import test_access_rules as rules


def servers(active):
    original = rules.render.__globals__["jinja2"].Environment

    class Env(original):
        def from_string(self, source, *args, **kwargs):
            template = super().from_string(source, *args, **kwargs)
            render = template.render

            def patched(salt, grains):
                get = salt["config.get"]
                key = "netbox:config_context:login_standby:active"
                salt["config.get"] = lambda k, d="": (
                    active if k == key and active else get(k, d)
                )
                return render(salt=salt, grains=grains)

            template.render = patched
            return template

    rules.jinja2.Environment = Env
    try:
        config = rules.render()
    finally:
        rules.jinja2.Environment = original
    return re.findall(r"(?m)^\s*server (?:keycloak|vaultwarden) (\S+)", config)


@unittest.skipUnless(rules.jinja2, "jinja2 missing")
class LoginStandby(unittest.TestCase):
    def test_default(self):
        self.assertEqual(
            servers(None), ["docker07.ov.ffmuc.net:8081", "docker07.ov.ffmuc.net:11001"]
        )

    def test_standby(self):
        self.assertEqual(
            servers("docker04"),
            ["docker04.ov.ffmuc.net:18081", "docker04.ov.ffmuc.net:11001"],
        )


if __name__ == "__main__":
    unittest.main()
