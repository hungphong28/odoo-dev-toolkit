"""Offline-testable egress transport primitives.

No daemon, listener, online authorization, TLS tunnel,
credential broker or agent execution is enabled here.
"""

import ipaddress
import re
import socket
import struct
from dataclasses import dataclass

from egress_policy import (
    CANDIDATE_ENDPOINTS,
    PolicyDenied,
    evaluate,
    normalize_host,
    resolve_public,
    validate_public_ip,
)

MAX_HEADER_BYTES = 8192
MAX_HEADERS = 32

TOKEN = re.compile(
    r"[!#$%&'*+\-.^_`|~0-9A-Za-z]+"
)

AUTHORITY = re.compile(
    r"([A-Za-z0-9.-]+):443"
)


class TransportDenied(ValueError):
    pass


@dataclass(frozen=True)
class ConnectRequest:
    host: str
    port: int


@dataclass(frozen=True)
class PeerIdentity:
    pid: int
    uid: int
    gid: int
    provider: str


def parse_authority(value):
    match = AUTHORITY.fullmatch(value)

    if not match:
        raise TransportDenied("INVALID_AUTHORITY")

    try:
        host = normalize_host(match.group(1))
    except PolicyDenied as exc:
        raise TransportDenied("INVALID_HOST") from exc

    return ConnectRequest(host, 443)


def parse_connect(raw):
    if not isinstance(raw, bytes):
        raise TransportDenied("INVALID_REQUEST_TYPE")

    if not raw or len(raw) > MAX_HEADER_BYTES:
        raise TransportDenied("HEADER_SIZE_DENIED")

    if not raw.endswith(b"\r\n\r\n"):
        raise TransportDenied("INCOMPLETE_HEADERS")

    if raw.count(b"\r\n\r\n") != 1:
        raise TransportDenied("EXTRA_REQUEST_DATA")

    try:
        text = raw.decode("ascii")
    except UnicodeDecodeError as exc:
        raise TransportDenied("NON_ASCII_REQUEST") from exc

    lines = text[:-4].split("\r\n")

    if len(lines) - 1 > MAX_HEADERS:
        raise TransportDenied("TOO_MANY_HEADERS")

    for line in lines:
        if any(ord(c) < 32 or ord(c) == 127 for c in line):
            raise TransportDenied("CONTROL_CHARACTER")

    parts = lines[0].split(" ")

    if len(parts) != 3:
        raise TransportDenied("INVALID_REQUEST_LINE")

    method, authority, version = parts

    if method != "CONNECT":
        raise TransportDenied("METHOD_DENIED")

    if version != "HTTP/1.1":
        raise TransportDenied("HTTP_VERSION_DENIED")

    request = parse_authority(authority)

    headers = {}

    for line in lines[1:]:
        if line.startswith((" ", "\t")):
            raise TransportDenied("FOLDED_HEADER")

        if ":" not in line:
            raise TransportDenied("INVALID_HEADER")

        name, value = line.split(":", 1)

        if not TOKEN.fullmatch(name):
            raise TransportDenied("INVALID_HEADER_NAME")

        name = name.lower()

        if name in headers:
            raise TransportDenied("DUPLICATE_HEADER")

        headers[name] = value.strip(" ")

    # Strict prototype: no body, proxy credentials,
    # forwarding headers or arbitrary extensions.
    allowed = {
        "host",
        "user-agent",
        "connection",
        "proxy-connection",
    }

    if set(headers) - allowed:
        raise TransportDenied("HEADER_DENIED")

    if "host" not in headers:
        raise TransportDenied("HOST_REQUIRED")

    if parse_authority(headers["host"]) != request:
        raise TransportDenied("HOST_MISMATCH")

    for name in ("connection", "proxy-connection"):
        if name in headers:
            if headers[name].lower() not in {
                "keep-alive", "close"
            }:
                raise TransportDenied("CONNECTION_DENIED")

    return request


