"""How check_dane_smtp reads TLSA answers, hashes certificates and judges the result."""

import hashlib
import importlib.machinery
import importlib.util
import io
import os
import pathlib
import shutil
import socket
import ssl
import struct
import subprocess
import tempfile
import threading
import time
import unittest
from contextlib import redirect_stdout
from unittest import mock

HERE = pathlib.Path(__file__).resolve()
# in the repository the plugin sits in ../plugins; next to a draft it is a sibling
CANDIDATES = [
    os.environ.get("CHECK_DANE_SMTP", ""),
    HERE.parents[1] / "plugins" / "check_dane_smtp",
    HERE.parent / "check_dane_smtp.reviewed",
    HERE.parent / "check_dane_smtp",
]
PLUGIN = next(pathlib.Path(p) for p in CANDIDATES if p and pathlib.Path(p).is_file())
loader = importlib.machinery.SourceFileLoader("check_dane_smtp", str(PLUGIN))
check = importlib.util.module_from_spec(
    importlib.util.spec_from_loader("check_dane_smtp", loader)
)
loader.exec_module(check)

OPENSSL = shutil.which("openssl")


def run(*args, data=None):
    return subprocess.run(args, input=data, capture_output=True, check=True).stdout


def openssl_pin(pem):
    """SHA-256 of the SubjectPublicKeyInfo, the way an operator computes it."""
    public = run(OPENSSL, "x509", "-noout", "-pubkey", data=pem)
    der = run(OPENSSL, "pkey", "-pubin", "-outform", "DER", data=public)
    return hashlib.sha256(der).hexdigest()


class Certificates:
    """Two throwaway chains: an RSA leaf under one CA and an EC leaf under another."""

    directory = None

    @classmethod
    def make(cls):
        if cls.directory:
            return cls
        cls.directory = tempfile.mkdtemp(prefix="dane-test-")
        d = pathlib.Path(cls.directory)
        ec = ("-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1")
        for name, ca_key, leaf_key in (
            ("rsa", ("-newkey", "rsa:2048"), ("-newkey", "rsa:2048")),
            ("ec", ec, ec),
        ):
            ca, leaf = d / f"{name}-ca", d / f"{name}-leaf"
            run(
                OPENSSL, "req", "-x509", *ca_key, "-nodes", "-days", "2",
                "-subj", f"/CN=test ca {name}", "-keyout", f"{ca}.key",
                "-out", f"{ca}.pem",
                "-addext", "basicConstraints=critical,CA:TRUE",
            )  # fmt: skip
            run(
                OPENSSL, "req", *leaf_key, "-nodes", "-subj", "/CN=mx.example.org",
                "-keyout", f"{leaf}.key", "-out", f"{leaf}.csr",
            )  # fmt: skip
            run(
                OPENSSL, "x509", "-req", "-in", f"{leaf}.csr", "-CA", f"{ca}.pem",
                "-CAkey", f"{ca}.key", "-CAcreateserial", "-days", "2",
                "-out", f"{leaf}.pem",
            )  # fmt: skip
            pem = (
                leaf.with_suffix(".pem").read_bytes(),
                ca.with_suffix(".pem").read_bytes(),
            )
            (d / f"{name}-chain.pem").write_bytes(pem[0] + pem[1])
            setattr(cls, f"{name}_pem", pem)
            setattr(cls, f"{name}_chain", check.chain_from_pem(d / f"{name}-chain.pem"))
            setattr(cls, f"{name}_leaf", (3, 1, 1, openssl_pin(pem[0])))
            setattr(cls, f"{name}_ca", (2, 1, 1, openssl_pin(pem[1])))
        return cls

    @classmethod
    def path(cls, name):
        return str(pathlib.Path(cls.directory) / name)


def tearDownModule():
    if Certificates.directory:
        shutil.rmtree(Certificates.directory)


