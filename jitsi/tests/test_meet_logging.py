"""Offline request/log tests. Run with python3 -m unittest discover -s jitsi/tests."""

import http.client
import json
from pathlib import Path
import re
import shutil
import socket
import subprocess
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parents[2]
HAPROXY = shutil.which("haproxy")
NGINX = shutil.which("nginx") or (
    "/usr/sbin/nginx" if Path("/usr/sbin/nginx").exists() else None
)


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def between(text, start, end):
    return text.split(start, 1)[1].split(end, 1)[0]


def complete_lines(path):
    # The daemon may still be writing the last line, so it only counts once terminated.
    return path.read_bytes().split(b"\n")[:-1]


class LogChecks:
    def request_log(self, target, host="meet.ffmuc.net", port=None, connection=None):
        count = len(self.entries())
        conn = connection or http.client.HTTPConnection(
            "127.0.0.1", port or self.port, timeout=3
        )
        conn.request(
            "GET",
            target,
            headers={
                "Host": host,
                "Referer": "https://embedding.invalid/PRIVATE_REFERER?jwt=REFERER_TOKEN",
                "User-Agent": "meet-log-test",
            },
        )
        response = conn.getresponse()
        response.read()
        if connection is None:
            conn.close()
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            entries = self.entries()
            if len(entries) > count:
                return entries[-1]
            time.sleep(0.01)
        self.fail(f"No access log for {target}: {self.log.read_text()}")

    def entries(self):
        entries = []
        for line in complete_lines(self.log):
            if line.startswith(b"{"):
                entries.append(json.loads(line))
        return entries

    def assert_private(self, entry, room):
        self.assertEqual(entry["meet_room"], room or "")
        self.assertEqual(entry["remote_addr"], "127.0.0.0")
        other = json.dumps({k: v for k, v in entry.items() if k != "meet_room"})
        for private in (
            "JWT_SECRET",
            "HOST_SECRET",
            "SHARE_SECRET",
            "PRIVATE_REFERER",
            "REFERER_TOKEN",
            "UNRELATED_QUERY",
        ):
            self.assertNotIn(private, json.dumps(entry))
        if room:
            self.assertNotIn(room, other)
        self.assertIn(entry["http_referer"], ("", "-"))

    def test_room_sources_and_privacy(self):
        for target, room in (
            ("/DebugRoom", "DebugRoom"),
            ("/DebugRoom?jwt=JWT_SECRET&other=UNRELATED_QUERY", "DebugRoom"),
            ("/DebugRoom?room=UNRELATED_QUERY&jwt=JWT_SECRET", "DebugRoom"),
            ("/http-bind?room=DebugRoom&jwt=JWT_SECRET", "DebugRoom"),
            ("/xmpp-websocket?jwt=JWT_SECRET&room=DebugRoom", "DebugRoom"),
            ("/tenant/http-bind?room=DebugRoom&jwt=JWT_SECRET", "DebugRoom"),
            (
                "/tenant/xmpp-websocket?room=DebugRoom&other=UNRELATED_QUERY",
                "DebugRoom",
            ),
            ("/Gr%C3%BC%C3%9Fe%20Room?jwt=JWT_SECRET", "Gr%C3%BC%C3%9Fe%20Room"),
            ("/http-bind?room=Gr%C3%BC%C3%9Fe%20Room", "Gr%C3%BC%C3%9Fe%20Room"),
            ("/Quote%22Room?jwt=JWT_SECRET", "Quote%22Room"),
            ("/My!$()*+,=@Room", "My!$()*+,=@Room"),
            ("/http-bind?room=My!$()*+,=@Room", "My!$()*+,=@Room"),
            ("/http-bind?room=Plus+Room", "Plus+Room"),
            ("/http-bind?room=FirstRoom&room=SecondRoom", "FirstRoom"),
            ("/http-bind?ROOM=DebugRoom&jwt=JWT_SECRET", "DebugRoom"),
            (
                "/http-bind?jwt=JWT_SECRET;room=DebugRoom;other=UNRELATED_QUERY",
                "DebugRoom",
            ),
            ("/http-bind?room=DebugRoom;jwt=JWT_SECRET", "DebugRoom"),
            ("/" + "r" * 256, "r" * 256),
            ("/http-bind?room=" + "%41" * 256, "%41" * 256),
        ):
            with self.subTest(target=target):
                self.assert_private(self.request_log(target), room)

    def test_non_room_requests(self):
        for target in (
            "/",
            "/config.js?room=UNRELATED_QUERY&jwt=JWT_SECRET",
            "/external_api.js",
            "/index.html",
            "/favicon.ico",
            "/robots.txt",
            "/healthz",
            "/about/health",
            "/static/asset.js?jwt=JWT_SECRET",
            "/reserve",
            "/reserve/api/rooms?room=UNRELATED_QUERY&jwt=JWT_SECRET",
            "/reserve/h/HOST_SECRET?jwt=JWT_SECRET",
            "/reserve/s/SHARE_SECRET?jwt=JWT_SECRET",
            "/reserve/http-bind?room=UNRELATED_QUERY",
            "/static/http-bind?room=UNRELATED_QUERY",
            "/libs/xmpp-websocket?room=UNRELATED_QUERY",
            "/http-bind",
            "/xmpp-websocket?room=",
            "/tenant/http-bind",
            "/tenant/xmpp-websocket",
            "/http-bind?notroom=UNRELATED_QUERY",
            "/http-bind/extra?room=UNRELATED_QUERY",
            "/http-bind?room=&room=SecondRoom",
            "/http-bind?room=bad%&jwt=JWT_SECRET",
            "/colibri-ws/jvb1/connection?jwt=JWT_SECRET",
            "/http-bind?room=bad%2Fname",
            "/http-bind?room=bad%26jwt%3Dtoken",
            "/http-bind?room=bad%0Aname",
            "/Bad%ZZRoom",
            "/reserve%2Fh%2FHOST_SECRET",
            "/" + "r" * 257,
            "/http-bind?room=" + "%41" * 257,
        ):
            with self.subTest(target=target):
                self.assert_private(self.request_log(target), "")

    def test_no_room_carryover_on_keepalive(self):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=3)
        try:
            self.assert_private(
                self.request_log("/DebugRoom", connection=conn), "DebugRoom"
            )
            first_socket = conn.sock
            self.assertIsNotNone(first_socket)
            self.assert_private(self.request_log("/http-bind", connection=conn), "")
            self.assertIs(conn.sock, first_socket)
        finally:
            conn.close()

    def test_other_hosts_have_no_room(self):
        for host in ("other.invalid", "meetpad.ffmuc.net", "meet.ffmuc.net.evil"):
            with self.subTest(host=host):
                self.assertEqual(
                    self.request_log("/DebugRoom?room=DebugRoom", host)["meet_room"],
                    "",
                )

    def test_explicit_https_host_port(self):
        self.assert_private(
            self.request_log("/DebugRoom?jwt=JWT_SECRET", "meet.ffmuc.net:443"),
            "DebugRoom",
        )