def identify_peer(connection, identities):
    if connection.family != socket.AF_UNIX:
        raise TransportDenied("UNIX_SOCKET_REQUIRED")

    if not hasattr(socket, "SO_PEERCRED"):
        raise TransportDenied("PEER_CREDENTIALS_UNAVAILABLE")

    size = struct.calcsize("3i")

    raw = connection.getsockopt(
        socket.SOL_SOCKET,
        socket.SO_PEERCRED,
        size,
    )

    pid, uid, gid = struct.unpack("3i", raw)

    if pid <= 0 or uid <= 0:
        raise TransportDenied("INVALID_PEER")

    record = identities.get(uid)

    if not record:
        raise TransportDenied("UNKNOWN_PEER")

    provider, expected_gid = record

    if provider not in CANDIDATE_ENDPOINTS:
        raise TransportDenied("UNKNOWN_PROVIDER")

    if gid != expected_gid:
        raise TransportDenied("PEER_GROUP_MISMATCH")

    return PeerIdentity(pid, uid, gid, provider)


def plan_connection(
    connection,
    raw_request,
    *,
    identities,
    approved_hosts,
    protected_addresses,
    resolver=socket.getaddrinfo,
):
    peer = identify_peer(connection, identities)
    request = parse_connect(raw_request)

    # Reject unauthorized domains before DNS lookup.
    if request.host not in CANDIDATE_ENDPOINTS[peer.provider]:
        raise TransportDenied("PROVIDER_HOST_DENIED")

    hosts = approved_hosts.get(peer.provider, ())

    if request.host not in hosts:
        raise TransportDenied("HOST_NOT_APPROVED")

    # Preliminary policy validation, without external DNS.
    from egress_policy import API_KEY_ENDPOINTS

    if request.host in API_KEY_ENDPOINTS:
        raise TransportDenied("PAID_API_ENDPOINT_DENIED")

    addresses = resolve_public(
        request.host,
        resolver=resolver,
    )

    decision = evaluate(
        peer.provider,
        request.host,
        request.port,
        addresses,
        approved_hosts=hosts,
        protected_addresses=protected_addresses,
    )

    return peer, decision


def connect_pinned(
    decision,
    *,
    protected_addresses,
    socket_factory=socket.socket,
    timeout=5,
):
    """Connect only to a numeric, revalidated address.

    This primitive is not an authorization broker.
    It must not be exposed directly to agents.
    """

    if type(timeout) not in (int, float):
        raise TransportDenied("INVALID_TIMEOUT")

    if not 0 < timeout <= 30:
        raise TransportDenied("INVALID_TIMEOUT")

    checked = evaluate(
        decision.provider,
        decision.host,
        decision.port,
        decision.addresses,
        approved_hosts=(decision.host,),
        protected_addresses=protected_addresses,
    )

    last_error = None

    for address in checked.addresses:
        address = validate_public_ip(address)
        ip = ipaddress.ip_address(address)

        family = (
            socket.AF_INET
            if ip.version == 4
            else socket.AF_INET6
        )

        destination = (
            (address, 443)
            if ip.version == 4
            else (address, 443, 0, 0)
        )

        upstream = socket_factory(
            family,
            socket.SOCK_STREAM,
            socket.IPPROTO_TCP,
        )

        try:
            upstream.settimeout(timeout)

            # No hostname is passed to connect().
            upstream.connect(destination)

            actual = upstream.getpeername()

            if (
                ipaddress.ip_address(actual[0]) != ip
                or actual[1] != 443
            ):
                raise TransportDenied(
                    "CONNECTED_PEER_MISMATCH"
                )

            return upstream

        except OSError as exc:
            last_error = exc
            upstream.close()

        except BaseException:
            upstream.close()
            raise

    raise TransportDenied(
        "UPSTREAM_CONNECTION_FAILED"
    ) from last_error
