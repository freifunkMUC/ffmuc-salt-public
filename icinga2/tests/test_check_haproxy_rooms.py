"""check_haproxy_rooms counts networks per closed room and never prints a room or an address."""

import importlib.machinery
import importlib.util
import pathlib
import unittest
from unittest import mock

PLUGIN = pathlib.Path(__file__).resolve().parents[1] / "plugins/check_haproxy_rooms"
loader = importlib.machinery.SourceFileLoader("check_haproxy_rooms", str(PLUGIN))
plugin = importlib.util.module_from_spec(
    importlib.util.spec_from_loader(loader.name, loader)
)
loader.exec_module(plugin)

HEAD = "# table: local/abuse_refused, type: string, size:102400, used:0\n"


def table(room, networks):
    return "".join(
        f"0x1: key=198.51.{i}.0|{room} use=0 exp=1 shard=0\n" for i in range(networks)
    )


class Check(unittest.TestCase):
    def run_check(self, text):
        with mock.patch.object(plugin, "query", return_value=HEAD + text):
            return plugin.check()

    def test_states(self):
        for networks, state in ((0, 0), (4, 0), (5, 1), (19, 1), (20, 2)):
            with self.subTest(networks=networks):
                self.assertEqual(
                    self.run_check(table("secretroom", networks))[0], state
                )

    def test_counts_only(self):
        _, line = self.run_check(table("secretroom", 6) + table("other|room", 1))
        self.assertIn("with visitors: 2", line)
        self.assertIn("most networks: 6", line)
        self.assertNotIn("secretroom", line)
        self.assertNotIn("198.51", line)

    def test_missing_table(self):
        with mock.patch.object(plugin, "query", return_value="No such table\n"):
            with self.assertRaises(ValueError):
                plugin.check()


if __name__ == "__main__":
    unittest.main()
