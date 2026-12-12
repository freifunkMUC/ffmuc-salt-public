"""Tests for the autoupdater redirects in nginx/domains/firmware.ffmuc.net.conf.

The test renders the Salt template and starts a local nginx on 127.0.0.1.
It skips the nginx part if no nginx binary is installed.

Run: python3 -m unittest discover -s nginx/tests
"""

import http.client
import os
import re
import shutil
import socket
import subprocess
import tempfile
import time
import unittest

import jinja2
import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
TEMPLATE = os.path.join(os.path.dirname(HERE), "domains", "firmware.ffmuc.net.conf")
EXCLUDE_FILE = os.path.join(os.path.dirname(HERE), "parker-exclude.yaml")
EXCLUDE_ADDRESS = "2001:db8:109::1"
EXCLUDE_PREFIX = "2001:db8:10a::/64"
NGINX = shutil.which("nginx") or (
    "/usr/sbin/nginx" if os.path.exists("/usr/sbin/nginx") else None
)

USER_AGENT = "Gluon Autoupdater (using libuclient)"
BRANCHES = ["experimental", "testing", "stable"]
CLASSIC = "gluon-v2025.1.x_v2023.1.x"
PARKER = "gluon-v2025.1.x-parker"


def render(nodes=None):
    """Render the template. nodes=None uses nginx/parker-exclude.yaml."""
    with open(TEMPLATE) as f:
        text = f.read()
    if nodes is None:
        with open(EXCLUDE_FILE) as f:
            exclude = yaml.safe_load(f)
    else:
        exclude = {"nodes": nodes}
    # Salt provides import_yaml; plain jinja2 does not
    text = text.replace(
        '{%- import_yaml "nginx/parker-exclude.yaml" as parker_exclude %}',
        "{%- set parker_exclude = exclude %}",
    )
    return (
        jinja2.Environment()
        .from_string(text)
        .render(
            exclude=exclude,
            domain="firmware.ffmuc.net",
            sslListen="SSL_LISTEN",
            sslListen6="SSL_LISTEN6",
        )
    )


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class RenderTest(unittest.TestCase):
    def test_import_line_exists(self):
        with open(TEMPLATE) as f:
            self.assertIn('import_yaml "nginx/parker-exclude.yaml"', f.read())

    def test_empty_list(self):
        conf = render([])
        self.assertIn("geo $parkerExclude {\n    default 0;\n}", conf)

    def test_nodes(self):
        conf = render(
            [
                {
                    "hostname": "a",
                    "reason": "strand-risk (m)",
                    "addresses": ["2001:db8::1", "2001:db8::2"],
                }
            ]
        )
        self.assertIn(
            "    2001:db8::1 1; # strand-risk (m) a\n"
            "    2001:db8::2 1; # strand-risk (m) a\n}",
            conf,
        )

    def test_nodes_without_reason(self):
        conf = render([{"hostname": "a", "addresses": ["2001:db8::1"]}])
        self.assertIn("    2001:db8::1 1; # a\n}", conf)


@unittest.skipUnless(NGINX, "nginx not installed")
class RedirectTest(unittest.TestCase):
    exclude = None

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp()
        cls.port = free_port()
        conf = render(cls.exclude)
        conf = conf.replace("listen SSL_LISTEN6 ssl default_server;", "")
        conf = conf.replace("SSL_LISTEN ssl default_server", "127.0.0.1:%d" % cls.port)
        conf = re.sub(r"^\s*ssl_certificate.*$", "", conf, flags=re.M)
        conf = conf.replace("/srv/www/firmware.ffmuc.net", cls.tmp)
        conf = conf.replace("/var/log/nginx/", cls.tmp + "/")
        with open(os.path.join(cls.tmp, "site.conf"), "w") as f:
            f.write(conf)
        with open(os.path.join(cls.tmp, "nginx.conf"), "w") as f:
            f.write(
                "pid %(t)s/nginx.pid;\nerror_log %(t)s/error.log;\n"
                "events {}\nhttp {\n"
                "    client_body_temp_path %(t)s;\n"
                "    set_real_ip_from 127.0.0.1;\n"
                "    real_ip_header X-Forwarded-For;\n"
                "    log_format json_normal '$remote_addr';\n"
                "    include %(t)s/site.conf;\n}\n" % {"t": cls.tmp}
            )
        cmd = [NGINX, "-p", cls.tmp, "-c", os.path.join(cls.tmp, "nginx.conf")]
        subprocess.run(cmd + ["-t"], check=True)
        subprocess.run(cmd + ["-g", "daemon on;"], check=True)
        cls.stop = cmd + ["-s", "stop"]
        time.sleep(0.3)

    @classmethod
    def tearDownClass(cls):
        subprocess.run(cls.stop, check=False)
        time.sleep(0.3)
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def get(self, path, version=None, agent=USER_AGENT, client="192.0.2.1", host=None):
        headers = {
            "Host": "firmware.ffmuc.net" if host is None else host,
            "User-Agent": agent,
            "X-Forwarded-Proto": "https",
            "X-Forwarded-For": client,
        }
        if version:
            headers["X-Firmware-Version"] = version
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        conn.request("GET", path, headers=headers)
        resp = conn.getresponse()
        conn.close()
        return resp.status, resp.getheader("Location")

    def assertTarget(self, version, directory, client="192.0.2.1", branches=BRANCHES):
        for branch in branches:
            path = "/%s/sysupgrade/%s.manifest" % (branch, branch)
            status, location = self.get(path, version, client=client)
            self.assertEqual(status, 302, (version, branch))
            self.assertEqual(
                location,
                "https://firmware.ffmuc.net/%s/%s/sysupgrade/%s.manifest"
                % (directory, branch, branch),
                (version, branch),
            )


