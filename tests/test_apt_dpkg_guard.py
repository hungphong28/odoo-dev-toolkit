import sys
import unittest

from pathlib import Path

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "lib")
)

from apt_dpkg_guard import validate_protocol


class GuardTest(unittest.TestCase):

    def protocol(self, *actions):
        return (
            "VERSION 2\n"
            "APT::Architecture=amd64\n\n"
            + "\n".join(actions)
            + "\n"
        )

    def test_exact_install(self):
        result = validate_protocol(
            self.protocol(
                "bubblewrap - < 0.11.0 /tmp/bwrap.deb"
            ),
            {"bubblewrap": "0.11.0"},
        )

        self.assertEqual(
            result,
            {"bubblewrap": "0.11.0"},
        )

    def test_upgrade(self):
        with self.assertRaises(ValueError):
            validate_protocol(
                self.protocol(
                    "libc6 2.0 < 2.1 /tmp/libc6.deb"
                ),
                {"libc6": "2.1"},
            )

    def test_removal(self):
        with self.assertRaises(ValueError):
            validate_protocol(
                self.protocol(
                    "nginx 1.0 > - **REMOVE**"
                ),
                {"nginx": "1.0"},
            )

    def test_unapproved_dependency(self):
        with self.assertRaises(ValueError):
            validate_protocol(
                self.protocol(
                    "foreign - < 1 /tmp/foreign.deb"
                ),
                {"bubblewrap": "1"},
            )

    def test_version_drift(self):
        with self.assertRaises(ValueError):
            validate_protocol(
                self.protocol(
                    "bubblewrap - < 2 /tmp/bwrap.deb"
                ),
                {"bubblewrap": "1"},
            )

    def test_missing_package(self):
        with self.assertRaises(ValueError):
            validate_protocol(
                self.protocol(
                    "bubblewrap - < 1 /tmp/bwrap.deb"
                ),
                {
                    "bubblewrap": "1",
                    "fontconfig": "2",
                },
            )

    def test_duplicate_action(self):
        line = "bubblewrap - < 1 /tmp/bwrap.deb"

        with self.assertRaises(ValueError):
            validate_protocol(
                self.protocol(line, line),
                {"bubblewrap": "1"},
            )

    def test_wrong_protocol(self):
        with self.assertRaises(ValueError):
            validate_protocol(
                "VERSION 1\n\n/tmp/bwrap.deb\n",
                {"bubblewrap": "1"},
            )

    def test_configure_action(self):
        with self.assertRaises(ValueError):
            validate_protocol(
                self.protocol(
                    "bubblewrap - < 1 **CONFIGURE**"
                ),
                {"bubblewrap": "1"},
            )

    def test_invalid_header(self):
        with self.assertRaises(ValueError):
            validate_protocol(
                "VERSION 2\ninvalid",
                {"bubblewrap": "1"},
            )


if __name__ == "__main__":
    unittest.main()
