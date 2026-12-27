"""Offline gateway integration and security primitives.

No online listener or provider execution is enabled.
TLS SNI inspection is not complete TLS destination
authentication and does not authorize online use.
"""

import math
import select
import socket
import threading
import time
from dataclasses import dataclass

from egress_policy import normalize_host
from egress_transport import (
    MAX_HEADER_BYTES,
    identify_peer,
    parse_connect,
    plan_connection,
)

MAX_TLS_RECORD = 18432
MAX_CLIENT_HELLO = 65536


class GatewayDenied(ValueError):
    pass


def read_exact(connection, length, deadline):
    if type(length) is not int:
        raise GatewayDenied("INVALID_LENGTH")

    if not 0 <= length <= MAX_CLIENT_HELLO:
        raise GatewayDenied("INVALID_LENGTH")

    data = bytearray()

    while len(data) < length:
        remaining = deadline - time.monotonic()

        if remaining <= 0:
            raise GatewayDenied("READ_DEADLINE")

        connection.settimeout(remaining)

        chunk = connection.recv(
            length - len(data)
        )

        if not chunk:
            raise GatewayDenied("UNEXPECTED_EOF")

        data.extend(chunk)

    return bytes(data)


def read_connect(connection, timeout=5):
    deadline = time.monotonic() + timeout
    data = bytearray()

    while len(data) < MAX_HEADER_BYTES:
        data.extend(
            read_exact(connection, 1, deadline)
        )

        if data.endswith(b"\r\n\r\n"):
            return bytes(data)

    raise GatewayDenied("HEADER_LIMIT")


class Cursor:

    def __init__(self, data):
        self.data = data
        self.pos = 0

    def take(self, size):
        if (
            size < 0
            or self.pos + size > len(self.data)
        ):
            raise GatewayDenied("TRUNCATED_TLS")

        result = self.data[
            self.pos:self.pos + size
        ]

        self.pos += size

        return result

    def number(self, size):
        return int.from_bytes(
            self.take(size), "big"
        )

    def vector(self, length_size):
        return self.take(
            self.number(length_size)
        )

    def finished(self):
        return self.pos == len(self.data)


def parse_client_hello(data):
    if not isinstance(data, bytes):
        raise GatewayDenied("INVALID_TLS_TYPE")

    if len(data) > MAX_CLIENT_HELLO:
        raise GatewayDenied("TLS_SIZE_LIMIT")

    outer = Cursor(data)

    if outer.number(1) != 1:
        raise GatewayDenied("CLIENT_HELLO_REQUIRED")

    body = Cursor(outer.vector(3))

    if not outer.finished():
        raise GatewayDenied("EXTRA_HANDSHAKE_DATA")

    version = body.take(2)

    if version != b"\x03\x03":
        raise GatewayDenied("TLS_VERSION_DENIED")

    body.take(32)

    session_id = body.vector(1)

    if len(session_id) > 32:
        raise GatewayDenied("INVALID_SESSION_ID")

    suites = body.vector(2)

    if not suites or len(suites) % 2:
        raise GatewayDenied("INVALID_CIPHER_SUITES")

    compression = body.vector(1)

    if compression != b"\x00":
        raise GatewayDenied("COMPRESSION_DENIED")

    extensions = Cursor(body.vector(2))

    if not body.finished():
        raise GatewayDenied("EXTRA_CLIENT_HELLO_DATA")

    seen = set()
    hostname = None

    while not extensions.finished():
        kind = extensions.number(2)
        value = extensions.vector(2)

        if kind in seen:
            raise GatewayDenied("DUPLICATE_EXTENSION")

        seen.add(kind)

        # Reject encrypted ClientHello.
        if kind in (0xFE0D, 0xFFCE):
            raise GatewayDenied("ECH_DENIED")

        if kind != 0:
            continue

        sni = Cursor(value)
        names = Cursor(sni.vector(2))

        if not sni.finished():
            raise GatewayDenied("INVALID_SNI")

        if names.number(1) != 0:
            raise GatewayDenied("INVALID_SNI_TYPE")

        raw = names.vector(2)

        if not names.finished():
            raise GatewayDenied("MULTIPLE_SNI_NAMES")

        try:
            hostname = normalize_host(
                raw.decode("ascii")
            )
        except (ValueError, UnicodeError) as exc:
            raise GatewayDenied(
                "INVALID_SNI_HOST"
            ) from exc

    if hostname is None:
        raise GatewayDenied("SNI_REQUIRED")

    return hostname


def inspect_tls(connection, expected_host, timeout=5):
    deadline = time.monotonic() + timeout

    records = bytearray()
    handshake = bytearray()
    expected_length = None

    while True:
        header = read_exact(
            connection, 5, deadline
        )

        if header[0] != 22:
            raise GatewayDenied(
                "TLS_HANDSHAKE_REQUIRED"
            )

        if header[1:3] not in (
            b"\x03\x01",
            b"\x03\x03",
        ):
            raise GatewayDenied(
                "TLS_RECORD_VERSION_DENIED"
            )

        length = int.from_bytes(
            header[3:5], "big"
        )

        if not 0 < length <= MAX_TLS_RECORD:
            raise GatewayDenied(
                "TLS_RECORD_LIMIT"
            )

        payload = read_exact(
            connection, length, deadline
        )

        records.extend(header)
        records.extend(payload)
        handshake.extend(payload)

        if len(records) > MAX_CLIENT_HELLO:
            raise GatewayDenied(
                "TLS_TOTAL_LIMIT"
            )

        if len(handshake) >= 4:
            if handshake[0] != 1:
                raise GatewayDenied(
                    "CLIENT_HELLO_REQUIRED"
                )

            expected_length = 4 + int.from_bytes(
                handshake[1:4], "big"
            )

            if expected_length > MAX_CLIENT_HELLO:
                raise GatewayDenied(
                    "CLIENT_HELLO_LIMIT"
                )

        if (
            expected_length is not None
            and len(handshake) >= expected_length
        ):
            if len(handshake) != expected_length:
                raise GatewayDenied(
                    "EXTRA_HANDSHAKE_DATA"
                )

            break

    hostname = parse_client_hello(
        bytes(handshake)
    )

    if hostname != normalize_host(expected_host):
        raise GatewayDenied("TLS_SNI_MISMATCH")

    return bytes(records)


