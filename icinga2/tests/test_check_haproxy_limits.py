"""check_haproxy_limits counts sources over a limit and never prints an address."""

import importlib.machinery
import importlib.util
import json
import pathlib
import socket
import tempfile
import threading
import unittest

PLUGIN = pathlib.Path(__file__).resolve().parents[1] / "plugins/check_haproxy_limits"
loader = importlib.machinery.SourceFileLoader("check_haproxy_limits", str(PLUGIN))
plugin = importlib.util.module_from_spec(
    importlib.util.spec_from_loader(loader.name, loader)
)
loader.exec_module(plugin)


def entry(key):
    return f"0x1: key={key} use=0 exp=1 shard=0 http_req_rate(10000)=9\n"


class Haproxy:
    """Answers 'show table' on a unix socket with a fixed list of keys."""

    def __init__(self, path, keys):
        self.server = socket.socket(socket.AF_UNIX)
        self.server.bind(path)
        self.server.listen()
        self.keys = keys
        self.commands = []
        threading.Thread(target=self.serve, daemon=True).start()

    def serve(self):
        while True:
            try:
                conn, _ = self.server.accept()
            except OSError:
                return
            with conn:
                self.commands.append(conn.recv(200).decode().strip())
                head = "# table: st_web, type: ipv6, size:10, used:1\n"
                conn.sendall((head + "".join(map(entry, self.keys))).encode())


class Check(unittest.TestCase):
    def run_check(self, keys, enforce=False):
        with tempfile.TemporaryDirectory() as tmp:
            config = pathlib.Path(tmp, "limits.json")
            limit = {
                "table": "st_web",
                "data": "http_req_rate",
                "limit": 5,
                "enforce": enforce,
            }
            config.write_text(
                json.dumps(
                    {
                        "exempt": ["10.8.0.0/23", "2001:db8:1::/48"],
                        "limits": {"web": limit},
                    }
                )
            )
            haproxy = Haproxy(tmp + "/sock", keys)
            try:
                result = plugin.check(str(config), tmp + "/sock")
            finally:
                haproxy.server.close()
            return (*result, haproxy.commands)

    def test_exempt_sources_do_not_count(self):
        state, line, commands = self.run_check(
            ["::ffff:192.0.2.1", "::ffff:10.8.0.5", "2001:db8:1:2::", "2001:db8:9::"]
        )
        self.assertEqual(state, plugin.OK)
        self.assertIn("web=2", line)
        self.assertIn("counting only", line)
        self.assertNotIn("192.0.2.1", line)
        self.assertEqual(commands, ["show table st_web data.http_req_rate gt 5"])

    def test_states(self):
        for count, state in ((21, plugin.WARN), (101, plugin.CRIT)):
            keys = [f"::ffff:192.0.2.{i}" for i in range(count)]
            self.assertEqual(self.run_check(keys)[0], state)
        self.assertIn("refusing: web", self.run_check([], enforce=True)[1])

    def test_unexpected_answer(self):
        with self.assertRaises(ValueError):
            plugin.over("Unknown command\n", [])


if __name__ == "__main__":
    unittest.main()
