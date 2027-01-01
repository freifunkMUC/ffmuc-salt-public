"""Limits per source: marked always, refused only when switched on (haproxy:limits)."""

import http.client
import http.server
from pathlib import Path
import re
import socket
import subprocess
import tempfile
import threading
import time
import unittest

import test_access_rules as rules

KEY = "netbox:config_context:haproxy:limits"
NAMES = ("conn", "new", "web", "broker", "login", "token", "portal", "meet")
# 127.0.0.0/8 counts as our own range; the test takes it out and exempts one address instead
EXEMPT = "127.0.0.9"
RENDER = rules.render


def render(context):
    original = rules.jinja2.Environment

    class Env(original):
        def from_string(self, source, *args, **kwargs):
            template = super().from_string(source, *args, **kwargs)
            inner = template.render

            def patched(salt, grains):
                get = salt["config.get"]
                salt["config.get"] = lambda key, default="": (
                    context if key == KEY else get(key, default)
                )
                return inner(salt=salt, grains=grains)

            template.render = patched
            return template

    rules.jinja2.Environment = Env
    try:
        return RENDER()
    finally:
        rules.jinja2.Environment = original


def low(enforce, **limits):
    context = {
        name: {"limit": limits.get(name, 100000), "enforce": enforce} for name in NAMES
    }
    context["exempt"] = [EXEMPT]
    return context


class Slow(rules.Upstream):
    def do_GET(self):
        if "hold=" in self.path:
            time.sleep(1.5)
        if "unauthorized" in self.path:
            self.send_response(401)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        self.reply()

    do_POST = do_GET


@unittest.skipUnless(rules.jinja2, "jinja2 missing")
class Render(unittest.TestCase):
    def test_nothing_is_refused_by_default(self):
        config = render({})
        self.assertIn("set-var(txn.rl_over)", config)
        refusing = [
            line
            for line in config.splitlines()
            if re.search(r"deny_status (429|503).*(sc_conn|txn.rl_skip)", line)
            or re.search(r"deny_status (429|503).*sc_http_req_rate\(5\)", line)
        ]
        self.assertEqual(refusing, [])

    def test_override_and_string_is_not_true(self):
        config = render({"web": {"limit": 1234, "enforce": "false"}})
        self.assertIn("sc_http_req_rate(4) gt 1234", config)
        self.assertNotRegex(config, r"deny_status 429[^\n]*gt 1234")


