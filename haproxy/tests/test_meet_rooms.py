"""Offline tests of the Meet room rules. Run with python3 -m unittest discover -s haproxy/tests."""

import http.server
from pathlib import Path
import re
import subprocess
import tempfile
import threading
import time
import socket
import unittest

import test_access_rules as rules

MARKED = ("127.0.0.11", "127.0.0.12")
MARKED_V6 = ("2001:db8:1::1", "2001:db8:2::1")
HOST = "meet.ffmuc.net"


@unittest.skipUnless(rules.HAPROXY and rules.jinja2, "haproxy or jinja2 not installed")
class MeetRoomTest(unittest.TestCase):
    request = rules.AccessRuleTest.request
    table = rules.AccessRuleTest.table

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name)
        upstream = http.server.ThreadingHTTPServer(("127.0.0.1", 0), rules.Upstream)
        self.addCleanup(upstream.server_close)
        self.addCleanup(upstream.shutdown)
        threading.Thread(target=upstream.serve_forever, daemon=True).start()
        self.port = rules.free_port()
        self.socket = str(path / "admin.sock")
        text = rules.test_config(path, self.port, upstream.server_port)
        # loopback is an own source in production; here it plays the visitors
        text = re.sub(r"(acl is_ffmuc_src src) .*", r"\1 192.0.2.0/24", text)
        # a second bind that takes the source from the PROXY header, for IPv6 visitors
        self.proxy_port = rules.free_port()
        bind = f"    bind 127.0.0.1:{self.port}\n"
        text = text.replace(
            bind, f"{bind}    bind 127.0.0.1:{self.proxy_port} accept-proxy\n"
        )
        conf = path / "haproxy.cfg"
        conf.write_text(text)
        (path / "abuse_ips.map").write_text(
            "".join(f"{ip} 1\n" for ip in MARKED + MARKED_V6)
        )
        (path / "abuse_rooms.map").write_text("^badpattern 1\n")
        log = (path / "haproxy.log").open("w")
        self.addCleanup(log.close)
        process = subprocess.Popen(
            [rules.HAPROXY, "-db", "-f", str(conf)],
            stdout=log,
            stderr=subprocess.STDOUT,
        )
        self.addCleanup(process.wait, 5)
        self.addCleanup(process.terminate)
        deadline = time.monotonic() + 5
        while True:
            try:
                for port in (self.port, self.proxy_port):
                    socket.create_connection(("127.0.0.1", port), timeout=0.1).close()
                return
            except OSError:
                if time.monotonic() > deadline or process.poll() is not None:
                    raise AssertionError((path / "haproxy.log").read_text())
                time.sleep(0.02)

    def status(self, target, source="127.0.0.1"):
        if ":" not in source:
            return self.request(HOST, target, source=source)[0]
        address = ("127.0.0.1", self.proxy_port)
        with socket.create_connection(address, timeout=5) as sock:
            sock.sendall(
                f"PROXY TCP6 {source} 2001:db8::443 40000 443\r\n"
                f"GET {target} HTTP/1.1\r\nHost: {HOST}\r\n"
                "Connection: close\r\n\r\n".encode()
            )
            return int(sock.makefile("rb").readline().split()[1])

    def expires(self, table, key):
        with socket.socket(socket.AF_UNIX) as sock:
            sock.connect(self.socket)
            sock.sendall(f"show table {table}\n".encode())
            text = sock.makefile().read()
        return int(re.search(rf"key={re.escape(key)} .*?exp=(\d+)", text)[1])

    def assert_open(self, room, source="127.0.0.1"):
        for target in (f"/{room}", f"/xmpp-websocket?room={room}"):
            with self.subTest(target=target, source=source):
                self.assertEqual(self.status(target, source), 200)

    def assert_refused(self, room, source="127.0.0.1"):
        for target in (f"/{room}", f"/xmpp-websocket?room={room}"):
            with self.subTest(target=target, source=source):
                self.assertEqual(self.status(target, source), 403)

    def test_one_marked_source(self):
        for _ in range(3):
            self.assert_refused("Meeting", MARKED[0])
        self.assert_open("meeting")
        self.assert_open("Meeting", "127.0.1.1")
        self.assertEqual(self.table("local/abuse_rooms")["meeting"]["gpc0"], 1)
        self.assertEqual(self.table("local/abuse_refused"), {})
        # a marked source still loads the start page and assets
        self.assertEqual(self.status("/", MARKED[0]), 200)
        self.assertEqual(self.status("/libs/app.js", MARKED[0]), 200)

    def test_two_marked_sources(self):
        self.assert_refused("meeting", MARKED[0])
        self.assert_open("meeting")
        self.assert_refused("meeting", MARKED[1])
        self.assertEqual(self.table("local/abuse_rooms")["meeting"]["gpc0"], 2)
        before = self.expires("local/abuse_rooms", "meeting")
        time.sleep(1.1)
        for source in ("127.0.1.1", "127.0.1.2", "127.0.2.1"):
            self.assert_refused("meeting", source)
        self.assert_refused("meeting", MARKED[0])
        # neither visitors nor known sources renew or raise the entry
        self.assertLess(self.expires("local/abuse_rooms", "meeting"), before)
        self.assertEqual(self.table("local/abuse_rooms")["meeting"]["gpc0"], 2)
        self.assertEqual(
            sorted(self.table("local/abuse_refused")),
            ["127.0.1.0|meeting", "127.0.2.0|meeting"],
        )
        self.assert_open("other")

    def test_one_visitor_with_both_address_families(self):
        self.assert_refused("meeting", MARKED[0])
        self.assert_refused("meeting", MARKED_V6[0])
        self.assert_open("meeting")
        self.assert_open("meeting", "2001:db8:3::1")
        self.assertEqual(
            self.table("local/abuse_rooms")["meeting"], {"gpc0": 1, "gpc1": 1}
        )

    def test_two_marked_ipv6_sources(self):
        for source in MARKED_V6:
            self.assert_refused("meeting", source)
        self.assert_refused("meeting")
        self.assert_refused("meeting", "2001:db8:3::1")
        self.assert_open("other")

    def test_own_pages_are_never_closed(self):
        for path in ("about", "pad", "reserve", "index.html", "About"):
            with self.subTest(path=path):
                for source in MARKED:
                    self.assertEqual(self.status(f"/{path}", source), 403)
                self.assertEqual(self.status(f"/{path}"), 200)
        self.assertEqual(self.table("local/abuse_rooms"), {})

    def test_pattern_room(self):
        self.assert_refused("badpattern1")
        # who visited such a room is marked, and refused elsewhere
        self.assert_refused("meeting")
        self.assert_open("meeting", "127.0.1.1")
        self.assertEqual(self.table("local/abuse_refused"), {})


if __name__ == "__main__":
    unittest.main()
