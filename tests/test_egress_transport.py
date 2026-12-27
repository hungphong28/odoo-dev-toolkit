import os
import socket
import struct
import unittest

from egress_policy import Decision, PolicyDenied
from egress_transport import (
    TransportDenied,
    connect_pinned,
    identify_peer,
    parse_connect,
    plan_connection,
)


VALID = (
    b"CONNECT chatgpt.com:443 HTTP/1.1\r\n"
    b"Host: chatgpt.com:443\r\n\r\n"
)


class FakePeer:
    family = socket.AF_UNIX

    def __init__(self, uid=995, gid=985, pid=123):
        self.uid = uid
        self.gid = gid
        self.pid = pid

    def getsockopt(self, level, option, size):
        assert level == socket.SOL_SOCKET
        assert option == socket.SO_PEERCRED
        return struct.pack(
            "3i", self.pid, self.uid, self.gid
        )


class FakeUpstream:
    def __init__(self, fail=False, mismatch=False):
        self.fail = fail
        self.mismatch = mismatch
        self.closed = False
        self.destination = None

    def settimeout(self, value):
        self.timeout = value

    def connect(self, destination):
        self.destination = destination

        if self.fail:
            raise OSError("synthetic connection failure")

    def getpeername(self):
        if self.mismatch:
            return ("1.1.1.1", 443)

        return self.destination

    def close(self):
        self.closed = True


