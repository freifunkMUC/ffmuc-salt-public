"""Offline tests of the access rules of https-in. Run with python3 -m unittest discover -s haproxy/tests."""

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

try:
    import jinja2
except ImportError:
    jinja2 = None

ROOT = Path(__file__).resolve().parents[2]
HAPROXY = shutil.which("haproxy")
# 127.0.0.1 is a public client here, 127.0.0.2 an admin source
ADMIN = "127.0.0.2"


class Upstream(http.server.BaseHTTPRequestHandler):
    """Echoes what arrived, to show that requests are forwarded unchanged."""

    def reply(self):
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        self.send_response(200)
        # self.path collapses leading slashes
        self.send_header("X-Path", self.requestline.split()[1])
        self.send_header("Content-Length", "0")
        self.end_headers()

    do_GET = do_POST = reply

    def log_message(self, *args):
        pass


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def render():
    values = {
        "netbox:site:name": "MUC01",
        "netbox:config_context:haproxy:admin_networks": [ADMIN + "/32"],
        "netbox:config_context:haproxy:flow_addresses": [
            "198.51.100.9",
            "2001:db8:1225::/64",
        ],
    }
    salt = {
        "config.get": lambda key, default="": values.get(key, default),
        "pillar.get": lambda key, default="": default,
        "mine.get": lambda *args, **kwargs: {},
    }
    env = jinja2.Environment(
        loader=jinja2.FileSystemLoader(str(ROOT)), extensions=["jinja2.ext.do"]
    )
    return env.from_string((ROOT / "haproxy/haproxy.cfg").read_text()).render(
        salt=salt, grains={"id": "web01.example", "num_cpus": 1}
    )


def test_config(directory, port, upstream_port):
    """https-in and all backends of the real file, without TLS and with one upstream."""
    rendered = render()
    sections = re.split(r"(?m)^(?=\S)", rendered)
    # body rules depend on the buffer size
    bufsize = re.search(r"(?m)^\s*tune[.]bufsize .*$", rendered)[0]
    counters = re.search(r"(?m)^\s*tune[.]stick-counters .*$", rendered)[0]
    config = [
        f"global\n    localpeer web01.example\n{bufsize}\n{counters}\n"
        f"    stats socket {directory}/admin.sock level admin\n",
        "defaults\n    mode http\n"
        "    timeout connect 1s\n    timeout client 3s\n    timeout server 3s\n",
    ]
    for section in sections:
        if section.startswith("peers local"):
            config.append(
                section.replace("127.0.0.1:10000", f"127.0.0.1:{free_port()}")
            )
        elif section.startswith("frontend https-in"):
            section = re.sub(r"(?m)^\s*bind .*\n", "", section)
            config.append(section.replace("\n", f"\n    bind 127.0.0.1:{port}\n", 1))
        elif section.startswith("backend "):
            section = re.sub(
                r"(?m)^\s*(option httpchk|http-check|default-server|stick on|balance|hash-type).*\n",
                "",
                section,
            )
            section = re.sub(
                r"(?m)^(\s*server \S+) .*$", rf"\1 127.0.0.1:{upstream_port}", section
            )
            # backends filled from the Salt mine have no server here
            if not re.search(r"(?m)^\s*(server|http-request deny$)", section):
                section += f"    server stub 127.0.0.1:{upstream_port}\n"
            config.append(section)
    text = "\n".join(config) + "\n"
    for name in re.findall(r"/etc/haproxy/maps/(\S+\.map)", text):
        (directory / name).write_text("")
    text = text.replace("/etc/haproxy/maps/", f"{directory}/")
    return text.replace("/etc/haproxy/responses/", f"{ROOT}/haproxy/files/")


