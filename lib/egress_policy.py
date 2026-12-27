"""Deny-default provider egress policy.

Policy evaluation only. Does not open sockets,
configure firewalls, authorize credentials,
or provide a complete network sandbox.
"""

import ipaddress
import re
import socket
from dataclasses import dataclass
from urllib.parse import urlsplit


PROVIDERS = frozenset({
    "codex", "claude", "gemini", "antigravity"
})

HOST_PATTERN = re.compile(
    r"(?=.{1,253}$)"
    r"(?:[a-z0-9](?:[a-z0-9-]{0,61}"
    r"[a-z0-9])?\.)+"
    r"[a-z0-9](?:[a-z0-9-]{0,61}"
    r"[a-z0-9])?"
)

# Candidate endpoint registry.
# Native authentication compatibility is not
# yet verified. No online execution is enabled.

CANDIDATE_ENDPOINTS = {
    # Exact hosts observed in successful bounded OAuth QA.
    # Candidate membership is not an execution grant.
    "antigravity": frozenset({
        "oauth2.googleapis.com",
        "daily-cloudcode-pa.googleapis.com",
        "www.googleapis.com",
    }),
    "codex": frozenset({
        "auth.openai.com",
        "chatgpt.com",
        "api.openai.com",
    }),
    "claude": frozenset({
        "claude.ai",
        "console.anthropic.com",
        "api.anthropic.com",
    }),
    "gemini": frozenset({
        "accounts.google.com",
        "oauth2.googleapis.com",
        "cloudcode-pa.googleapis.com",
        "generativelanguage.googleapis.com",
    }),
}

# Denied unless paid API access is explicitly
# approved through a future trusted broker.

API_KEY_ENDPOINTS = frozenset({
    "api.openai.com",
    "generativelanguage.googleapis.com",
})

BLOCKED_NETWORKS = tuple(
    ipaddress.ip_network(value)
    for value in (
        "0.0.0.0/8",
        "10.0.0.0/8",
        "100.64.0.0/10",
        "127.0.0.0/8",
        "169.254.0.0/16",
        "172.16.0.0/12",
        "192.168.0.0/16",
        "198.18.0.0/15",
        "224.0.0.0/4",
        "240.0.0.0/4",
        "::/128",
        "::1/128",
        "::ffff:0:0/96",
        "64:ff9b::/96",
        "64:ff9b:1::/48",
        "2001::/32",
        "2002::/16",
        "fc00::/7",
        "fe80::/10",
        "ff00::/8",
    )
)


class PolicyDenied(ValueError):
    pass


def normalize_host(host):
    if not isinstance(host, str):
        raise PolicyDenied("INVALID_HOST")

    if not host or not host.isascii():
        raise PolicyDenied("INVALID_HOST")

    host = host.lower()

    if not HOST_PATTERN.fullmatch(host):
        raise PolicyDenied("INVALID_HOST")

    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        raise PolicyDenied("IP_LITERAL_DENIED")

    return host


def validate_public_ip(value):
    try:
        ip = ipaddress.ip_address(value)
    except ValueError as exc:
        raise PolicyDenied("INVALID_ADDRESS") from exc

    if (
        not ip.is_global
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
        or ip.is_loopback
        or ip.is_link_local
        or getattr(ip, "scope_id", None)
    ):
        raise PolicyDenied("NON_PUBLIC_ADDRESS")

    for network in BLOCKED_NETWORKS:
        if ip.version == network.version:
            if ip in network:
                raise PolicyDenied("BLOCKED_NETWORK")

    return str(ip)


@dataclass(frozen=True)
class Decision:
    provider: str
    host: str
    port: int
    addresses: tuple

    # A decision is not an execution approval.
    execution_authorized: bool = False


def evaluate(
    provider,
    host,
    port,
    resolved_addresses,
    *,
    approved_hosts=(),
    protected_addresses=(),
):
    if provider not in PROVIDERS:
        raise PolicyDenied("UNKNOWN_PROVIDER")

    host = normalize_host(host)

    if type(port) is not int or port != 443:
        raise PolicyDenied("PORT_DENIED")

    if host not in CANDIDATE_ENDPOINTS[provider]:
        raise PolicyDenied("PROVIDER_HOST_DENIED")

    if host not in approved_hosts:
        raise PolicyDenied("HOST_NOT_APPROVED")

    if host in API_KEY_ENDPOINTS:
        raise PolicyDenied("PAID_API_ENDPOINT_DENIED")

    protected = set()

    for value in protected_addresses:
        try:
            protected.add(
                ipaddress.ip_address(value)
            )
        except ValueError as exc:
            raise PolicyDenied(
                "INVALID_PROTECTED_ADDRESS"
            ) from exc

    if isinstance(resolved_addresses, (str, bytes)):
        raise PolicyDenied("INVALID_DNS_RESULT")

    addresses = tuple(resolved_addresses)

    if not addresses or len(addresses) > 64:
        raise PolicyDenied("INVALID_DNS_RESULT")

    verified = []

    for value in addresses:
        address = validate_public_ip(value)

        if ipaddress.ip_address(address) in protected:
            raise PolicyDenied(
                "PROTECTED_DESTINATION"
            )

        if address not in verified:
            verified.append(address)

    return Decision(
        provider=provider,
        host=host,
        port=port,
        addresses=tuple(verified),
    )


def parse_https_url(url):
    if not isinstance(url, str):
        raise PolicyDenied("INVALID_URL")

    if not url.isascii():
        raise PolicyDenied("INVALID_URL")

    if any(
        ord(char) <= 32 or ord(char) == 127
        for char in url
    ):
        raise PolicyDenied("INVALID_URL")

    if "\\" in url:
        raise PolicyDenied("INVALID_URL")

    try:
        parsed = urlsplit(url)

        if parsed.scheme != "https":
            raise PolicyDenied("HTTPS_REQUIRED")

        if parsed.username or parsed.password:
            raise PolicyDenied("URL_CREDENTIALS_DENIED")

        if "@" in parsed.netloc:
            raise PolicyDenied("URL_CREDENTIALS_DENIED")

        if parsed.fragment:
            raise PolicyDenied("URL_FRAGMENT_DENIED")

        host = normalize_host(parsed.hostname)

        port = (
            443 if parsed.port is None
            else parsed.port
        )

        if port != 443:
            raise PolicyDenied("PORT_DENIED")

    except PolicyDenied:
        raise
    except (ValueError, TypeError) as exc:
        raise PolicyDenied("INVALID_URL") from exc

    return host, port


def resolve_public(host, resolver=socket.getaddrinfo):
    host = normalize_host(host)

    records = resolver(
        host,
        443,
        type=socket.SOCK_STREAM,
        proto=socket.IPPROTO_TCP,
    )

    addresses = []

    for family, _, _, _, sockaddr in records:
        if family not in (
            socket.AF_INET,
            socket.AF_INET6,
        ):
            raise PolicyDenied("ADDRESS_FAMILY_DENIED")

        address = validate_public_ip(sockaddr[0])

        if address not in addresses:
            addresses.append(address)

    if not addresses or len(addresses) > 64:
        raise PolicyDenied("INVALID_DNS_RESULT")

    return tuple(addresses)
