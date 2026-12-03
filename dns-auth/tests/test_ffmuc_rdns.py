"""Tests for _modules/ffmuc_rdns.py (PTRs for the public prefixes).

Run: python3 -m unittest discover -s dns-auth/tests
"""

import importlib.util
import os
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_spec = importlib.util.spec_from_file_location(
    "ffmuc_rdns", os.path.join(REPO, "_modules", "ffmuc_rdns.py")
)
rdns = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rdns)

ZONES = {
    "192.0.2.0/24": "2.0.192.in-addr.arpa",
    "2001:db8::/48": "8.b.d.0.1.0.0.2.ip6.arpa",
}
GENERIC = {
    "192.0.2.192/30": {"domain": "member.ext.example.net", "zone": "ext.example.net"},
    "2001:db8:0:c001::/64": "member.ext.example.net",
}
CANDIDATES = [
    {"address": "192.0.2.193/26", "target": "gw.ext.example.net", "priority": 10}
]
CUSTOM = {"mail.example.org": ["192.0.2.194", "2001:db8:0:c001::5"]}


def by_address(records):
    return {r["address"]: r for r in records}


class PtrRecords(unittest.TestCase):
    def test_without_generic_unchanged(self):
        records = by_address(rdns.ptr_records(CANDIDATES, ZONES, CUSTOM))
        self.assertEqual(
            set(records), {"192.0.2.193", "192.0.2.194", "2001:db8:0:c001::5"}
        )
        self.assertEqual(records["192.0.2.194"]["target"], "mail.example.org.")

    def test_generic_fills_only_gaps(self):
        records = by_address(rdns.ptr_records(CANDIDATES, ZONES, CUSTOM, GENERIC))
        # /30 hosts are .193 and .194; both are taken, so no generic PTR in it
        self.assertEqual(records["192.0.2.193"]["target"], "gw.ext.example.net.")
        self.assertEqual(records["192.0.2.194"]["target"], "mail.example.org.")
        self.assertEqual(len(records), 3)

    def test_generic_names(self):
        records = by_address(
            rdns.ptr_records([], ZONES, {}, {"192.0.2.0/29": "member.example.net"})
        )
        self.assertEqual(sorted(records), ["192.0.2.%d" % i for i in range(1, 7)])
        self.assertEqual(
            records["192.0.2.5"]["target"], "ip-192-0-2-5.member.example.net."
        )
        self.assertEqual(records["192.0.2.5"]["name"], "5.2.0.192.in-addr.arpa.")
        self.assertEqual(records["192.0.2.5"]["zone"], "2.0.192.in-addr.arpa")

    def test_generic_outside_reverse_zones_skipped(self):
        self.assertEqual(
            rdns.ptr_records([], ZONES, {}, {"198.51.100.0/30": "x.example.net"}), []
        )

    def test_ipv6_generic_ignored(self):
        records = rdns.ptr_records(
            [], ZONES, {}, {"2001:db8:0:c001::/64": "member.example.net"}
        )
        self.assertEqual(records, [])

    def test_domain_outside_zone_rejected(self):
        with self.assertRaises(ValueError):
            rdns.ptr_records(
                [],
                ZONES,
                {},
                {"192.0.2.0/30": {"domain": "a.example.net", "zone": "example.org"}},
            )


class GenericForward(unittest.TestCase):
    def test_present_and_absent(self):
        records = by_address(
            rdns.generic_forward(
                CANDIDATES, {"192.0.2.192/29": GENERIC["192.0.2.192/30"]}, CUSTOM, ZONES
            )
        )
        self.assertEqual(sorted(records), ["192.0.2.%d" % i for i in range(193, 199)])
        self.assertFalse(records["192.0.2.193"]["present"])
        self.assertFalse(records["192.0.2.194"]["present"])
        self.assertTrue(records["192.0.2.195"]["present"])
        self.assertEqual(
            records["192.0.2.195"]["name"], "ip-192-0-2-195.member.ext.example.net."
        )
        self.assertEqual(records["192.0.2.195"]["zone"], "ext.example.net")

    def test_outside_reverse_zones_skipped(self):
        self.assertEqual(
            rdns.generic_forward([], {"198.51.100.0/30": "x.example.net"}, {}, ZONES),
            [],
        )

    def test_overlapping_prefixes_once(self):
        generic = {"192.0.2.0/29": "a.example.net", "192.0.2.0/30": "b.example.net"}
        records = rdns.generic_forward([], generic, {}, ZONES)
        self.assertEqual(len(records), len({r["address"] for r in records}))
        self.assertEqual(len(records), 6)

    def test_empty(self):
        self.assertEqual(rdns.generic_forward(CANDIDATES, {}, CUSTOM), [])
        self.assertEqual(rdns.generic_forward(CANDIDATES, None), [])


if __name__ == "__main__":
    unittest.main()
