"""Offline tests of the Matrix path rules. Run with python3 -m unittest discover -s haproxy/tests."""

import http.client
import http.server
from pathlib import Path
import re
import shutil
import socket
import subprocess
import tempfile
import threading
import time
import unittest

ROOT = Path(__file__).resolve().parents[2]
HAPROXY = shutil.which("haproxy")
NGINX = shutil.which("nginx") or (
    "/usr/sbin/nginx" if Path("/usr/sbin/nginx").exists() else None
)

ADMIN_PATHS = (
    "/_synapse/admin/v1/server_version",
    "/_synapse/admin/v2/users",
    "/_SYNAPSE/Admin/v2/users",
    "//_synapse/admin/v2/users",
    "/_synapse//admin/v2/users",
    "/%5Fsynapse/admin/v2/users",
    "/_synapse/%61dmin/v2/users",
    "/_synapse%2Fadmin/v2/users",
    "/./_synapse/admin/v2/users",
    "/_synapse/./admin/v2/users",
    "/_matrix/../_synapse/admin/v2/users",
    "/_matrix/%2e%2e/_synapse/admin/v2/users",
    "/_synapse/admin/v2/users/..%2F..%2F..%2F..%2F_matrix%2Fx",
    "/_synapse/mas/query_user",
    "/_synapse/metrics",
    "/_metrics",
    "/metrics",
    "/_matrix/client/v3/admin/whois/@a:example.org",
    "/_matrix/client/r0/admin/whois/@a:example.org",
    "/_matrix/client/unstable/admin/whois/@a:example.org",
    "/_matrix/client/v1/admin/suspend/@a:example.org",
    "/_matrix/client/v1/admin/lock/@a:example.org",
    "/_matrix/client/unstable/uk.timedout.msc4323/admin/suspend/@a:example.org",
    "/_matrix/client/v3/%61dmin/whois/@a:example.org",
    "/_matrix/client//v3/admin/whois/@a:example.org",
    "//_matrix/client/v3/admin/whois/@a:example.org",
    "/_matrix/client/v3/ADMIN/whois/@a:example.org",
)

# must not be caught by the admin rules
PUBLIC_PATHS = (
    "/_matrix/client/versions",
    "/_matrix/client/v3/login",
    "/_matrix/client/v3/rooms/%21a%3Aexample.org/state/m.room.name/",
    "/_matrix/client/v3/rooms/!a:example.org/state/m.x/admin",
    "/_matrix/client/v3/sync?filter=admin",
    "/.well-known/matrix/client",
)


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class DaemonTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name)
        self.port = free_port()

    def start_daemon(self, command):
        log = self.path / "daemon.log"
        output = log.open("w")
        self.addCleanup(output.close)
        process = subprocess.Popen(command, stdout=output, stderr=subprocess.STDOUT)

        def stop():
            process.terminate()
            process.wait(timeout=5)

        self.addCleanup(stop)
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if process.poll() is not None:
                self.fail(log.read_text())
            try:
                with socket.create_connection(("127.0.0.1", self.port), timeout=0.1):
                    return
            except OSError:
                time.sleep(0.02)
        self.fail(f"Daemon did not start: {log.read_text()}")

    def status(self, target, host):
        """Send the request target exactly as written."""
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=3)
        try:
            conn.putrequest("GET", target, skip_host=True)
            conn.putheader("Host", host)
            conn.endheaders()
            response = conn.getresponse()
            response.read()
            return response.status
        finally:
            conn.close()


@unittest.skipUnless(HAPROXY, "haproxy not installed")
class HAProxyMatrixPathTest(DaemonTest):
    def setUp(self):
        super().setUp()
        source = (ROOT / "haproxy/haproxy.cfg").read_text()
        rules = source.split("    # matrix: only client", 1)[1]
        rules = (
            "    # matrix: only client" + rules.split("    # end matrix path rules")[0]
        )
        config = (
            "defaults\n    mode http\n"
            "    timeout connect 1s\n    timeout client 3s\n    timeout server 3s\n"
            "frontend https-in\n"
            f"    bind 127.0.0.1:{self.port}\n"
            + re.search(r"^    acl is_matrix hdr.*$", source, re.M)[0]
            + "\n"
            + rules
            + "    http-request return status 200\n"
        )
        conf = self.path / "haproxy.cfg"
        conf.write_text(config)
        check = subprocess.run(
            [HAPROXY, "-c", "-f", str(conf)], capture_output=True, text=True
        )
        self.assertEqual(check.returncode, 0, check.stdout + check.stderr)
        self.start_daemon([HAPROXY, "-db", "-f", str(conf)])

    def test_admin_paths_are_hidden(self):
        for host in ("matrix.ffmuc.net", "MATRIX.ffmuc.net:443"):
            for target in ADMIN_PATHS + (
                "/_tuwunel/server_version",
                "/_tuwunel/local_user_count",
            ):
                with self.subTest(host=host, target=target):
                    self.assertEqual(self.status(target, host), 404)

    def test_public_paths(self):
        for target in PUBLIC_PATHS + (
            "/",
            "/_tuwunel/sso/callback/x?code=y",
            "/_tuwunel/oidc/authorize",
            "/_matrix/federation/v1/version",
            "/_synapse/client/oidc/callback?code=x",
            "/auth/",
            "/hookshot/abc",
            "/.well-known/security.txt",
        ):
            with self.subTest(target=target):
                self.assertEqual(self.status(target, "matrix.ffmuc.net"), 200)

    def test_other_hosts_unaffected(self):
        self.assertEqual(self.status("/_synapse/admin/v2/users", "other.invalid"), 200)


@unittest.skipUnless(NGINX, "nginx not installed")
class SynapseRouterPathTest(DaemonTest):
    def setUp(self):
        super().setUp()

        class Upstream(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def log_message(self, *args):
                pass

        upstream = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Upstream)
        self.addCleanup(upstream.server_close)
        self.addCleanup(upstream.shutdown)
        threading.Thread(target=upstream.serve_forever, daemon=True).start()

        router = ROOT / "stacks/docker07/synapse-poc/config/router.conf"
        server = router.read_text().replace(
            "listen 8080;", f"listen 127.0.0.1:{self.port};"
        )
        address = f"127.0.0.1:{upstream.server_port}"
        for name in ("synapse:8008", "mas:8080", "hookshot:9000"):
            server = server.replace(name, address)
        conf = self.path / "nginx.conf"
        conf.write_text(
            f"pid {self.path}/nginx.pid;\nerror_log stderr;\nevents {{}}\nhttp {{\n"
            + "".join(
                f"{kind}_temp_path {self.path}/{kind};\n"
                for kind in ("client_body", "proxy", "fastcgi", "uwsgi", "scgi")
            )
            + server
            + "\n}\n"
        )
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

    def test_admin_paths_are_not_forwarded(self):
        for target in ADMIN_PATHS:
            with self.subTest(target=target):
                # 400: nginx refuses paths that leave the root
                self.assertIn(self.status(target, "syn-poc.ffmuc.net"), (400, 404))

    def test_public_paths(self):
        for target in PUBLIC_PATHS + (
            "/_synapse/client/oidc/callback?code=x",
            "/auth/",
            "/health",
            "/hookshot/abc?x=1",
        ):
            with self.subTest(target=target):
                self.assertEqual(self.status(target, "syn-poc.ffmuc.net"), 200)


if __name__ == "__main__":
    unittest.main()
