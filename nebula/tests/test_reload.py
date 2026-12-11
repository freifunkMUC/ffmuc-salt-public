"""Tests for nebula/init.sls and nebula-meet/init.sls reload behavior.

Verifies that config.yml and PKI changes trigger SIGHUP reload instead of a
service restart, while package upgrades and unit file changes still restart.

Run: python3 -m unittest discover -s nebula/tests -v
"""

import pathlib
import unittest

import jinja2
import yaml

REPO = pathlib.Path(__file__).resolve().parents[2]


def _render_sls(rel_path, nebula_ctx, main_nebula_ctx=None):
    env = jinja2.Environment(
        loader=jinja2.FileSystemLoader(str(REPO)),
        extensions=["jinja2.ext.do"],
    )
    orig_get_source = env.loader.get_source

    def get_source(environment, template):
        if template == "nebula/map.jinja":
            return "{% set nebula = _nebula_main %}", template, lambda: True
        if template == "nebula-meet/map.jinja":
            return "{% set nebula = _nebula_meet %}", template, lambda: True
        return orig_get_source(environment, template)

    env.loader.get_source = get_source
    rendered = env.get_template(rel_path).render(
        _nebula_main=main_nebula_ctx if main_nebula_ctx is not None else nebula_ctx,
        _nebula_meet=nebula_ctx,
        grains={"id": "docker05.in.ffmuc.net", "osarch": "amd64"},
    )
    return yaml.safe_load(rendered)


def _state_args(state_block, func_name):
    result = {}
    for item in state_block[func_name]:
        result.update(item)
    return result


class NebulaReloadStateTest(unittest.TestCase):
    def _ctx(self, mode="legacy", enabled=True):
        return {
            "enabled": enabled,
            "pki": {"mode": mode, "cas": ["ca.crt"], "cert_versions": [1]},
            "loophole": {"enabled": False},
        }

    def test_nebula_reloads_on_config_and_pki_restarts_on_pkg(self):
        for mode, cert_name in (("legacy", "docker05.in.ffmuc.net"), ("local", "host")):
            with self.subTest(mode=mode):
                states = _render_sls("nebula/init.sls", self._ctx(mode=mode))

                svc = _state_args(states["nebula-service"], "service.running")
                self.assertNotIn({"file": "/etc/nebula/config.yml"}, svc["watch"])
                self.assertEqual(svc["watch"], [{"pkg": "nebula-pkg"}])
                self.assertIn({"cmd": "nebula-config-test"}, svc["require"])

                reload_cmd = _state_args(states["nebula-reload"], "cmd.run")
                self.assertEqual(
                    reload_cmd["name"],
                    "/usr/bin/nebula -test -config /etc/nebula/config.yml && systemctl reload nebula",
                )
                self.assertEqual(
                    reload_cmd["onchanges"],
                    [
                        {"file": "/etc/nebula/config.yml"},
                        {"file": "/etc/nebula/ca.crt"},
                        {"file": f"/etc/nebula/{cert_name}.crt"},
                        {"file": f"/etc/nebula/{cert_name}.key"},
                    ],
                )
                self.assertIn("-lt 60", reload_cmd["unless"])
                self.assertEqual(reload_cmd["require"], [{"service": "nebula-service"}])

    def test_nebula_meet_reloads_on_config_and_pki_restarts_on_pkg_and_unit(self):
        for mode, cert_name in (("legacy", "docker05.in.ffmuc.net"), ("local", "host")):
            with self.subTest(mode=mode):
                ctx = self._ctx(mode=mode)
                states = _render_sls("nebula-meet/init.sls", ctx, main_nebula_ctx=ctx)

                svc = _state_args(states["nebula-meet-service"], "service.running")
                self.assertNotIn({"file": "/etc/nebula-meet/config.yml"}, svc["watch"])
                self.assertEqual(
                    svc["watch"],
                    [
                        {"cmd": "systemd-reload-nebula-meet"},
                        {"pkg": "nebula-pkg"},
                    ],
                )
                self.assertIn({"cmd": "nebula-meet-config-test"}, svc["require"])

                reload_cmd = _state_args(states["nebula-meet-reload"], "cmd.run")
                self.assertEqual(
                    reload_cmd["name"],
                    "/usr/bin/nebula -test -config /etc/nebula-meet/config.yml && systemctl reload nebula-meet",
                )
                self.assertEqual(
                    reload_cmd["onchanges"],
                    [
                        {"file": "/etc/nebula-meet/config.yml"},
                        {"file": "/etc/nebula-meet/ca.crt"},
                        {"file": f"/etc/nebula-meet/{cert_name}.crt"},
                        {"file": f"/etc/nebula-meet/{cert_name}.key"},
                    ],
                )
                self.assertIn("-lt 60", reload_cmd["unless"])
                self.assertEqual(
                    reload_cmd["require"], [{"service": "nebula-meet-service"}]
                )
                self.assertNotIn("nebula-meet-restart-on-upgrade", states)


if __name__ == "__main__":
    unittest.main()