class TransportTests(unittest.TestCase):

    def setUp(self):
        self.identities = {
            995: ("codex", 985),
            994: ("claude", 984),
            993: ("gemini", 983),
        }

    def test_valid_connect(self):
        result = parse_connect(VALID)
        self.assertEqual(result.host, "chatgpt.com")
        self.assertEqual(result.port, 443)

    def test_case_normalization(self):
        result = parse_connect(
            VALID.replace(
                b"chatgpt.com", b"CHATGPT.COM"
            )
        )
        self.assertEqual(result.host, "chatgpt.com")

    def test_invalid_requests(self):
        cases = {
            "method": VALID.replace(
                b"CONNECT", b"GET"
            ),
            "port": VALID.replace(
                b":443", b":80"
            ),
            "http_version": VALID.replace(
                b"HTTP/1.1", b"HTTP/1.0"
            ),
            "incomplete": VALID[:-2],
            "body": VALID + b"body",
            "second_request": VALID + VALID,
            "oversize": b"A" * 8193,
            "lf_only": VALID.replace(
                b"\r\n", b"\n"
            ),
            "ip_literal": VALID.replace(
                b"chatgpt.com", b"8.8.8.8"
            ),
            "credentials": VALID.replace(
                b"chatgpt.com", b"user@chatgpt.com"
            ),
            "absolute_url": VALID.replace(
                b"chatgpt.com", b"https://chatgpt.com"
            ),
            "control": VALID.replace(
                b"Host:", b"Host:\x00"
            ),
            "unicode": VALID.replace(
                b"chatgpt.com", b"\xff.com"
            ),
            "missing_host": (
                b"CONNECT chatgpt.com:443 HTTP/1.1"
                b"\r\n\r\n"
            ),
            "mismatch": VALID.replace(
                b"Host: chatgpt.com",
                b"Host: example.com"
            ),
            "duplicate_host": VALID[:-2] + (
                b"Host: chatgpt.com:443\r\n\r\n"
            ),
            "content_length": VALID[:-2] + (
                b"Content-Length: 0\r\n\r\n"
            ),
            "transfer_encoding": VALID[:-2] + (
                b"Transfer-Encoding: chunked\r\n\r\n"
            ),
            "proxy_auth": VALID[:-2] + (
                b"Proxy-Authorization: secret\r\n\r\n"
            ),
            "folded_header": VALID[:-2] + (
                b" continuation\r\n\r\n"
            ),
            "spoofed_provider": VALID[:-2] + (
                b"X-Provider: claude\r\n\r\n"
            ),
            "connection_upgrade": VALID[:-2] + (
                b"Connection: upgrade\r\n\r\n"
            ),
        }

        for name, raw in cases.items():
            with self.subTest(name=name):
                with self.assertRaises(TransportDenied):
                    parse_connect(raw)

    def test_allowed_optional_headers(self):
        raw = VALID[:-2] + (
            b"User-Agent: test\r\n"
            b"Proxy-Connection: keep-alive\r\n\r\n"
        )

        self.assertEqual(
            parse_connect(raw).host,
            "chatgpt.com",
        )

    def test_known_peer(self):
        result = identify_peer(
            FakePeer(), self.identities
        )
        self.assertEqual(result.provider, "codex")

    def test_root_denied(self):
        with self.assertRaises(TransportDenied):
            identify_peer(
                FakePeer(uid=0),
                self.identities,
            )

    def test_unknown_uid_denied(self):
        with self.assertRaises(TransportDenied):
            identify_peer(
                FakePeer(uid=1234),
                self.identities,
            )

    def test_wrong_gid_denied(self):
        with self.assertRaises(TransportDenied):
            identify_peer(
                FakePeer(gid=984),
                self.identities,
            )

    def test_non_unix_denied(self):
        peer = FakePeer()
        peer.family = socket.AF_INET

        with self.assertRaises(TransportDenied):
            identify_peer(peer, self.identities)

    def test_real_kernel_peer_credentials(self):
        left, right = socket.socketpair()

        try:
            raw = left.getsockopt(
                socket.SOL_SOCKET,
                socket.SO_PEERCRED,
                struct.calcsize("3i"),
            )

            pid, uid, gid = struct.unpack("3i", raw)

            self.assertEqual(pid, os.getpid())
            self.assertEqual(uid, os.getuid())
            self.assertEqual(gid, os.getgid())

        finally:
            left.close()
            right.close()

    def plan(self, **overrides):
        params = {
            "connection": FakePeer(),
            "raw_request": VALID,
            "identities": self.identities,
            "approved_hosts": {
                "codex": ["chatgpt.com"]
            },
            "protected_addresses": [],
            "resolver": lambda *a, **k: [
                (
                    socket.AF_INET,
                    socket.SOCK_STREAM,
                    socket.IPPROTO_TCP,
                    "",
                    ("8.8.8.8", 443),
                )
            ],
        }

        params.update(overrides)

        return plan_connection(**params)

    def test_plan_allowed(self):
        peer, decision = self.plan()

        self.assertEqual(peer.provider, "codex")
        self.assertEqual(
            decision.addresses, ("8.8.8.8",)
        )
        self.assertFalse(
            decision.execution_authorized
        )

    def test_default_deny_before_dns(self):
        def forbidden(*args, **kwargs):
            self.fail("DNS must not be called")

        with self.assertRaises(TransportDenied):
            self.plan(
                approved_hosts={},
                resolver=forbidden,
            )

    def test_cross_provider_before_dns(self):
        def forbidden(*args, **kwargs):
            self.fail("DNS must not be called")

        with self.assertRaises(TransportDenied):
            self.plan(
                connection=FakePeer(
                    uid=994, gid=984
                ),
                resolver=forbidden,
            )

    def test_paid_api_before_dns(self):
        def forbidden(*args, **kwargs):
            self.fail("DNS must not be called")

        with self.assertRaises(TransportDenied):
            self.plan(
                raw_request=VALID.replace(
                    b"chatgpt.com",
                    b"api.openai.com",
                ),
                approved_hosts={
                    "codex": ["api.openai.com"]
                },
                resolver=forbidden,
            )

    def test_protected_ip_denied(self):
        with self.assertRaises(PolicyDenied):
            self.plan(
                protected_addresses=["8.8.8.8"]
            )

    def decision(self, addresses=("8.8.8.8",)):
        return Decision(
            "codex",
            "chatgpt.com",
            443,
            addresses,
        )

    def test_numeric_ipv4_connection(self):
        upstream = FakeUpstream()

        result = connect_pinned(
            self.decision(),
            protected_addresses=[],
            socket_factory=lambda *a: upstream,
        )

        self.assertIs(result, upstream)
        self.assertEqual(
            upstream.destination,
            ("8.8.8.8", 443),
        )

    def test_numeric_ipv6_connection(self):
        upstream = FakeUpstream()

        result = connect_pinned(
            self.decision(
                ("2606:4700:4700::1111",)
            ),
            protected_addresses=[],
            socket_factory=lambda *a: upstream,
        )

        self.assertEqual(
            result.destination,
            ("2606:4700:4700::1111", 443, 0, 0),
        )

    def test_private_ip_revalidation(self):
        with self.assertRaises(PolicyDenied):
            connect_pinned(
                self.decision(("127.0.0.1",)),
                protected_addresses=[],
                socket_factory=lambda *a: self.fail(
                    "socket creation forbidden"
                ),
            )

    def test_protected_ip_revalidation(self):
        with self.assertRaises(PolicyDenied):
            connect_pinned(
                self.decision(),
                protected_addresses=["8.8.8.8"],
                socket_factory=lambda *a: self.fail(
                    "socket creation forbidden"
                ),
            )

    def test_connected_peer_mismatch(self):
        upstream = FakeUpstream(mismatch=True)

        with self.assertRaises(TransportDenied):
            connect_pinned(
                self.decision(),
                protected_addresses=[],
                socket_factory=lambda *a: upstream,
            )

        self.assertTrue(upstream.closed)

    def test_connection_failure_cleanup(self):
        upstream = FakeUpstream(fail=True)

        with self.assertRaises(TransportDenied):
            connect_pinned(
                self.decision(),
                protected_addresses=[],
                socket_factory=lambda *a: upstream,
            )

        self.assertTrue(upstream.closed)

    def test_fallback_to_verified_address(self):
        first = FakeUpstream(fail=True)
        second = FakeUpstream()

        sockets = iter([first, second])

        result = connect_pinned(
            self.decision(
                ("8.8.8.8", "1.1.1.1")
            ),
            protected_addresses=[],
            socket_factory=lambda *a: next(sockets),
        )

        self.assertTrue(first.closed)
        self.assertIs(result, second)
        self.assertEqual(
            result.destination,
            ("1.1.1.1", 443),
        )

    def test_invalid_timeout(self):
        for timeout in (0, -1, 31, "5", True):
            with self.subTest(timeout=timeout):
                with self.assertRaises(TransportDenied):
                    connect_pinned(
                        self.decision(),
                        protected_addresses=[],
                        timeout=timeout,
                        socket_factory=lambda *a: self.fail(
                            "socket creation forbidden"
                        ),
                    )


if __name__ == "__main__":
    unittest.main()
