"""Validate APT protocol-v2 package actions before dpkg."""

import argparse
import json
import re
import sys

from pathlib import Path

PACKAGE = re.compile(
    r"[a-z0-9][a-z0-9+.-]*\Z"
)

ARCH = re.compile(r"[a-z0-9-]+\Z")


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def validate_protocol(text, approved):
    lines = text.splitlines()

    require(
        lines and lines[0] == "VERSION 2",
        "APT_PROTOCOL_VERSION_DENIED",
    )

    require(
        "" in lines[1:],
        "APT_PROTOCOL_HEADER_INVALID",
    )

    start = lines.index("", 1) + 1
    observed = {}
    configured = set()

    for line in lines[start:]:
        if not line:
            continue

        fields = line.split()
        require(
            len(fields) == 5,
            "APT_PROTOCOL_ACTION_INVALID",
        )

        package, old, direction, new, action = fields
        name, sep, arch = package.partition(":")

        require(
            PACKAGE.fullmatch(name)
            and (not sep or ARCH.fullmatch(arch)),
            "APT_PACKAGE_NAME_INVALID",
        )

        require(
            package in approved,
            "APT_UNAPPROVED_PACKAGE",
        )

        require(
            approved[package] == new,
            "APT_UNAPPROVED_VERSION",
        )

        require(
            old == "-" and direction == "<"
            and new != "-",
            "APT_EXISTING_PACKAGE_CHANGE_DENIED",
        )

        if action == "**CONFIGURE**":
            require(
                package in observed,
                "APT_CONFIGURE_WITHOUT_APPROVED_UNPACK",
            )
            require(
                package not in configured,
                "APT_DUPLICATE_CONFIGURE",
            )
            configured.add(package)
            continue

        require(
            action.startswith("/")
            and action.endswith(".deb"),
            "APT_NON_INSTALL_ACTION_DENIED",
        )

        require(
            package not in observed,
            "APT_DUPLICATE_PACKAGE_ACTION",
        )

        observed[package] = new

    require(
        observed == approved,
        "APT_APPROVED_TRANSACTION_MISMATCH",
    )

    return observed


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--approved", required=True, type=Path
    )

    args = parser.parse_args()

    try:
        approved = json.loads(
            args.approved.read_text()
        )

        require(
            isinstance(approved, dict),
            "APT_APPROVAL_INVALID",
        )

        require(
            bool(approved),
            "APT_APPROVAL_EMPTY",
        )

        validate_protocol(
            sys.stdin.read(),
            approved,
        )

        print(
            "APT_DPKG_GUARD=PASS",
            file=sys.stderr,
        )

        return 0

    except (ValueError, OSError, TypeError) as exc:
        print(
            "APT_DPKG_GUARD=BLOCKED: " + str(exc),
            file=sys.stderr,
        )

        return 4


if __name__ == "__main__":
    sys.exit(main())