@unittest.skipUnless(HAPROXY and jinja2, "haproxy or jinja2 not installed")
class AccessRuleTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        path = Path(tmp.name)
        upstream = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Upstream)
        cls.addClassCleanup(upstream.server_close)
        cls.addClassCleanup(upstream.shutdown)
        threading.Thread(target=upstream.serve_forever, daemon=True).start()
        cls.port = free_port()
        cls.socket = str(path / "admin.sock")
        conf = path / "haproxy.cfg"
        conf.write_text(test_config(path, cls.port, upstream.server_port))
        check = subprocess.run(
            [HAPROXY, "-c", "-f", str(conf)], capture_output=True, text=True
        )
        if check.returncode:
            raise AssertionError(check.stdout + check.stderr)
        log = (path / "haproxy.log").open("w")
        cls.addClassCleanup(log.close)
        process = subprocess.Popen(
            [HAPROXY, "-db", "-f", str(conf)], stdout=log, stderr=subprocess.STDOUT
        )
        cls.addClassCleanup(process.wait, 5)
        cls.addClassCleanup(process.terminate)
        deadline = time.monotonic() + 5
        while True:
            try:
                socket.create_connection(("127.0.0.1", cls.port), timeout=0.1).close()
                # the admin socket appears about 1 ms after the TCP port
                with socket.socket(socket.AF_UNIX) as sock:
                    sock.connect(cls.socket)
                return
            except OSError:
                if time.monotonic() > deadline or process.poll() is not None:
                    raise AssertionError((path / "haproxy.log").read_text())
                time.sleep(0.02)

    def request(self, host, target, body=None, headers=None, source="127.0.0.1"):
        """Send the request target exactly as written."""
        body = body.encode() if isinstance(body, str) else body
        conn = http.client.HTTPConnection(
            "127.0.0.1", self.port, timeout=5, source_address=(source, 0)
        )
        try:
            conn.putrequest(
                "POST" if body is not None else "GET", target, skip_host=True
            )
            conn.putheader("Host", host)
            for name, value in (headers or {}).items():
                conn.putheader(name, value)
            if body is not None:
                conn.putheader("Content-Length", str(len(body)))
            conn.endheaders(body)
            response = conn.getresponse()
            response.read()
            return response.status, response.headers.get("X-Path")
        finally:
            conn.close()

    def table(self, name):
        """Entries of a stick table: key -> counters."""
        with socket.socket(socket.AF_UNIX) as sock:
            sock.connect(self.socket)
            sock.sendall(f"show table {name}\n".encode())
            text = sock.makefile().read()
        return {
            key: {
                field.split("(")[0]: int(value)
                for field, value in re.findall(r" (\w+(?:\(\d+\))?)=(\d+)", rest)
                if field not in ("use", "exp", "shard")
            }
            for key, rest in re.findall(r"key=(\S+)(.*)", text)
        }

    def clear(self, name):
        with socket.socket(socket.AF_UNIX) as sock:
            sock.connect(self.socket)
            sock.sendall(f"clear table {name}\n".encode())
            sock.recv(64)

    def test_counting_refuses_nothing(self):
        for name in ("st_web", "st_broker", "st_login", "st_token"):
            self.clear(name)
        source = "::ffff:127.0.0.3"
        for host, target, body in (
            ("broker.ffmuc.net", "/api/v2/wg/key/exchange", "{}"),
            (
                "keycloak.ffmuc.net",
                "/realms/ffmuc/login-actions/authenticate?x=1",
                "a=b",
            ),
            ("keycloak.ffmuc.net", "/realms/ffmuc/protocol/openid-connect/token", "a"),
        ):
            statuses = {
                self.request(host, target, body, source="127.0.0.3")[0]
                for _ in range(400)
            }
            self.assertEqual(statuses, {200})
        self.assertEqual(self.table("st_broker")[source]["http_req_rate"], 400)
        self.assertEqual(self.table("st_login")[source]["http_req_rate"], 400)
        self.assertEqual(self.table("st_token")[source]["http_req_rate"], 400)
        self.assertEqual(self.table("st_web")[source]["http_req_rate"], 1200)
        self.assertIn("conn_rate", self.table("st_conn")[source])

    def test_counting_paths(self):
        for name in ("st_web", "st_login", "st_token"):
            self.clear(name)
        self.request("doh.ffmuc.net", "/dns-query", "x", source="127.0.0.4")
        self.request("doh.ffmuc.net", "/?dns=AAABAAAB", source="127.0.0.4")
        self.request("keycloak.ffmuc.net", "/realms/ffmuc/account/", source="127.0.0.4")
        for path in ("//realms/ffmuc", "/realms/ffmuc/%70rotocol"):
            suffix = (
                "/openid-connect/token"
                if "%70" in path
                else "/login-actions/authenticate"
            )
            self.request("keycloak.ffmuc.net", path + suffix, "a", source="127.0.0.5")
        self.assertEqual(self.table("st_token")["::ffff:127.0.0.5"]["http_req_rate"], 1)
        self.assertEqual(self.table("st_login")["::ffff:127.0.0.5"]["http_req_rate"], 1)
        self.assertNotIn("::ffff:127.0.0.4", self.table("st_login"))
        self.assertNotIn("::ffff:127.0.0.4", self.table("st_token"))
        # only the account page is not a DoH query
        self.assertEqual(self.table("st_web")["::ffff:127.0.0.4"]["http_req_rate"], 1)

    def assert_denied(self, host, targets, **kwargs):
        for target in targets:
            with self.subTest(host=host, target=target):
                self.assertIn(self.request(host, target, **kwargs)[0], (403, 404))

    def assert_forwarded(self, host, targets, **kwargs):
        for target in targets:
            with self.subTest(host=host, target=target):
                self.assertEqual(self.request(host, target, **kwargs), (200, target))

    def test_node_maps_are_not_indexed(self):
        for host, expected in (
            ("map.ffmuc.net", "noindex, nofollow"),
            ("map.ffdon.net", "noindex, nofollow"),
            ("ffmuc.net", None),
        ):
            for path in ("/", "/data/meshviewer.json"):
                with self.subTest(host=host, path=path):
                    conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
                    conn.request("GET", path, headers={"Host": host})
                    response = conn.getresponse()
                    self.assertEqual(response.getheader("X-Robots-Tag"), expected)
                    conn.close()

    def test_meetpad(self):
        host = "meetpad.ffmuc.net"
        self.assert_denied(
            host,
            (
                "/health",
                "//health",
                "/%68ealth",
                "//admin",
                "/%61dmin",
                "/API/1",
                "/p/room/import",
                "/p/room//import",
                "/p/room/%69mport",
            ),
        )
        self.assert_forwarded(
            host, ("/p/room", "/socket.io/?EIO=4", "/p/room/export/txt")
        )

    def test_vaultwarden(self):
        admin = (
            "/admin",
            "//admin",
            "/%61dmin",
            "/%2561dmin",
            "/%2Fadmin",
            "/ADMIN",
            "/x/../admin",
            "/x/%2e%2e/admin",
            "/%61dmin/%zz",
            "/%61dmin/%",
            "/%00/../admin",
        )
        for host in ("vault.ffmuc.net", "VAULT.ffmuc.net:443", "vault.ffmuc.net."):
            self.assert_denied(host, admin)
        self.assert_forwarded(
            "vault.ffmuc.net",
            (
                "/",
                "/api/sync?excludeDomains=true",
                "/identity/connect/token",
                "/icons/example.org/icon.png",
                "/notifications/hub?access_token=a.b",
            ),
        )

    def test_firmware_signer(self):
        host = "firmware-signer.ffmuc.net"
        self.assert_denied(host, ("/", "/healthz", "/%76%31/manifests", "/x/v1/"))
        self.assert_forwarded(
            host, ("/v1/manifests", "/v1/manifest?path=a/sysupgrade/stable.manifest")
        )
        self.assertEqual(self.request(host, "/v1/signatures", "x" * 5000)[0], 413)
        statuses = [self.request(host, "/v1/signatures", "{}")[0] for _ in range(35)]
        self.assertEqual(statuses[0], 200)
        self.assertEqual(statuses[-1], 429)
        self.assertEqual(self.request(host, "/v1/%73ignatures", "{}")[0], 429)
        # reading goes on
        self.assert_forwarded(host, ("/v1/manifests",))

    def test_openwisp(self):
        login = (
            "/admin/login/",
            "//admin/login/",
            "/%61dmin/login/",
            "/admin//%6Cogin/",
            "/api/v1/users/token/",
            "/api/v1/users/%74oken/",
            "/accounts/password/reset/",
            "/api/v1/users/password/reset/",
        )
        self.assert_denied("openwisp.ffmuc.net", login, body="")
        self.assert_denied("openwisp-api.ffmuc.net", login, body="")
        self.assertEqual(self.request("openwisp.ffmuc.net", "/%61dmin/login/")[0], 302)
        for host in ("openwisp.ffmuc.net", "openwisp-api.ffmuc.net"):
            # allauth's password form: GET goes to Keycloak, a password is not accepted
            self.assertEqual(self.request(host, "/%61ccounts/login/")[0], 302)
            self.assert_denied(
                host, ("/accounts/login/", "//accounts//login/"), body=""
            )
            self.assert_denied(
                host,
                ("/api/v1/monitoring/device/0f1e/",),
                headers={"Authorization": "Basic dXNlcjpwdw=="},
            )
        self.assert_forwarded(
            "openwisp.ffmuc.net",
            (
                "/accounts/oidc/keycloak/login/",
                "/accounts/oidc/keycloak/login/callback/",
            ),
        )
        # access points
        self.assert_forwarded(
            "openwisp.ffmuc.net",
            (
                "/controller/device/checksum/0f1e/?key=AbC123",
                "/controller/device/download-config/0f1e/?key=AbC123",
                "/api/v1/monitoring/device/0f1e/?key=AbC123&time=2026",
            ),
        )
        for _ in range(40):
            self.assertEqual(
                self.request("openwisp.ffmuc.net", "/controller/device/checksum/a/")[0],
                200,
            )
        # login rate limit
        statuses = [
            self.request("openwisp.ffmuc.net", "/%61ccounts/x/")[0] for _ in range(35)
        ]
        self.assertEqual(statuses[-1], 429)

    def test_internal_pages(self):
        for host, targets, public in (
            ("broker.ffmuc.net", ("/metrics", "/%6Detrics", "//METRICS"), "/api/v2/x"),
            ("hedgedoc.ffmuc.net", ("/%6Detrics", "//status", "/Status"), "/AbC-d"),
            ("pixelpings.ffmuc.net", ("//admin", "/%61dmin", "/%6Detrics"), "/a.js"),
            ("stats.ffmuc.net", ("/metrics", "/%6Detrics"), "/d/abc/x?orgId=2"),
        ):
            self.assert_denied(host, targets)
            self.assert_forwarded(host, (public,))
        self.assert_forwarded("hedgedoc.ffmuc.net", ("/Status2026", "/metrics-notes"))

    def test_grafana_alerting_admin_only(self):
        targets = (
            "/api/alertmanager/grafana/api/v2/silences",
            "/api/ruler/grafana/api/v1/rules",
            "/api/v1/provisioning/contact-points",
            "//api/v1/%70rovisioning/alert-rules",
            "/API/Ruler/grafana/api/v1/rules",
            "/apis/rules.alerting.grafana.app/v0alpha1/namespaces/default/alertrules",
            "/apis/notifications.alerting.grafana.app/v1beta1/namespaces/default/receivers",
        )
        self.assert_denied("stats.ffmuc.net", targets)
        self.assert_forwarded("stats.ffmuc.net", targets[:1], source=ADMIN)
        self.assert_forwarded(
            "stats.ffmuc.net",
            ("/apis/dashboard.grafana.app/v2/namespaces/default/dashboards/a/dto",),
        )

    def test_grafana_alert_state_and_history(self):
        stats = "stats.ffmuc.net"
        empty = (
            "/api/prometheus/grafana/api/v1/rules",
            "/api/prometheus/grafana/api/v1/rules?dashboard_uid=a",
            "//API/prometheus/grafana/api/v1/%61lerts",
            "/api/annotations?limit=1",
            "/api/%61nnotations/",
        )
        denied = (
            "/api/annotations/1",
            "/api/annotations/tags",
            "/api/prometheus/abc/api/v1/rules",
            "/api/v1/rules/history?ruleUID=a",
            "/apis/historian.alerting.grafana.app/v0alpha1",
        )
        for target in empty:
            with self.subTest(target=target):
                # answered here: the upstream would echo the path
                self.assertEqual(self.request(stats, target), (200, None))
        self.assert_denied(stats, denied)
        self.assert_forwarded(stats, empty + denied, source=ADMIN)
        self.assert_forwarded("map.ffmuc.net", ("/api/annotations",))

    def test_grafana_datasources(self):
        targets = (
            "/api/datasources",
            "//api/datasources",
            "/api/%64atasources",
            "/api/datasources/proxy/1/query?q=x",
            "/api/datasources/proxy/uid/abc/query",
            "/api/datasources/uid/abc",
            "/api/datasources/uid/abc/health",
            "/api/datasources/uid/abc/resources/x",
            "/api/datasources/uid/abc/resources/x/y?z=1",
            "/api/datasources/uid/abc//%72esources/x",
            "/api/datasources/uid%2Fabc%2Fresources/x",
            "/API/Datasources/uid/abc/resources/x",
        )
        for headers in (
            {},
            {"Cookie": "grafana_session=x"},
            {"Authorization": "Bearer x"},
        ):
            self.assert_denied("stats.ffmuc.net", targets, headers=headers)
        self.assert_denied("stats.ffmuc.net.", targets[:1])
        self.assert_forwarded("stats.ffmuc.net", targets, source=ADMIN)

    def test_grafana_queries(self):
        chart = (
            '{"queries":[{"query":"SELECT mean(\\"clients.total\\") FROM \\"node\\" '
            'WHERE (\\"nodeid\\" =~ /^a1$/) AND time > now() - 7d GROUP BY time(1h) fill(null)"}]}'
        )
        statements = (
            '{"queries":[{"query":"DROP DATABASE x"}]}',
            '{"queries":[{"query":" SHOW  USERS"}]}',
            '{"queries":[{"query":"SELECT * INTO y FROM x"}]}',
            '{"queries":[{"query":"/*x*/ DROP DATABASE x"}]}',
            '{"queries":[{"query":"--x\\nSHOW USERS"}]}',
            '{"queries":[{"query":"SELECT 1; /* a */ DROP DATABASE x"}]}',
            '{"queries":[{"query":"SELECT 1;--a\\nDROP DATABASE x"}]}',
            '{"queries":[{"query":"\\u0044ROP DATABASE x"}]}',
        )
        cookie = {"Cookie": "grafana_session=x"}
        for host, target in (
            ("stats.ffmuc.net", "/api/ds/query"),
            ("stats.ffmuc.net", "//api/ds/%71uery/"),
            ("map.ffmuc.net", "/grafana/api/ds/query"),
            ("map.ffmuc.net.", "//grafana/api/ds/query"),
            ("map.freifunk-muenchen.de", "/grafana/api/ds/query"),
            ("map-parker.ffmuc.net", "/grafana/api/ds/%71uery"),
        ):
            self.assert_forwarded(host, (target,), body=chart)
            for body in statements:
                for headers in ({}, cookie):
                    self.assert_denied(host, (target,), body=body, headers=headers)
        self.assert_denied("map.ffmuc.net", ("/x/../grafana/api/ds/query",), body="")
        # long queries
        for filler in ("a" * 55000, "\\n" * 27000):
            for head, tail in (
                ("SELECT ", " /* x */ 1"),
                ("SELECT ", "; DROP DATABASE x"),
                ("SELECT ", " INTO x FROM y"),
                ("", "DROP DATABASE x"),
            ):
                long = '{"queries":[{"query":"' + head + filler + tail + '"}]}'
                if not head:
                    long = long.replace(filler, "\\n" * 27000)
                self.assert_denied("stats.ffmuc.net", ("/api/ds/query",), body=long)
        self.assert_forwarded(
            "stats.ffmuc.net", ("/api/ds/query",), body=statements[0], source=ADMIN
        )

    def test_grafana_old_organisation_links(self):
        def location(target, headers=None):
            conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
            try:
                conn.request(
                    "GET",
                    target,
                    headers={"Host": "stats.ffmuc.net", **(headers or {})},
                )
                response = conn.getresponse()
                response.read()
                return response.status, response.headers.get("Location")
            finally:
                conn.close()

        base = "https://stats.ffmuc.net"
        for target, clean in (
            ("/d/a/b?orgId=1", "/d/a/b?"),
            ("/d/a/b?orgId=1&refresh=1m", "/d/a/b?refresh=1m"),
            ("/d/a/b?var-x=1&orgId=1&from=now-1h", "/d/a/b?var-x=1&from=now-1h"),
            ("//example.org/?orgId=1", "//example.org/?"),
        ):
            self.assertEqual(location(target), (302, base + clean))
        for target in ("/d/a/b?orgId=10", "/d/a/b?x=orgId", "/d/a/b"):
            self.assertEqual(location(target)[0], 200)
        for headers in ({"Cookie": "grafana_session=x"}, {"Authorization": "Bearer x"}):
            self.assertEqual(location("/d/a/b?orgId=1", headers)[0], 200)

    def test_grafana_query_endpoints(self):
        stats = "stats.ffmuc.net"
        drop = '{"queries":[{"query":"DROP DATABASE x"}]}'
        self.assert_denied("map.ffmuc.net:x", ("/grafana/api/ds/query",), body=drop)
        self.assert_denied(stats, ("/api/v1/eval", "/api/v1/eval/"), body=drop)
        into = '{"queries":[{"query":"SELECT *\\ninto\\ny FROM x"}]}'
        self.assert_denied(stats, ("/api/ds/query",), body=into)
        # headers and body together larger than the buffer
        padded = '{"p":"' + "a" * 57000 + '","queries":[{"query":"DROP DATABASE x"}]}'
        self.assert_denied(
            stats, ("/api/ds/query",), headers={"X-Pad": "a" * 12000}, body=padded
        )

    def test_grafana_show_statements(self):
        stats, path = "stats.ffmuc.net", "/api/ds/query"
        body = '{"queries":[{"query":"%s"}]}'
        for query in (
            'SHOW TAG VALUES FROM \\"node\\" WITH KEY = \\"nodeid\\"',
            "show\\n tag  values WITH KEY = host",
            "SHOW MEASUREMENTS",
            "SELECT x AS show FROM y",
        ):
            self.assert_forwarded(stats, (path,), body=body % query)
        for query in (
            'SHOW SERIES FROM \\"a\\"..\\"b\\"',
            ' show\\tfield keys FROM \\"a\\"..\\"b\\"',
            'SHOW TAG KEYS FROM \\"a\\"..\\"b\\"',
            "SHOW MEASUREMENT EXACT CARDINALITY ON a",
            "SHOW SERIES CARDINALITY",
            'SHOW --x\\nSERIES FROM \\"a\\"..\\"b\\"',
            "SHOW TAG VALUESX",
            ";SHOW SERIES",
            "SELECT 1;SHOW SERIES",
        ):
            self.assert_denied(stats, (path,), body=body % query)
            self.assert_denied("map.ffmuc.net", ("/grafana" + path,), body=body % query)
            self.assert_forwarded(stats, (path,), body=body % query, source=ADMIN)

    def test_grafana_query_contents(self):
        stats, path = "stats.ffmuc.net", "/api/ds/query"
        flux = '{"queries":[{"query":"%s"}]}'
        flow = '{"queries":[{"dimensions":["%s"],"expression":"SrcAddr = 5.1.66.255"}]}'
        for body in (
            flux
            % 'import \\"date\\"\\nimport \\"experimental/aggregate\\"\\nfrom(bucket: \\"a\\")',
            flux % 'SELECT \\"important\\" FROM x',
            flow % 'DstAS","InIfDescription',
            flow % "ExporterSite",
        ):
            self.assert_forwarded(stats, (path,), body=body)
        for body in (
            flux % 'import \\"http\\"',
            flux % 'import \\"date\\"\\nimport \\"http/requests\\"',
            flux % '//a\\nimport h \\"http\\"',
            flux % 'import// \\"date\\"\\n\\"http\\"',
            flux % 'import\\"sql\\"',
            flux % '\\bimport \\"http\\"',
            flux % '\\fimport \\"http\\"',
            flow % "SrcAddr",
            flow % 'DstAS","DstNetName',
            flow % "ExporterName",
            flow % "exporterAddress",
        ):
            self.assert_denied(stats, (path,), body=body)
            self.assert_denied("map.ffmuc.net", ("/grafana" + path,), body=body)
            self.assert_forwarded(stats, (path,), body=body, source=ADMIN)

    def test_grafana_flow_filters(self):
        stats, path = "stats.ffmuc.net", "/api/ds/query"
        flow = '{"queries":[{"dimensions":["DstAS"],"expression":"%s"}]}'
        for filters in (
            "InIfBoundary = external",
            "OutIfBoundary = external\\nAND (SrcAddr = 5.1.66.255 OR SrcAddr = 2001:678:ed0:f000::)",
            "DstAddr IN (5.1.66.255, 185.150.99.255, 2001:678:e68:f000::) AND DstPort = 443",
            'SrcAddr = 198.51.100.9 AND Proto = \\"UDP\\"',
            "DstAddr << 2001:db8:1225::/64 AND SrcAS = AS64500",
        ):
            self.assert_forwarded(stats, (path,), body=flow % filters)
        influx = (
            """{"queries":[{"query":"SELECT x FROM y WHERE agent = '192.0.2.1'"}]}"""
        )
        self.assert_forwarded(stats, (path,), body=influx)
        for filters in (
            "SrcAddr = 192.0.2.1",
            "srcaddr=\\n192.0.2.1",
            "DstAddr IN (5.1.66.255, 192.0.2.1)",
            "DstAddr IN (5.1.66.255,\\t2001:db8::1)",
            "DstAddr << 5.1.66.255/8",
            "DstAddr << 2001:db8:1225::/48",
            "DstAddr = 2001:678:ed0:f000::1",
            "SrcAddr = ::ffff:192.0.2.1",
            "DstAddr << ::/1",
            'Proto = \\"UDP\\" AND SrcAddr = 192.0.2.1',
            "A" * 50000 + " OR SrcAddr = 192.0.2.1",
            'SrcNetName = \\"x\\"',
            'ExporterName = \\"x\\"',
        ):
            body = flow % filters
            self.assert_denied(stats, (path,), body=body)
            self.assert_denied("map.ffmuc.net", ("/grafana" + path,), body=body)
            self.assert_forwarded(stats, (path,), body=body, source=ADMIN)
        folded = flow.replace("expression", "expre\u017f\u017fion") % "DstPort = 1"
        self.assert_denied(stats, (path,), body=folded)

    def test_meet_and_matrix_unaffected(self):
        self.assert_forwarded(
            "meet.ffmuc.net",
            (
                "/Room",
                "/AdminMeeting",
                "/admin",
                "/metrics",
                "/K%C3%BCche%20Runde",
                "/a%252Fb",
                "/x//y",
                "/http-bind?room=Gr%C3%BC%C3%9Fe",
                "/xmpp-websocket?room=Admin",
            ),
        )
        self.assert_forwarded(
            "matrix.ffmuc.net",
            ("/_matrix/client/versions", "/_matrix/client/v3/rooms/%21a%3Ax/state"),
        )
        self.assert_forwarded("silo.ffmuc.net", ("/", "/a/../b"))


if __name__ == "__main__":
    unittest.main()