@unittest.skipUnless(OPENSSL, "needs the openssl command")
class Hashes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = Certificates.make()

    def test_spki_equals_openssl(self):
        for name in ("rsa", "ec"):
            chain, pem = getattr(self.c, f"{name}_chain"), getattr(
                self.c, f"{name}_pem"
            )
            for cert, source in zip(chain, pem):
                with self.subTest(key=name):
                    self.assertEqual(check.association(cert, 1, 1), openssl_pin(source))

    def test_selectors_and_matching_types(self):
        cert = self.c.rsa_chain[0]
        self.assertEqual(
            check.association(cert, 0, 1), hashlib.sha256(cert).hexdigest()
        )
        self.assertEqual(
            check.association(cert, 0, 2), hashlib.sha512(cert).hexdigest()
        )
        self.assertEqual(check.association(cert, 0, 0), cert.hex())
        self.assertEqual(
            check.association(cert, 1, 2), hashlib.sha512(check.spki(cert)).hexdigest()
        )

    def test_matches(self):
        chain, leaf, ca = self.c.rsa_chain, self.c.rsa_leaf, self.c.rsa_ca
        for record, expected in (
            (leaf, True),
            (ca, True),
            # a key pin only counts for the certificate itself, a CA pin only above it
            ((2, 1, 1, leaf[3]), False),
            ((3, 1, 1, ca[3]), False),
            ((3, 1, 1, leaf[3].upper()), True),
            ((3, 0, 1, hashlib.sha256(chain[0]).hexdigest()), True),
            ((2, 0, 1, hashlib.sha256(chain[1]).hexdigest()), True),
            ((3, 1, 1, "00" * 32), False),
            # usages 0 and 1 are unusable for SMTP (RFC 7672), senders ignore them
            ((1, 1, 1, leaf[3]), False),
            ((0, 1, 1, ca[3]), False),
            ((3, 2, 1, leaf[3]), False),
            ((3, 1, 3, leaf[3]), False),
            ((4, 1, 1, leaf[3]), False),
        ):
            with self.subTest(record=record[:3] + (record[3][:8],)):
                self.assertEqual(check.matches(record, chain), expected)

    def test_leaf_alone_has_no_anchor(self):
        self.assertFalse(check.matches(self.c.rsa_ca, self.c.rsa_chain[:1]))


