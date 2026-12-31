import sys
import unittest

from pathlib import Path

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "lib")
)

from apt_transaction_guard import (
    transaction_inventory,
    validate_transaction,
    pinned_arguments,
    compare_transactions,
)


class TransactionTest(unittest.TestCase):

    def summary(self, count=1):
        return {
            "upgraded": 0,
            "removed": 0,
            "newly_installed": count,
        }

    def test_new_package(self):
        result = validate_transaction(
            "Inst bubblewrap (0.11.0 Ubuntu [amd64])",
            self.summary(),
            {"postgresql", "nginx"},
        )

        self.assertEqual(
            result,
            {"bubblewrap": "0.11.0"},
        )

    def test_noop(self):
        self.assertEqual(
            validate_transaction(
                "", self.summary(0), {"nginx"}
            ),
            {},
        )

    def test_upgrade(self):
        with self.assertRaises(ValueError):
            transaction_inventory(
                "Inst libc6 [2.0] (2.1 Ubuntu)"
            )

    def test_removal(self):
        with self.assertRaises(ValueError):
            transaction_inventory("Remv nginx")

    def test_purge(self):
        with self.assertRaises(ValueError):
            transaction_inventory("Purg nginx")

    def test_existing_package(self):
        with self.assertRaisesRegex(
            ValueError, "EXISTING_PACKAGE_CHANGE_DENIED"
        ):
            validate_transaction(
                "Inst libc6:amd64 (2.1 Ubuntu)",
                self.summary(),
                {"libc6"},
            )

    def test_inventory_mismatch(self):
        with self.assertRaisesRegex(
            ValueError, "PACKAGE_INVENTORY_MISMATCH"
        ):
            validate_transaction(
                "Inst bubblewrap (0.11.0 Ubuntu)",
                self.summary(2),
                set(),
            )

    def test_duplicate_package(self):
        with self.assertRaises(ValueError):
            transaction_inventory(
                "Inst bubblewrap (1 Ubuntu)\n"
                "Inst bubblewrap (2 Ubuntu)"
            )

    def test_version_pinning(self):
        self.assertEqual(
            pinned_arguments({
                "fontconfig": "2.15.0-1",
                "bubblewrap": "0.11.0",
            }),
            [
                "bubblewrap=0.11.0",
                "fontconfig=2.15.0-1",
            ],
        )

    def test_transaction_drift(self):
        with self.assertRaisesRegex(
            ValueError, "APT_TRANSACTION_DRIFT"
        ):
            compare_transactions(
                {"bubblewrap": "1"},
                {"bubblewrap": "2"},
            )

    def test_unexpected_dependency(self):
        with self.assertRaises(ValueError):
            compare_transactions(
                {"bubblewrap": "1"},
                {
                    "bubblewrap": "1",
                    "unexpected": "1",
                },
            )

    def test_exact_transaction(self):
        compare_transactions(
            {"bubblewrap": "1"},
            {"bubblewrap": "1"},
        )


if __name__ == "__main__":
    unittest.main()
