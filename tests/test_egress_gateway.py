import os
import socket
import ssl
import threading
import time
import unittest

from egress_gateway import (
    ConnectionBudget,
    GatewayDenied,
    JobLease,
    bounded_relay,
    inspect_tls,
    offline_gateway_request,
    parse_client_hello,
    peer_cgroup,
    read_connect,
    verify_lease,
)

from egress_transport import (
    PeerIdentity,
    TransportDenied,
)


def hello(host="chatgpt.com"):
    context = ssl.SSLContext(
        ssl.PROTOCOL_TLS_CLIENT
    )

    incoming = ssl.MemoryBIO()
    outgoing = ssl.MemoryBIO()

    client = context.wrap_bio(
        incoming,
        outgoing,
        server_hostname=host,
    )

    try:
        client.do_handshake()
    except ssl.SSLWantReadError:
        pass

    return outgoing.read()


class GatewayTests(unittest.TestCase):

    def pair(self):
        left, right = socket.socketpair()

        self.addCleanup(left.close)
        self.addCleanup(right.close)

        return left, right

    def inspect(self, data, host="chatgpt.com"):
        left, right = self.pair()

        right.sendall(data)
        right.shutdown(socket.SHUT_WR)

        return inspect_tls(
            left, host, timeout=1
        )

    def test_native_ssl_client_hello(self):
        data = hello()

        self.assertEqual(
            self.inspect(data),
            data,
        )

    def test_sni_mismatch(self):
        with self.assertRaises(GatewayDenied):
            self.inspect(
                hello("example.com")
            )

    def test_missing_sni(self):
        context = ssl.SSLContext(
            ssl.PROTOCOL_TLS_CLIENT
        )

        context.check_hostname = False

        incoming = ssl.MemoryBIO()
        outgoing = ssl.MemoryBIO()

        client = context.wrap_bio(
            incoming, outgoing
        )

        with self.assertRaises(
            ssl.SSLWantReadError
        ):
            client.do_handshake()

        with self.assertRaises(GatewayDenied):
            self.inspect(outgoing.read())

    def test_plaintext_rejected(self):
        with self.assertRaises(GatewayDenied):
            self.inspect(b"GET / HTTP/1.1")

    def test_truncated_tls(self):
        with self.assertRaises(GatewayDenied):
            self.inspect(hello()[:-10])

    def test_invalid_tls_record_length(self):
        with self.assertRaises(GatewayDenied):
            self.inspect(
                b"\x16\x03\x03\xff\xff"
            )

    def test_empty_client_hello(self):
        with self.assertRaises(GatewayDenied):
            parse_client_hello(b"")

    def test_fragmented_tls_records(self):
        data = hello()

        size = int.from_bytes(
            data[3:5], "big"
        )

        payload = data[5:5 + size]

        self.assertEqual(
            len(data), 5 + size
        )

        def record(value):
            return (
                b"\x16\x03\x03"
                + len(value).to_bytes(2, "big")
                + value
            )

        fragmented = (
            record(payload[:12])
            + record(payload[12:])
        )

        self.assertEqual(
            self.inspect(fragmented),
            fragmented,
        )

    def test_connect_header_read(self):
        left, right = self.pair()

        raw = (
            b"CONNECT chatgpt.com:443 HTTP/1.1\r\n"
            b"Host: chatgpt.com:443\r\n\r\n"
        )

        right.sendall(raw)

        self.assertEqual(
            read_connect(left),
            raw,
        )

    def test_connect_header_limit(self):
        left, right = self.pair()

        right.sendall(b"A" * 8192)

        with self.assertRaises(GatewayDenied):
            read_connect(left)

    def test_connect_eof(self):
        left, right = self.pair()

        right.shutdown(socket.SHUT_WR)

        with self.assertRaises(GatewayDenied):
            read_connect(left)

    def lease(self, **overrides):
        values = {
            "provider": "codex",
            "uid": 995,
            "gid": 985,
            "cgroup": "/system.slice/test.service",
            "expires_at": 200,
        }

        values.update(overrides)

        return JobLease(**values)

    def verify(self, lease, **overrides):
        values = {
            "peer": PeerIdentity(
                123, 995, 985, "codex"
            ),
            "lease": lease,
            "cgroup_reader": lambda pid:
                "/system.slice/test.service",
            "clock": lambda: 100,
        }

        values.update(overrides)

        return verify_lease(**values)

    def test_valid_lease(self):
        self.assertTrue(
            self.verify(self.lease())
        )

    def test_missing_lease(self):
        with self.assertRaises(GatewayDenied):
            self.verify(None)

    def test_expired_lease(self):
        with self.assertRaises(GatewayDenied):
            self.verify(
                self.lease(expires_at=99)
            )

    def test_invalid_lease_expiry(self):
        with self.assertRaises(GatewayDenied):
            self.verify(
                self.lease(
                    expires_at=float("nan")
                )
            )

    def test_wrong_provider(self):
        with self.assertRaises(GatewayDenied):
            self.verify(
                self.lease(provider="claude")
            )

    def test_wrong_uid(self):
        with self.assertRaises(GatewayDenied):
            self.verify(
                self.lease(uid=994)
            )

    def test_wrong_gid(self):
        with self.assertRaises(GatewayDenied):
            self.verify(
                self.lease(gid=984)
            )

    def test_wrong_cgroup(self):
        with self.assertRaises(GatewayDenied):
            self.verify(
                self.lease(),
                cgroup_reader=lambda pid:
                    "/other.service",
            )

    def test_root_cgroup_denied(self):
        with self.assertRaises(GatewayDenied):
            self.verify(
                self.lease(cgroup="/")
            )

    def test_real_cgroup_reader(self):
        result = peer_cgroup(os.getpid())

        self.assertTrue(
            result.startswith("/")
        )

    def test_connection_budget(self):
        budget = ConnectionBudget(1)

        with budget:
            with self.assertRaises(GatewayDenied):
                with budget:
                    self.fail("limit bypass")

        with budget:
            pass

    def test_budget_exception_cleanup(self):
        budget = ConnectionBudget(1)

        with self.assertRaises(RuntimeError):
            with budget:
                raise RuntimeError("fixture")

        with budget:
            pass

    def test_invalid_budget(self):
        for value in (0, 33, True):
            with self.assertRaises(GatewayDenied):
                ConnectionBudget(value)

    def test_relay_bidirectional(self):
        client, left = self.pair()
        right, server = self.pair()

        client.settimeout(2)
        server.settimeout(2)

        result = []
        errors = []

        def run():
            try:
                result.append(
                    bounded_relay(
                        left,
                        right,
                        max_bytes=100,
                        idle_timeout=2,
                        total_timeout=3,
                    )
                )
            except Exception as exc:
                errors.append(exc)

        thread = threading.Thread(
            target=run, daemon=True
        )

        thread.start()

        client.sendall(b"hello")

        self.assertEqual(
            server.recv(5), b"hello"
        )

        server.sendall(b"world")

        self.assertEqual(
            client.recv(5), b"world"
        )

        client.shutdown(socket.SHUT_WR)
        server.shutdown(socket.SHUT_WR)

        thread.join(4)

        self.assertFalse(thread.is_alive())
        self.assertEqual(errors, [])
        self.assertEqual(result, [10])

    def test_relay_byte_limit(self):
        client, left = self.pair()
        right, server = self.pair()

        client.sendall(b"123456")

        with self.assertRaisesRegex(
            GatewayDenied, "BYTE_LIMIT"
        ):
            bounded_relay(
                left,
                right,
                max_bytes=5,
            )

        self.assertEqual(left.fileno(), -1)
        self.assertEqual(right.fileno(), -1)

    def test_relay_cancelled(self):
        client, left = self.pair()
        right, server = self.pair()

        with self.assertRaisesRegex(
            GatewayDenied, "CANCELLED"
        ):
            bounded_relay(
                left,
                right,
                cancelled=lambda: True,
            )

    def test_relay_idle_timeout(self):
        client, left = self.pair()
        right, server = self.pair()

        with self.assertRaisesRegex(
            GatewayDenied, "RELAY_TIMEOUT"
        ):
            bounded_relay(
                left,
                right,
                idle_timeout=0.1,
                total_timeout=1,
            )

    def test_relay_invalid_timeout(self):
        client, left = self.pair()
        right, server = self.pair()

        with self.assertRaises(GatewayDenied):
            bounded_relay(
                left,
                right,
                total_timeout=float("inf"),
            )

    def test_integrated_gateway_root_denied(self):
        if os.getuid() != 0:
            self.skipTest("root fixture required")

        left, right = self.pair()

        with self.assertRaises(TransportDenied):
            offline_gateway_request(
                left,
                identities={},
                lease=None,
                approved_hosts={},
                protected_addresses=[],
                resolver=lambda *a, **k:
                    self.fail("DNS forbidden"),
            )


if __name__ == "__main__":
    unittest.main()