@unittest.skipUnless(OPENSSL, "needs the openssl command")
class Judge(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = Certificates.make()

    def judge(self, states, chain=None, legs="both", mx=None):
        return check.judge(states, chain or self.c.rsa_chain, legs, 6 * 3600, 3600, mx)

    def test_one_resolver(self):
        c = self.c
        other = (3, 1, 1, "11" * 32)
        for records, legs, code in (
            ({c.rsa_leaf, c.rsa_ca}, "both", check.OK),
            ({c.rsa_leaf, c.rsa_ca, c.ec_ca, other}, "both", check.OK),
            # one leg is gone: mail still flows, somebody has to act
            ({c.rsa_ca}, "both", check.WARNING),
            ({c.rsa_leaf}, "both", check.WARNING),
            ({c.rsa_ca}, "any", check.OK),
            ({c.rsa_leaf}, "any", check.OK),
            ({other, c.ec_ca}, "both", check.CRITICAL),
            ({other, c.ec_ca}, "any", check.CRITICAL),
            # records senders ignore do not count as a match
            ({(1, 1, 1, c.rsa_leaf[3])}, "any", check.CRITICAL),
        ):
            with self.subTest(records=len(records), legs=legs):
                got, text = self.judge({"a": ("secure", records, 90000)}, legs=legs)
                self.assertEqual(got, code, text)

    def test_change_to_an_ec_key(self):
        """The record set of the plan: old key pin plus the CA of either key type."""
        c = self.c
        published = {c.rsa_leaf, c.rsa_ca, c.ec_ca}
        before = self.judge({"a": ("secure", published, 90000)}, c.rsa_chain)
        after = self.judge({"a": ("secure", published, 90000)}, c.ec_chain)
        self.assertEqual(before[0], check.OK)
        self.assertEqual(after[0], check.WARNING, after[1])
        self.assertIn("certificate's own key", after[1])
        repinned = self.judge(
            {"a": ("secure", published | {c.ec_leaf}, 90000)}, c.ec_chain
        )
        self.assertEqual(repinned[0], check.OK)
        # without the CA pins the same renewal stops mail
        alone = self.judge({"a": ("secure", {c.rsa_leaf}, 90000)}, c.ec_chain)
        self.assertEqual(alone[0], check.CRITICAL)

    def test_several_resolvers(self):
        c = self.c
        good = ("secure", {c.rsa_leaf, c.rsa_ca}, 90000)
        stale = ("secure", {(3, 1, 1, "22" * 32)}, 90000)
        fewer = ("secure", {c.rsa_leaf, c.rsa_ca, c.ec_ca}, 90000)
        failed, none = ("failed", set(), None), ("none", set(), None)
        insecure = ("insecure", {c.rsa_leaf, c.rsa_ca}, None)
        bogus = ("bogus", set(), None)
        for states, code in (
            ((good, good), check.OK),
            # a resolver that says nothing is not a finding
            ((good, failed), check.OK),
            ((failed, failed), check.UNKNOWN),
            # a cache that still holds a set without a match is what senders see
            ((good, stale), check.CRITICAL),
            ((good, fewer), check.WARNING),
            ((good, none), check.WARNING),
            ((good, insecure), check.WARNING),
            ((insecure, insecure), check.WARNING),
            # nothing published: senders deliver as before
            ((none, none), check.WARNING),
            ((none, failed), check.WARNING),
            # one resolver with trouble of its own does not page
            ((good, good, bogus), check.WARNING),
            ((good, bogus, bogus), check.CRITICAL),
            ((bogus, failed), check.CRITICAL),
            ((bogus, none), check.CRITICAL),
        ):
            named = {f"r{i}": state for i, state in enumerate(states)}
            with self.subTest(states=[s[0] for s in states]):
                got, text = self.judge(named)
                self.assertEqual(got, code, text)
                label = {0: "OK", 1: "WARNING", 2: "CRITICAL", 3: "UNKNOWN"}[code]
                self.assertTrue(text.startswith(label), text)

    def test_signature_lifetime(self):
        records = {self.c.rsa_leaf, self.c.rsa_ca}
        for left, code in (
            (90000, check.OK),
            (6 * 3600, check.OK),
            (6 * 3600 - 1, check.WARNING),
            (3600, check.WARNING),
            (3599, check.CRITICAL),
            (-5, check.CRITICAL),
            # a resolver that sends no signature is no finding
            (None, check.OK),
        ):
            with self.subTest(left=left):
                got, text = self.judge({"a": ("secure", records, left)})
                self.assertEqual(got, code, text)
        # the shortest one counts
        got, _text = self.judge(
            {"a": ("secure", records, 90000), "b": ("secure", records, 100)}
        )
        self.assertEqual(got, check.CRITICAL)

    def test_mail_domains(self):
        state = {"a": ("secure", {self.c.rsa_leaf, self.c.rsa_ca}, 90000)}
        for mx, code in (
            ({"example.org": "secure"}, check.OK),
            ({"example.org": "secure", "example.net": "insecure"}, check.WARNING),
            ({"example.org": "elsewhere"}, check.WARNING),
            ({"example.org": "failed"}, check.WARNING),
        ):
            with self.subTest(mx=mx):
                got, text = self.judge(state, mx=mx)
                self.assertEqual(got, code, text)

    def test_mx_trouble_never_hides_a_missing_match(self):
        got, _text = self.judge(
            {"a": ("secure", {(3, 1, 1, "33" * 32)}, 90000)},
            mx={"example.org": "failed"},
        )
        self.assertEqual(got, check.CRITICAL)


def name(text):
    return check.encode_name(text)


def answer(rcode=0, ad=True, records=(), truncated=False, ident=b"\x12\x34"):
    """A DNS answer for _25._tcp.mx.example.org TLSA; records: (type, rdata)."""
    flags = 0x8180 | rcode | (0x20 if ad else 0) | (0x0200 if truncated else 0)
    packet = ident + struct.pack(">HHHHH", flags, 1, len(records), 0, 0)
    packet += name("_25._tcp.mx.example.org") + struct.pack(">HH", 52, 1)
    for rtype, rdata in records:
        packet += b"\xc0\x0c" + struct.pack(">HHIH", rtype, 1, 3600, len(rdata)) + rdata
    return packet


def tlsa(usage, selector, matching, hexdata):
    return 52, bytes([usage, selector, matching]) + bytes.fromhex(hexdata)


def rrsig(covered, expires):
    fixed = struct.pack(">HBBIIIH", covered, 13, 5, 3600, expires, expires - 172800, 1)
    return 46, fixed + name("example.org") + b"\0" * 64


class Dns(unittest.TestCase):
    def ask(self, packet, **kwargs):
        def exchange(_resolver, sent, _timeout):
            self.sent = sent
            return sent[:2] + packet[2:]

        with mock.patch.object(check, "exchange", exchange):
            return check.query("192.0.2.1", "_25._tcp.mx.example.org", 52, 1, **kwargs)

    def test_names(self):
        self.assertEqual(name("Example.org."), b"\x07Example\x03org\x00")
        packet = answer(records=[(15, struct.pack(">H", 10) + b"\x02mx\xc0\x18")])
        result = self.ask(packet)
        rtype, _rdata, pos, data = result["records"][0]
        self.assertEqual(rtype, 15)
        # the pointer leads into the question: "mx" + "example.org"
        self.assertEqual(check.read_name(data, pos + 2), "mx.example.org")

    def test_question_asks_for_signatures(self):
        self.ask(answer())
        flags, questions, _an, _ns, additional = struct.unpack(
            ">HHHHH", self.sent[2:12]
        )
        self.assertEqual((flags, questions, additional), (0x0100, 1, 1))
        # OPT record: root name, type 41, DO bit in the TTL field
        self.assertEqual(
            self.sent[-11:], b"\0" + struct.pack(">HHIH", 41, 1232, 0x8000, 0)
        )
        self.ask(answer(), checking_disabled=True)
        self.assertEqual(struct.unpack(">H", self.sent[2:4])[0], 0x0110)

    def test_answer(self):
        result = self.ask(
            answer(records=[tlsa(3, 1, 1, "ab" * 32), rrsig(52, 2000000000)])
        )
        self.assertEqual((result["rcode"], result["ad"]), (0, True))
        self.assertEqual([r[0] for r in result["records"]], [52, 46])
        self.assertFalse(self.ask(answer(ad=False))["ad"])
        self.assertEqual(self.ask(answer(rcode=2, ad=False))["rcode"], 2)

    def test_broken_answers_are_no_answer(self):
        cut = answer(records=[tlsa(3, 1, 1, "ab" * 32)])[:-20]
        self.assertIsNone(self.ask(cut))
        self.assertIsNone(self.ask(b"\x12\x34\x81"))

        def refuse(_resolver, _packet, _timeout):
            raise OSError("unreachable")

        with mock.patch.object(check, "exchange", refuse):
            self.assertIsNone(check.query("192.0.2.1", "example.org", 52, 1))


class TlsaAt(unittest.TestCase):
    def state(self, normal, unchecked=None):
        calls = []

        def query(_resolver, _name, _rrtype, _timeout, checking_disabled=False):
            calls.append(checking_disabled)
            if checking_disabled:
                return unchecked
            return normal.pop(0) if isinstance(normal, list) else normal

        with mock.patch.object(check, "query", query):
            result = check.tlsa_at("192.0.2.1", "_25._tcp.mx.example.org", 1)
        self.calls = calls
        return result

    @staticmethod
    def reply(rcode=0, ad=True, records=()):
        return {
            "rcode": rcode,
            "ad": ad,
            "records": [(t, d, 0, b"") for t, d in records],
        }

    def test_states(self):
        one = [tlsa(3, 1, 1, "ab" * 32)]
        for normal, unchecked, expected in (
            (self.reply(records=one), None, "secure"),
            (self.reply(ad=False, records=one), None, "insecure"),
            (self.reply(), None, "none"),
            (self.reply(rcode=3), None, "none"),
            # the answer exists but fails validation
            (self.reply(rcode=2, ad=False), self.reply(ad=False, records=one), "bogus"),
            # the name servers are down, not the signatures
            (self.reply(rcode=2, ad=False), self.reply(rcode=2, ad=False), "failed"),
            (self.reply(rcode=2, ad=False), None, "failed"),
            (self.reply(rcode=5, ad=False), None, "failed"),
            (None, None, "failed"),
        ):
            with self.subTest(expected=expected):
                self.assertEqual(self.state(normal, unchecked)[0], expected)

    def test_second_try(self):
        one = [tlsa(3, 1, 1, "ab" * 32)]
        state, records, _expires = self.state([None, self.reply(records=one)])
        self.assertEqual((state, records), ("secure", {(3, 1, 1, "ab" * 32)}))
        self.assertEqual(self.calls, [False, False])

    def test_records_and_signature(self):
        now = int(time.time())
        records = [
            tlsa(3, 1, 1, "AB" * 32),
            tlsa(2, 1, 1, "cd" * 32),
            rrsig(52, now + 7200),
            rrsig(52, now + 3000),
            # a signature over another type does not count
            rrsig(5, now + 10),
            # too short to be a TLSA record
            (52, b"\x03\x01\x01"),
        ]
        state, found, expires = self.state(self.reply(records=records))
        self.assertEqual(state, "secure")
        self.assertEqual(found, {(3, 1, 1, "ab" * 32), (2, 1, 1, "cd" * 32)})
        self.assertTrue(2990 <= expires <= 3000, expires)

    def test_no_signature(self):
        self.assertIsNone(self.state(self.reply(records=[tlsa(3, 1, 1, "ab" * 32)]))[2])


class MxState(unittest.TestCase):
    """Needs the reviewed plugin: mx_state takes the list of resolvers."""

    def state(self, answers):
        def query(resolver, _name, _rrtype, _timeout, checking_disabled=False):
            return answers[resolver]

        with mock.patch.object(check, "query", query):
            return check.mx_state(list(answers), "example.org", "MX.example.org.", 1)

    @staticmethod
    def reply(target, ad=True, rcode=0):
        packet = answer(
            rcode=rcode, ad=ad, records=[(15, struct.pack(">H", 10) + name(target))]
        )
        offset = len(packet) - len(name(target)) - 2
        return {"rcode": rcode, "ad": ad, "records": [(15, b"", offset, packet)]}

    def test_states(self):
        good, plain = self.reply("mx.example.org"), self.reply(
            "mx.example.org", ad=False
        )
        other = self.reply("mail.example.com")
        down = self.reply("mx.example.org", ad=False, rcode=2)
        for answers, expected in (
            ({"a": good}, "secure"),
            ({"a": plain}, "insecure"),
            ({"a": other}, "elsewhere"),
            ({"a": None}, "failed"),
            # one resolver that is down or does not validate is not the zone
            ({"a": None, "b": good}, "secure"),
            ({"a": down, "b": good}, "secure"),
            ({"a": plain, "b": good}, "secure"),
            ({"a": plain, "b": None}, "insecure"),
        ):
            with self.subTest(answers=list(answers), expected=expected):
                self.assertEqual(self.state(answers), expected)


class FakeServer(threading.Thread):
    """An SMTP server on the loopback address that speaks just enough for STARTTLS."""

    def __init__(
        self,
        certfile,
        keyfile,
        banner=b"220 mx.example.org ESMTP\r\n",
        starttls=b"220 go\r\n",
    ):
        super().__init__(daemon=True)
        self.banner, self.starttls = banner, starttls
        self.context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.context.load_cert_chain(certfile, keyfile)
        self.listener = socket.create_server(("127.0.0.1", 0))
        self.port = self.listener.getsockname()[1]
        self.seen = []

    def run(self):
        conn, _peer = self.listener.accept()
        with conn:
            conn.settimeout(5)
            stream = conn.makefile("rb")
            try:
                conn.sendall(self.banner)
                self.seen.append(stream.readline())
                conn.sendall(
                    b"250-mx.example.org\r\n250-PIPELINING\r\n250 STARTTLS\r\n"
                )
                self.seen.append(stream.readline())
                conn.sendall(self.starttls)
                if not self.starttls.startswith(b"220"):
                    return
                with self.context.wrap_socket(conn, server_side=True) as tls:
                    self.seen.append(tls.recv(100))
            except OSError:
                pass
            finally:
                self.listener.close()


@unittest.skipUnless(OPENSSL, "needs the openssl command")
class ServedChain(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = Certificates.make()

    def serve(self, kind="rsa", **kwargs):
        server = FakeServer(
            self.c.path(f"{kind}-chain.pem"), self.c.path(f"{kind}-leaf.key"), **kwargs
        )
        server.start()
        self.addCleanup(server.join, 5)
        return server

    def test_chain_behind_starttls(self):
        for kind in ("rsa", "ec"):
            with self.subTest(key=kind):
                server = self.serve(kind)
                chain = check.served_chain(
                    "mx.example.org", server.port, 5, "127.0.0.1"
                )
                server.join(5)
                self.assertEqual(chain, getattr(self.c, f"{kind}_chain"))
                self.assertTrue(server.seen[0].startswith(b"EHLO "))
                self.assertEqual(server.seen[1:], [b"STARTTLS\r\n", b"QUIT\r\n"])

    def test_banner_in_several_lines(self):
        """postscreen greets with a continuation line before the real banner."""
        server = self.serve(banner=b"220-wait\r\n220 mx.example.org ESMTP\r\n")
        chain = check.served_chain("mx.example.org", server.port, 5, "127.0.0.1")
        self.assertEqual(chain[0], self.c.rsa_chain[0])

    def test_refusals(self):
        for kwargs in (
            {"banner": b"554 no service\r\n"},
            {"starttls": b"454 not now\r\n"},
        ):
            with self.subTest(**kwargs):
                server = self.serve(**kwargs)
                with self.assertRaises(OSError):
                    check.served_chain("mx.example.org", server.port, 5, "127.0.0.1")

    def test_nobody_listens(self):
        with socket.create_server(("127.0.0.1", 0)) as listener:
            port = listener.getsockname()[1]
        with self.assertRaises(OSError):
            check.served_chain("mx.example.org", port, 2, "127.0.0.1")


@unittest.skipUnless(OPENSSL, "needs the openssl command")
class Main(unittest.TestCase):
    """The command line with a saved chain and given records: no network."""

    @classmethod
    def setUpClass(cls):
        cls.c = Certificates.make()

    def main(self, *argv, entry="main"):
        out = io.StringIO()
        with mock.patch(
            "sys.argv", ["check_dane_smtp", "--host", "mx.example.org", *argv]
        ):
            with mock.patch("signal.alarm", lambda _s: 0), mock.patch("signal.signal"):
                with redirect_stdout(out):
                    code = getattr(check, entry)()
        return code, out.getvalue()

    @staticmethod
    def text(record):
        return " ".join(str(part) for part in record)

    def test_exit_codes(self):
        c, chain = self.c, ("--chain-file", self.c.path("rsa-chain.pem"))
        for records, legs, code in (
            ((c.rsa_leaf, c.rsa_ca), "both", check.OK),
            ((c.rsa_leaf,), "both", check.WARNING),
            ((c.rsa_leaf,), "any", check.OK),
            ((c.ec_leaf, c.ec_ca), "both", check.CRITICAL),
        ):
            args = [arg for record in records for arg in ("--tlsa", self.text(record))]
            with self.subTest(records=len(records), legs=legs):
                got, text = self.main(*chain, "--legs", legs, *args)
                self.assertEqual(got, code, text)

    def test_no_certificate_is_unknown(self):
        empty = self.c.path("empty.pem")
        pathlib.Path(empty).write_text("", encoding="ascii")
        for path in (empty, self.c.path("missing.pem")):
            with self.subTest(path=pathlib.Path(path).name):
                got, text = self.main(
                    "--chain-file", path, "--tlsa", self.text(self.c.rsa_leaf)
                )
                self.assertEqual(got, check.UNKNOWN, text)

    def test_error_in_the_check_is_unknown(self):
        """A traceback leaves with exit code 1, which Icinga reads as WARNING."""
        self.assertTrue(
            hasattr(check, "run"), "the plugin has no entry point that catches errors"
        )
        with mock.patch.object(check, "judge", side_effect=KeyError("boom")):
            got, text = self.main(
                "--chain-file", self.c.path("rsa-chain.pem"),
                "--tlsa", self.text(self.c.rsa_leaf), entry="run",
            )  # fmt: skip
        self.assertEqual(got, check.UNKNOWN, text)
        self.assertTrue(text.startswith("UNKNOWN"), text)

    def test_dns_runs_in_parallel_within_icingas_timeout(self):
        """Four silent resolvers and two mail domains must not add up past 60 s."""
        self.assertTrue(
            hasattr(check, "gather"), "DNS and SMTP are not gathered in parallel"
        )
        started = []

        def slow(*_args, **_kwargs):
            started.append(time.monotonic())
            time.sleep(0.5)
            return None

        begin = time.monotonic()
        with mock.patch.object(check, "query", slow):
            got, text = self.main(
                "--chain-file", self.c.path("rsa-chain.pem"),
                "--domain", "example.org", "--domain", "example.net",
            )  # fmt: skip
        self.assertEqual(got, check.UNKNOWN, text)
        # 4 resolvers x 2 tries plus 2 domains x 4 resolvers one after another would be 8 s
        self.assertLess(time.monotonic() - begin, 4.5)

    def test_address_families_with_different_certificates(self):
        self.assertTrue(
            hasattr(check, "gather"), "only one address family is looked at"
        )
        c = self.c
        records = {c.rsa_leaf, c.rsa_ca, c.ec_ca}
        states = {"a": ("secure", records, 90000)}
        for chains, code in (
            ({"IPv4": c.rsa_chain, "IPv6": c.rsa_chain}, check.OK),
            ({"IPv4": c.rsa_chain, "IPv6": c.ec_chain}, check.WARNING),
        ):
            with self.subTest(code=code):
                with mock.patch.object(
                    check, "gather", lambda *_a, c=chains: (c, {}, states, {})
                ):
                    got, text = self.main("--legs", "both")
                self.assertEqual(got, code, text)
        unpinned = {"a": ("secure", {c.rsa_leaf, c.rsa_ca}, 90000)}
        both = {"IPv4": c.rsa_chain, "IPv6": c.ec_chain}
        with mock.patch.object(check, "gather", lambda *_a: (both, {}, unpinned, {})):
            got, text = self.main("--legs", "both")
        self.assertEqual(got, check.CRITICAL, text)
        # one family unreachable from the monitoring host is no finding
        one = ({"IPv4": c.rsa_chain}, {"IPv6": "OSError"}, states, {})
        with mock.patch.object(check, "gather", lambda *_a: one):
            got, text = self.main("--legs", "both")
        self.assertEqual(got, check.OK, text)
        self.assertIn("IPv6", text)


if __name__ == "__main__":
    unittest.main()