class Running(unittest.TestCase):
    enforce = False
    LIMITS = {"web": 20, "broker": 3, "login": 2, "token": 2, "portal": 2, "meet": 2}

    @classmethod
    def setUpClass(cls):
        if not (rules.HAPROXY and rules.jinja2):
            raise unittest.SkipTest("haproxy or jinja2 not installed")
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        path = Path(tmp.name)
        upstream = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Slow)
        cls.addClassCleanup(upstream.server_close)
        cls.addClassCleanup(upstream.shutdown)
        threading.Thread(target=upstream.serve_forever, daemon=True).start()
        cls.port = rules.free_port()
        cls.socket = str(path / "admin.sock")
        text = render(low(cls.enforce, **cls.LIMITS)).replace("127.0.0.0/8 ", "")
        # the harness renders the file itself, hand it this text
        rules.render = lambda: text
        try:
            config = rules.test_config(path, cls.port, upstream.server_port)
        finally:
            rules.render = RENDER
        config = re.sub(
            r"(?m)^(frontend https-in\n)",
            r"\1    http-after-response set-header x-over %[var(txn.rl_over)]\n",
            config,
        )
        conf = path / "haproxy.cfg"
        conf.write_text(config)
        check = subprocess.run(
            [rules.HAPROXY, "-c", "-f", str(conf)], capture_output=True, text=True
        )
        if check.returncode:
            raise AssertionError(check.stdout + check.stderr)
        process = subprocess.Popen(
            [rules.HAPROXY, "-db", "-f", str(conf)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        cls.addClassCleanup(process.wait, 5)
        cls.addClassCleanup(process.terminate)
        deadline = time.monotonic() + 5
        while True:
            try:
                socket.create_connection(("127.0.0.1", cls.port), timeout=0.1).close()
                return
            except OSError:
                if time.monotonic() > deadline:
                    raise
                time.sleep(0.02)

    def get(self, host, target, source, body=None):
        conn = http.client.HTTPConnection(
            "127.0.0.1", self.port, timeout=5, source_address=(source, 0)
        )
        try:
            conn.request(
                "POST" if body else "GET", target, body=body, headers={"Host": host}
            )
            response = conn.getresponse()
            response.read()
            return response.status, response.headers.get("x-over")
        finally:
            conn.close()

    def many(self, count, *args, **kwargs):
        return [self.get(*args, **kwargs) for _ in range(count)]

    def parallel(self, count, host, target, source):
        results = []
        threads = [
            threading.Thread(
                target=lambda: results.append(self.get(host, target, source))
            )
            for _ in range(count)
        ]
        for thread in threads:
            thread.start()
            time.sleep(0.1)
        for thread in threads:
            thread.join()
        return results

    def check_over(self, results, name, status):
        self.assertEqual(results[0], (200, results[0][1]))
        if self.enforce:
            self.assertEqual(results[-1][0], status)
        else:
            self.assertEqual({code for code, _ in results}, {200})
        self.assertEqual(results[-1][1], name)

    def test_web(self):
        results = self.many(30, "other.invalid", "/", "127.0.0.3")
        self.check_over(results, "web", 429)
        self.assertEqual(results[19][0], 200)

    def test_exempt_dns_and_meet_are_left_alone(self):
        for host, target, source in (
            ("other.invalid", "/", EXEMPT),
            ("doh.ffmuc.net", "/dns-query?dns=AAAB", "127.0.0.4"),
            ("meet.ffmuc.net", "/Room", "127.0.0.5"),
        ):
            with self.subTest(host=host, source=source):
                results = self.many(30, host, target, source)
                self.assertEqual({code for code, _ in results}, {200})
                self.assertFalse(results[-1][1])

    def test_broker_answers_503(self):
        results = self.many(5, "broker.ffmuc.net", "/api/v2/x", "127.0.0.6", body="{}")
        self.check_over(results, "broker", 503)

    def test_login_and_token(self):
        for source, name, target in (
            ("127.0.0.7", "login", "/realms/a/login-actions/authenticate"),
            ("127.0.0.8", "token", "/realms/a/protocol/openid-connect/token"),
        ):
            with self.subTest(name=name):
                results = self.many(4, "keycloak.ffmuc.net", target, source, body="a")
                self.check_over(results, name, 429)

    def test_portal_logins(self):
        for octet, host, target in (
            (20, "vpn-muc.ffmuc.net", "/signin/simpleauth"),
            (21, "uisp.ffmuc.net", "/nms/api/v2.1/user/login"),
            (22, "omada.ffmuc.net", "/0123abcd/api/v2/login"),
            (23, "uisp", "//nms/api/v2.1/user/%6Cogin/"),
        ):
            with self.subTest(target=target):
                source = f"127.0.0.{octet}"
                results = self.many(4, host, target, source, body="a")
                self.check_over(results, "portal", 429)
                self.assertFalse(results[1][1])

    def test_portal_leaves_devices_and_pages_alone(self):
        cases = (
            ("uisp.ffmuc.net", "/", None),
            ("uisp.ffmuc.net", "/nms/api/v2.1/devices", "a"),
            ("omada.ffmuc.net", "/0123abcd/api/v2/loginStatus", "a"),
            ("vpn-muc.ffmuc.net", "/signin/1", None),
            ("unifi.ffmuc.net", "/inform", "a"),
            ("silo.ffmuc.net", "/admin/", None),
            ("silo.ffmuc.net", "/api/admin/status", None),
            ("silo.ffmuc.net", "/hls/unauthorized", None),
            ("other.invalid", "/admin/unauthorized", None),
        )
        # one source each, so that the website limit does not answer instead
        for octet, (host, target, body) in enumerate(cases, 30):
            with self.subTest(host=host, target=target):
                results = self.many(5, host, target, f"127.0.0.{octet}", body=body)
                self.assertFalse(results[-1][1])
                self.assertNotEqual(results[-1][0], 429)

    def test_portal_counts_refused_stream_admin_logins(self):
        # the second name takes the way through nginx
        for octet, host in ((25, "silo.ffmuc.net"), (26, "silo.ffmuc.net.")):
            with self.subTest(host=host):
                results = self.many(5, host, "/admin/unauthorized", f"127.0.0.{octet}")
                codes = [code for code, _ in results]
                self.assertEqual(codes[:3], [401] * 3)
                self.assertEqual(codes[-1], 429 if self.enforce else 401)
                self.assertEqual(results[-1][1], "portal")

    def test_concurrent_meet_signalling(self):
        results = self.parallel(
            4, "meet.ffmuc.net", "/http-bind?room=a&hold=1", "127.0.0.10"
        )
        codes = sorted(code for code, _ in results)
        self.assertEqual(codes, [200, 200, 429, 429] if self.enforce else [200] * 4)
        self.assertIn("meet", [over for _, over in results])
        # finished requests free their slot
        self.assertEqual(
            self.get("meet.ffmuc.net", "/http-bind?room=a", "127.0.0.10")[0], 200
        )


class Enforced(Running):
    enforce = True


if __name__ == "__main__":
    unittest.main()
