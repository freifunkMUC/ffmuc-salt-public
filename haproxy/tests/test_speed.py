"""Offline tests of the speed test rules. Run with python3 -m unittest discover -s haproxy/tests."""

import http.client
import re
import unittest

import test_access_rules as rules


class SpeedNamesTest(unittest.TestCase):
    def test_certificate_list_has_the_names_of_the_acl(self):
        config = (rules.ROOT / "haproxy/haproxy.cfg").read_text()
        acl = re.search(r"acl is_speed hdr\(host\) -i (.*)", config)[1].split()
        names = (rules.ROOT / "haproxy/files/speed_crt_list.txt").read_text()
        names = names.splitlines()[-1].split("] ")[1].split()
        self.assertEqual({name.removesuffix(":443") for name in acl}, set(names))


@unittest.skipUnless(rules.HAPROXY and rules.jinja2, "haproxy or jinja2 not installed")
class SpeedTest(unittest.TestCase):
    setUpClass = classmethod(rules.AccessRuleTest.setUpClass.__func__)

    def headers(self, host):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        self.addCleanup(conn.close)
        conn.request("GET", "/", headers={"Host": host})
        response = conn.getresponse()
        self.assertEqual(response.status, 200)
        return response.headers

    def test_only_the_speed_test_does_not_offer_http3(self):
        self.assertEqual(self.headers("speed.ffmuc.net")["alt-svc"], "clear")
        self.assertIn("h3=", self.headers("cloud.ffmuc.net")["alt-svc"])

    def test_nothing_is_cached(self):
        self.assertIn("no-store", self.headers("speed4.ffmuc.net")["cache-control"])


if __name__ == "__main__":
    unittest.main()