class DaemonTest(unittest.TestCase):
    def check_config(self, command):
        result = subprocess.run(command, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def start_daemon(self, command):
        self.output = self.log.open("w")
        self.addCleanup(self.output.close)
        self.process = subprocess.Popen(
            command, stdout=self.output, stderr=subprocess.STDOUT
        )
        self.addCleanup(self.stop_daemon)
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if self.process.poll() is not None:
                self.fail(self.log.read_text())
            try:
                with socket.create_connection(("127.0.0.1", self.port), timeout=0.1):
                    return
            except OSError:
                time.sleep(0.02)
        self.fail(f"Daemon did not start: {self.log.read_text()}")

    def stop_daemon(self):
        if self.process.poll() is None:
            self.process.terminate()
        self.process.wait(timeout=5)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)
        self.port = free_port()
        self.log = self.path / "access.log"
        self.log.touch()


@unittest.skipUnless(HAPROXY, "haproxy not installed")
class HAProxyLogTest(LogChecks, DaemonTest):
    def setUp(self):
        super().setUp()
        source = (ROOT / "haproxy/haproxy.cfg").read_text()
        log_format = re.search(r"^    log-format .*$", source, re.M)[0]
        captures = {}
        for frontend in ("http-in", "https-in"):
            section = source.split(f"frontend {frontend}\n", 1)[1].split(
                "\nfrontend ", 1
            )[0]
            captures[frontend] = (
                "\n".join(
                    line
                    for line in section.splitlines()
                    if line.strip().startswith(
                        (
                            "capture request header ",
                            "http-request capture ",
                            "http-request set-var(txn.src_masked) ",
                        )
                    )
                )
                + "\n"
            )
        privacy = "    acl is_meet " + between(
            source, "    acl is_meet ", "    acl is_matrix "
        )
        self.http_port = free_port()
        config = (
            "global\n    log stdout len 8000 format raw local0\n"
            "defaults\n    mode http\n    log global\n    option dontlognull\n"
            "    timeout connect 1s\n    timeout client 3s\n    timeout server 3s\n"
            + log_format
            + "\n"
            "frontend https-in\n"
            f"    bind 127.0.0.1:{self.port}\n"
            "    http-request set-var(txn.log_uri) url\n"
            + privacy
            + "    acl is_meetpad hdr(host) -i meetpad.ffmuc.net meetpad.ffmuc.net:443\n"
            "    http-request set-var(txn.log_uri) str(/-) if is_meetpad\n"
            + captures["https-in"]
            + "    http-request return status 200 content-type text/plain string ok\n"
            "frontend http-in\n"
            f"    bind 127.0.0.1:{self.http_port}\n"
            "    http-request set-var(txn.log_uri) url\n"
            + "\n".join(
                line
                for line in source.splitlines()
                if "set-var(txn.log_uri) str(/-) if { hdr(host)" in line
            )
            + "\n"
            + captures["http-in"]
            + "    http-request return status 301\n"
        )
        conf = self.path / "haproxy.cfg"
        conf.write_text(config)
        self.check_config([HAPROXY, "-c", "-f", str(conf)])
        self.start_daemon([HAPROXY, "-db", "-f", str(conf)])

    def test_http_redirect_does_not_log_raw_path_or_referer(self):
        for target in ("/DebugRoom?jwt=JWT_SECRET", "/reserve/h/HOST_SECRET"):
            entry = self.request_log(target, port=self.http_port)
            self.assert_private(entry, "")
            self.assertNotIn("DebugRoom", json.dumps(entry))

    def test_unrelated_host_logging_unchanged(self):
        entry = self.request_log("/ordinary?query=value", "other.invalid")
        self.assertEqual(entry["http_uri"], "/ordinary?query=value")
        self.assertIn("PRIVATE_REFERER", entry["http_referer"])


