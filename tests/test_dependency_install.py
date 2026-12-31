import hashlib
import io
import sys
import tarfile
import tempfile
import unittest

from pathlib import Path

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "lib")
)

from system_dependency_install import (
    command, validate_simulation,
)

from portable_node_install import (
    TOP, safe_member, safe_link, verify_archive,
)


class AptTest(unittest.TestCase):

    def test_allowed(self):
        c = command(["bubblewrap", "fontconfig"])
        self.assertIn("-s", c)
        self.assertIn("--no-upgrade", c)
        self.assertIn("--no-remove", c)

    def test_arbitrary_package(self):
        with self.assertRaisesRegex(
            ValueError, "PACKAGE_NOT_ALLOWED"
        ):
            command(["postgresql"])

    def test_empty(self):
        with self.assertRaises(ValueError):
            command([])

    def test_install_only(self):
        r = validate_simulation(
            "Inst bubblewrap (1.0 repository)\n"
            "0 upgraded, 1 newly installed, "
            "0 to remove and 20 not upgraded.\n"
        )
        self.assertEqual(r["newly_installed"], 1)

    def test_upgrade(self):
        with self.assertRaises(ValueError):
            validate_simulation(
                "Inst libc6 [2.0] (2.1 repository)\n"
                "1 upgraded, 0 newly installed, "
                "0 to remove.\n"
            )

    def test_removal(self):
        with self.assertRaises(ValueError):
            validate_simulation(
                "Remv postgresql\n"
                "0 upgraded, 0 newly installed, "
                "1 to remove.\n"
            )

    def test_unknown_output(self):
        with self.assertRaises(ValueError):
            validate_simulation("unexpected output")


class NodeTest(unittest.TestCase):

    def test_valid_path(self):
        safe_member(f"{TOP}/bin/node")

    def test_escape_path(self):
        for name in (
            "/etc/passwd",
            f"{TOP}/../../etc/passwd",
            "other/bin/node",
        ):
            with self.assertRaises(ValueError):
                safe_member(name)

    def test_relative_link(self):
        m = tarfile.TarInfo(f"{TOP}/bin/npm")
        m.linkname = "../lib/npm.js"

        self.assertEqual(
            safe_link(m), f"{TOP}/lib/npm.js"
        )

    def test_escape_link(self):
        m = tarfile.TarInfo(f"{TOP}/bin/npm")

        for target in (
            "/usr/bin/npm",
            "../../../usr/bin/npm",
        ):
            m.linkname = target

            with self.assertRaises(ValueError):
                safe_link(m)

    def test_archive_inventory(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "node.tar.xz"

            with tarfile.open(p, "w:xz") as t:
                for name in ("bin/node", "bin/npm"):
                    m = tarfile.TarInfo(f"{TOP}/{name}")
                    raw = b"synthetic fixture"
                    m.size = len(raw)
                    t.addfile(m, io.BytesIO(raw))

            digest = hashlib.sha256(
                p.read_bytes()
            ).hexdigest()

            result = verify_archive(p, digest)

            self.assertEqual(
                result["status"],
                "NODE_ARTIFACT_VERIFIED",
            )

            self.assertFalse(
                result["runtime_installed"]
            )

            with self.assertRaisesRegex(
                ValueError, "HASH_MISMATCH"
            ):
                verify_archive(p, "0" * 64)


if __name__ == "__main__":
    unittest.main()