class RedirectDefaultTest(RedirectTest):
    def test_stable_flips_to_parker(self):
        for version in ["v2023.8.1", "v2024.3.1-next", "v2025.1.0", "v2026.11.3"]:
            self.assertTarget(version, PARKER, branches=["stable"])

    def test_testing_and_experimental_stay_on_classic(self):
        for version in ["v2023.8.1", "v2024.3.1-next", "v2025.1.0", "v2026.11.3"]:
            self.assertTarget(version, CLASSIC, branches=["testing", "experimental"])

    def test_main_and_next_unchanged(self):
        self.assertTarget("v2026.11.3-next", "gluon-next")
        self.assertTarget("v2026.11.3-main", "gluon-main")

    def test_no_header(self):
        self.assertTarget(None, "gluon-v2021.1.x")

    def test_parker(self):
        self.assertTarget("v2026.11.2-parker11", PARKER)
        self.assertTarget("v2026.11.2-parker12", PARKER)

    def test_parker_next(self):
        self.assertTarget("v2026.11.2-parker-next2", "gluon-v2026.1.x_v2025.1.x-parker")

    def test_browser_is_not_redirected(self):
        status, _ = self.get("/stable/", "v2026.11.2-parker11", agent="curl")
        self.assertNotEqual(status, 302)

    def test_parker_branch_paths_are_not_redirected(self):
        for path in [
            "/parker/sysupgrade/parker.manifest",
            "/parker-next/sysupgrade/parker_next.manifest",
        ]:
            for version in [
                "v2026.11.2-parker11",
                "v2026.11.2-parker-next2",
                "v2026.11.3",
            ]:
                status, _ = self.get(path, version)
                self.assertNotEqual(status, 302, (path, version))


class UnknownHostTest(RedirectTest):
    def test_unknown_ffmuc_names_go_to_homepage(self):
        for host in ["excalidraw.ffmuc.net", "A.FFMUC.NET", "a.b.ffmuc.net:80"]:
            for path in ["/", "/stable/", "/x/y.bin"]:
                status, location = self.get(path, host=host)
                self.assertEqual((status, location), (302, "https://ffmuc.net/"), host)

    def test_firmware_and_literals_are_served(self):
        for host in [
            "firmware.ffmuc.net",
            "firmware.ffmuc.net:80",
            "FIRMWARE.ffmuc.net",
            "5.1.66.255",
            "185.150.99.255",
            "[2001:678:e68:f000::]",
            "[2001:678:ed0:f000::]",
            "[fdef:ffc0:4fff::130]",
            "example.org",
            "ffmuc.net.evil.example",
        ]:
            status, _ = self.get("/", host=host)
            self.assertEqual(status, 200, host)

    def test_missing_host_is_served(self):
        with socket.create_connection(("127.0.0.1", self.port), timeout=5) as c:
            c.sendall(b"GET / HTTP/1.0\r\n\r\n")
            self.assertTrue(c.recv(64).startswith(b"HTTP/1.1 200"))

    def test_infrastructure_zones_and_acme_are_served(self):
        for host in ["webfrontend05.ext.ffmuc.net", "x.in.ffmuc.net", "y.ov.ffmuc.net"]:
            status, _ = self.get("/", host=host)
            self.assertEqual(status, 200, host)
        status, _ = self.get("/.well-known/acme-challenge/tok", host="a.ffmuc.net")
        self.assertEqual(status, 404)

    def test_autoupdater_on_literal_is_still_redirected_to_branch(self):
        status, location = self.get(
            "/stable/sysupgrade/stable.manifest", "v2026.11.3", host="5.1.66.255"
        )
        self.assertEqual(status, 302)
        self.assertTrue(location.startswith("https://5.1.66.255/gluon-"))