@dataclass(frozen=True)
class JobLease:
    provider: str
    uid: int
    gid: int
    cgroup: str
    expires_at: float


def peer_cgroup(pid):
    if type(pid) is not int or pid <= 0:
        raise GatewayDenied("INVALID_PID")

    with open(
        f"/proc/{pid}/cgroup",
        encoding="utf-8",
    ) as stream:
        lines = stream.read().splitlines()

    unified = [
        line[3:]
        for line in lines
        if line.startswith("0::")
    ]

    if len(unified) != 1:
        raise GatewayDenied(
            "CGROUP_V2_REQUIRED"
        )

    return unified[0]


def verify_lease(
    peer,
    lease,
    *,
    cgroup_reader=peer_cgroup,
    clock=time.monotonic,
):
    if not isinstance(lease, JobLease):
        raise GatewayDenied("LEASE_REQUIRED")

    if (
        peer.provider != lease.provider
        or peer.uid != lease.uid
        or peer.gid != lease.gid
    ):
        raise GatewayDenied(
            "LEASE_IDENTITY_MISMATCH"
        )

    if not math.isfinite(lease.expires_at):
        raise GatewayDenied("INVALID_LEASE_EXPIRY")

    if clock() >= lease.expires_at:
        raise GatewayDenied("LEASE_EXPIRED")

    if (
        not lease.cgroup.startswith("/")
        or lease.cgroup == "/"
    ):
        raise GatewayDenied("INVALID_CGROUP")

    if cgroup_reader(peer.pid) != lease.cgroup:
        raise GatewayDenied("CGROUP_MISMATCH")

    return True


class ConnectionBudget:

    def __init__(self, maximum=4):
        if type(maximum) is not int:
            raise GatewayDenied("INVALID_LIMIT")

        if not 1 <= maximum <= 32:
            raise GatewayDenied("INVALID_LIMIT")

        self.slots = threading.BoundedSemaphore(
            maximum
        )

    def __enter__(self):
        if not self.slots.acquire(blocking=False):
            raise GatewayDenied(
                "CONNECTION_LIMIT"
            )

        return self

    def __exit__(self, *args):
        self.slots.release()


def bounded_relay(
    left,
    right,
    *,
    max_bytes=8 * 1024 * 1024,
    idle_timeout=10,
    total_timeout=60,
    cancelled=lambda: False,
):
    if (
        type(max_bytes) is not int
        or not 1 <= max_bytes <= 128 * 1024 * 1024
    ):
        raise GatewayDenied("INVALID_BYTE_LIMIT")

    for value in (idle_timeout, total_timeout):
        if (
            type(value) not in (int, float)
            or not math.isfinite(value)
            or not 0 < value <= 3600
        ):
            raise GatewayDenied("INVALID_TIMEOUT")

    started = time.monotonic()
    activity = started
    transferred = 0

    active = {left, right}
    peers = {left: right, right: left}

    try:
        while active:
            if cancelled():
                raise GatewayDenied("CANCELLED")

            now = time.monotonic()

            remaining = min(
                total_timeout - (now - started),
                idle_timeout - (now - activity),
            )

            if remaining <= 0:
                raise GatewayDenied(
                    "RELAY_TIMEOUT"
                )

            ready, _, _ = select.select(
                list(active),
                [],
                [],
                min(remaining, 0.1),
            )

            for source in ready:
                chunk = source.recv(
                    min(
                        16384,
                        max_bytes - transferred + 1,
                    )
                )

                destination = peers[source]

                if not chunk:
                    active.remove(source)

                    destination.shutdown(
                        socket.SHUT_WR
                    )

                    continue

                if (
                    transferred + len(chunk)
                    > max_bytes
                ):
                    raise GatewayDenied(
                        "BYTE_LIMIT"
                    )

                remaining = min(
                    total_timeout
                    - (time.monotonic() - started),
                    idle_timeout,
                )

                if remaining <= 0:
                    raise GatewayDenied(
                        "RELAY_TIMEOUT"
                    )

                destination.settimeout(
                    min(remaining, 0.25)
                )

                destination.sendall(chunk)

                transferred += len(chunk)
                activity = time.monotonic()

        return transferred

    finally:
        left.close()
        right.close()


def offline_gateway_request(
    connection,
    *,
    identities,
    lease,
    approved_hosts,
    protected_addresses,
    resolver,
    cgroup_reader=peer_cgroup,
):
    """Integrate identity, job lease and policy.

    Deliberately never connects to an upstream.
    """

    peer = identify_peer(
        connection, identities
    )

    verify_lease(
        peer,
        lease,
        cgroup_reader=cgroup_reader,
    )

    raw = read_connect(connection)

    parse_connect(raw)

    _, decision = plan_connection(
        connection,
        raw,
        identities=identities,
        approved_hosts=approved_hosts,
        protected_addresses=protected_addresses,
        resolver=resolver,
    )

    return {
        "provider": peer.provider,
        "host": decision.host,
        "addresses": decision.addresses,
        "online_authorized": False,
        "execution_authorized": False,
    }
