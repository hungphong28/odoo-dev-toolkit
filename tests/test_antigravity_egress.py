import unittest
from egress_policy import evaluate, PolicyDenied, PROVIDERS

class AntigravityEgressTests(unittest.TestCase):
    def test_registered_but_no_online_grant(self):
        self.assertIn('antigravity', PROVIDERS)
        for host in ('accounts.google.com', 'antigravity.google', 'generativelanguage.googleapis.com', 'example.com'):
            with self.subTest(host=host), self.assertRaisesRegex(PolicyDenied, 'PROVIDER_HOST_DENIED'):
                evaluate('antigravity', host, 443, ['8.8.8.8'], approved_hosts=[host])

class VerifiedCandidateTests(unittest.TestCase):

    def test_exact_verified_candidates(self):
        from egress_policy import CANDIDATE_ENDPOINTS
        self.assertEqual(
            CANDIDATE_ENDPOINTS["antigravity"],
            frozenset({
                "oauth2.googleapis.com",
                "daily-cloudcode-pa.googleapis.com",
                "www.googleapis.com"
            })
        )

    def test_candidates_do_not_grant_execution(self):
        for host in (
            "oauth2.googleapis.com",
            "daily-cloudcode-pa.googleapis.com",
            "www.googleapis.com"
        ):
            with self.subTest(host=host):
                with self.assertRaisesRegex(
                    PolicyDenied,"HOST_NOT_APPROVED"
                ):
                    evaluate(
                        "antigravity",host,443,
                        ["8.8.8.8"]
                    )

                d=evaluate(
                    "antigravity",host,443,
                    ["8.8.8.8"],
                    approved_hosts=[host]
                )

                self.assertFalse(d.execution_authorized)

    def test_unapproved_other_google_services(self):
        for host in (
            "play.googleapis.com",
            "lh3.googleusercontent.com",
            "generativelanguage.googleapis.com",
            "www.googleapis.com.example.com"
        ):
            with self.subTest(host=host):
                with self.assertRaises(PolicyDenied):
                    evaluate(
                        "antigravity",host,443,
                        ["8.8.8.8"],
                        approved_hosts=[host]
                    )

    def test_protected_addresses_remain_denied(self):
        with self.assertRaises(PolicyDenied):
            evaluate(
                "antigravity",
                "www.googleapis.com",
                443,
                ["127.0.0.1"],
                approved_hosts=["www.googleapis.com"]
            )