class RedirectExcludeTest(RedirectTest):
    exclude = [{"hostname": "excluded", "addresses": [EXCLUDE_ADDRESS, EXCLUDE_PREFIX]}]

    def test_excluded_address_stays_on_classic(self):
        for version in ["v2026.11.3", "v2023.8.1", "v2024.3.1-next"]:
            self.assertTarget(version, CLASSIC, client=EXCLUDE_ADDRESS)

    def test_excluded_prefix_stays_on_classic(self):
        self.assertTarget(
            "v2026.11.3", CLASSIC, client="2001:db8:10a::abcd", branches=["stable"]
        )
        self.assertTarget(
            "v2026.11.3", PARKER, client="2001:db8:10b::1", branches=["stable"]
        )

    def test_other_clients_flip_on_stable_only(self):
        for client in ["192.0.2.1", "2001:db8:109::2"]:
            self.assertTarget("v2026.11.3", PARKER, client=client, branches=["stable"])
            self.assertTarget(
                "v2026.11.3",
                CLASSIC,
                client=client,
                branches=["testing", "experimental"],
            )

    def test_excluded_without_upgrade_path_stays(self):
        self.assertTarget(None, "gluon-v2021.1.x", client=EXCLUDE_ADDRESS)
        self.assertTarget(
            "v2022.10.1", "gluon-v2023.1.x_v2021.1.x", client=EXCLUDE_ADDRESS
        )
        self.assertTarget("v2026.11.3-next", "gluon-next", client=EXCLUDE_ADDRESS)
        self.assertTarget("v2026.11.3-main", "gluon-main", client=EXCLUDE_ADDRESS)

    def test_excluded_parker_next_stays(self):
        self.assertTarget(
            "v2026.11.2-parker-next2",
            "gluon-v2026.1.x_v2025.1.x-parker",
            client=EXCLUDE_ADDRESS,
        )


class ErxBlockedTest(RedirectTest):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        for target in (CLASSIC, PARKER):
            sysupgrade_dir = os.path.join(cls.tmp, target, "stable", "sysupgrade")
            os.makedirs(sysupgrade_dir, exist_ok=True)
            for name in (
                "gluon-ffmuc-v2026.11.2-ubiquiti-edgerouter-x-sysupgrade.bin",
                "gluon-ffmuc-v2026.11.2-ubiquiti-edgerouter-x-sfp-sysupgrade.bin",
                "gluon-ffmuc-v2026.11.2-ubiquiti-unifi-6-lite-sysupgrade.bin",
            ):
                with open(os.path.join(sysupgrade_dir, name), "wb") as f:
                    f.write(b"ok")

    def test_erx_on_v2023_blocked_on_classic_and_parker(self):
        for target in (CLASSIC, PARKER):
            for suffix in ("", "-sfp"):
                path = (
                    "/%s/stable/sysupgrade/"
                    "gluon-ffmuc-v2026.11.2-ubiquiti-edgerouter-x%s-sysupgrade.bin"
                    % (target, suffix)
                )
                for version in (
                    "v2023.8.1",
                    "v2024.1.0",
                    "v2024.3.1-next",
                    "v2025.1.0",
                ):
                    status, _ = self.get(path, version)
                    self.assertEqual(status, 409, (target, suffix, version))

    def test_erx_on_v2025_and_parker_allowed(self):
        for target in (CLASSIC, PARKER):
            for suffix in ("", "-sfp"):
                path = (
                    "/%s/stable/sysupgrade/"
                    "gluon-ffmuc-v2026.11.2-ubiquiti-edgerouter-x%s-sysupgrade.bin"
                    % (target, suffix)
                )
                for version in ("v2026.11.3", "v2026.11.2-parker12"):
                    status, _ = self.get(path, version)
                    self.assertEqual(status, 200, (target, suffix, version))

    def test_other_models_not_blocked_on_v2023(self):
        for target in (CLASSIC, PARKER):
            path = (
                "/%s/stable/sysupgrade/"
                "gluon-ffmuc-v2026.11.2-ubiquiti-unifi-6-lite-sysupgrade.bin" % target
            )
            status, _ = self.get(path, "v2023.8.1")
            self.assertEqual(status, 200, target)


del RedirectTest


if __name__ == "__main__":
    unittest.main()