@unittest.skipUnless(NGINX, "nginx not installed")
class NginxLogTest(LogChecks, DaemonTest):
    def setUp(self):
        super().setUp()
        domain = (ROOT / "jitsi/nginx/domains/meet.ffmuc.net.conf").read_text()
        rewrites = between(
            domain, "    # websockets for subdomains", "    # Shared documents"
        )
        config = (
            f"pid {self.path}/nginx.pid;\nerror_log stderr;\nevents {{}}\nhttp {{\n"
            f"client_body_temp_path {self.path}/body;\n"
            f"proxy_temp_path {self.path}/proxy;\n"
            f"fastcgi_temp_path {self.path}/fastcgi;\n"
            f"uwsgi_temp_path {self.path}/uwsgi;\n"
            f"scgi_temp_path {self.path}/scgi;\n"
            + (ROOT / "jitsi/nginx/files/log_json.conf").read_text()
            + f"\naccess_log {self.path}/json.log json_anonym;\n"
            "server {\n"
            f"listen 127.0.0.1:{self.port};\nroot {self.path};\nindex index.html;\n"
            "location = /http-bind { return 200; }\n"
            "location = /xmpp-websocket { return 200; }\n" + rewrites + "\n}\n}\n"
        )
        (self.path / "index.html").write_text("ok")
        conf = self.path / "nginx.conf"
        conf.write_text(config)
        self.check_config([NGINX, "-t", "-p", str(self.path), "-c", str(conf)])
        self.start_daemon(
            [
                NGINX,
                "-p",
                str(self.path),
                "-c",
                str(conf),
                "-g",
                "daemon off; master_process off;",
            ]
        )

    def entries(self):
        log = self.path / "json.log"
        return (
            [json.loads(line) for line in complete_lines(log)] if log.exists() else []
        )
