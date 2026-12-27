import socket
import unittest

from egress_policy import (
    PolicyDenied,
    evaluate,
    normalize_host,
    parse_https_url,
    resolve_public,
    validate_public_ip,
)


class EgressPolicyTests(unittest.TestCase):

    def decision(self, **overrides):
        params = {
            "provider": "codex",
            "host": "chatgpt.com",
            "port": 443,
            "resolved_addresses": ["8.8.8.8"],
            "approved_hosts": ["chatgpt.com"],
        }

        params.update(overrides)

        return evaluate(**params)

    def test_allowed_candidate(self):
        result = self.decision()
        self.assertEqual(result.host, "chatgpt.com")
        self.assertFalse(result.execution_authorized)

    def test_deny_default(self):
        with self.assertRaises(PolicyDenied):
            self.decision(approved_hosts=[])

    def test_unknown_provider(self):
        with self.assertRaises(PolicyDenied):
            self.decision(provider="unknown")

    def test_cross_provider_host(self):
        with self.assertRaises(PolicyDenied):
            self.decision(
                provider="claude"
            )

    def test_arbitrary_domain(self):
        with self.assertRaises(PolicyDenied):
            self.decision(
                host="example.com",
                approved_hosts=["example.com"],
            )

    def test_suffix_bypass(self):
        with self.assertRaises(PolicyDenied):
            self.decision(
                host="chatgpt.com.example.com",
                approved_hosts=[
                    "chatgpt.com.example.com"
                ],
            )

    def test_subdomain_not_implicitly_allowed(self):
        with self.assertRaises(PolicyDenied):
            self.decision(
                host="other.chatgpt.com",
                approved_hosts=[
                    "other.chatgpt.com"
                ],
            )

    def test_port_80(self):
        with self.assertRaises(PolicyDenied):
            self.decision(port=80)

    def test_port_string(self):
        with self.assertRaises(PolicyDenied):
            self.decision(port="443")

    def test_ip_literal(self):
        with self.assertRaises(PolicyDenied):
            normalize_host("8.8.8.8")

    def test_unicode_host(self):
        with self.assertRaises(PolicyDenied):
            normalize_host("chátgpt.com")

    def test_trailing_dot(self):
        with self.assertRaises(PolicyDenied):
            normalize_host("chatgpt.com.")

    def test_case_normalization(self):
        self.assertEqual(
            normalize_host("CHATGPT.COM"),
            "chatgpt.com",
        )

    def test_private_addresses(self):
        for address in (
            "10.0.0.1",
            "172.16.0.1",
            "192.168.1.1",
            "100.64.0.1",
            "127.0.0.1",
            "169.254.169.254",
            "0.0.0.0",
            "224.0.0.1",
            "240.0.0.1",
            "::1",
            "fc00::1",
            "fe80::1",
            "::ffff:127.0.0.1",
            "::ffff:8.8.8.8",
            "64:ff9b::a00:1",
            "2002:0a00:0001::1",
            "2001:0::1",
        ):
            with self.subTest(address=address):
                with self.assertRaises(PolicyDenied):
                    validate_public_ip(address)

    def test_public_ipv6(self):
        self.assertEqual(
            validate_public_ip(
                "2606:4700:4700::1111"
            ),
            "2606:4700:4700::1111",
        )

    def test_mixed_dns_rejected(self):
        with self.assertRaises(PolicyDenied):
            self.decision(
                resolved_addresses=[
                    "8.8.8.8",
                    "10.0.0.1",
                ]
            )

    def test_protected_public_ip(self):
        with self.assertRaises(PolicyDenied):
            self.decision(
                protected_addresses=[
                    "8.8.8.8"
                ]
            )

    def test_empty_dns(self):
        with self.assertRaises(PolicyDenied):
            self.decision(
                resolved_addresses=[]
            )

    def test_dns_string_rejected(self):
        with self.assertRaises(PolicyDenied):
            self.decision(
                resolved_addresses="8.8.8.8"
            )

    def test_duplicate_dns(self):
        result = self.decision(
            resolved_addresses=[
                "8.8.8.8",
                "8.8.8.8",
            ]
        )

        self.assertEqual(
            result.addresses,
            ("8.8.8.8",),
        )

    def test_paid_openai_endpoint(self):
        with self.assertRaises(PolicyDenied):
            self.decision(
                host="api.openai.com",
                approved_hosts=[
                    "api.openai.com"
                ],
            )

    def test_paid_gemini_endpoint(self):
        with self.assertRaises(PolicyDenied):
            self.decision(
                provider="gemini",
                host="generativelanguage.googleapis.com",
                approved_hosts=[
                    "generativelanguage.googleapis.com"
                ],
            )

    def test_https_url(self):
        self.assertEqual(
            parse_https_url(
                "https://chatgpt.com/path"
            ),
            ("chatgpt.com", 443),
        )

    def test_http_rejected(self):
        with self.assertRaises(PolicyDenied):
            parse_https_url(
                "http://chatgpt.com"
            )

    def test_url_credentials(self):
        with self.assertRaises(PolicyDenied):
            parse_https_url(
                "https://user:pass@chatgpt.com"
            )

    def test_url_host_confusion(self):
        with self.assertRaises(PolicyDenied):
            parse_https_url(
                "https://chatgpt.com@evil.com"
            )

    def test_url_control_characters(self):
        with self.assertRaises(PolicyDenied):
            parse_https_url(
                "https://chatgpt.com\n"
            )

    def test_url_backslash(self):
        with self.assertRaises(PolicyDenied):
            parse_https_url(
                "https://chatgpt.com\\evil.com"
            )

    def test_url_invalid_port(self):
        with self.assertRaises(PolicyDenied):
            parse_https_url(
                "https://chatgpt.com:99999"
            )

    def test_url_zero_port(self):
        with self.assertRaises(PolicyDenied):
            parse_https_url(
                "https://chatgpt.com:0"
            )

    def test_url_fragment(self):
        with self.assertRaises(PolicyDenied):
            parse_https_url(
                "https://chatgpt.com/#fragment"
            )

    def test_mock_dns_resolution(self):
        def resolver(*args, **kwargs):
            return [
                (
                    socket.AF_INET,
                    socket.SOCK_STREAM,
                    socket.IPPROTO_TCP,
                    "",
                    ("8.8.8.8", 443),
                )
            ]

        self.assertEqual(
            resolve_public(
                "chatgpt.com",
                resolver=resolver,
            ),
            ("8.8.8.8",),
        )

    def test_mock_dns_private_rejected(self):
        def resolver(*args, **kwargs):
            return [
                (
                    socket.AF_INET,
                    socket.SOCK_STREAM,
                    socket.IPPROTO_TCP,
                    "",
                    ("127.0.0.1", 443),
                )
            ]

        with self.assertRaises(PolicyDenied):
            resolve_public(
                "chatgpt.com",
                resolver=resolver,
            )

    def test_mock_dns_empty(self):
        with self.assertRaises(PolicyDenied):
            resolve_public(
                "chatgpt.com",
                resolver=lambda *a, **k: [],
            )

    def test_invalid_protected_address(self):
        with self.assertRaises(PolicyDenied):
            self.decision(
                protected_addresses=["invalid"]
            )


if __name__ == "__main__":
    unittest.main()
