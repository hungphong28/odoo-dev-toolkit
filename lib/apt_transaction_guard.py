"""Fail-closed validation of install-only APT transactions."""

import re

PACKAGE = re.compile(
    r"[a-z0-9][a-z0-9+.-]*"
    r"(?::[a-z0-9-]+)?\Z"
)

VERSION = re.compile(
    r"[A-Za-z0-9.+:~_-]+\Z"
)


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def transaction_inventory(output):
    result = {}

    for line in output.splitlines():

        if line.startswith(("Remv ", "Purg ")):
            raise ValueError("PACKAGE_REMOVAL_DENIED")

        if not line.startswith("Inst "):
            continue

        match = re.fullmatch(
            r"Inst (\S+) \((\S+)(?: .*)?\)",
            line,
        )

        require(
            match is not None,
            "UNRECOGNIZED_OR_UPGRADE_TRANSACTION",
        )

        package, version = match.groups()

        require(
            PACKAGE.fullmatch(package),
            "INVALID_PACKAGE_NAME",
        )

        require(
            VERSION.fullmatch(version),
            "INVALID_PACKAGE_VERSION",
        )

        require(
            package not in result,
            "DUPLICATE_PACKAGE",
        )

        result[package] = version

    return result


def validate_transaction(
    output, summary, installed_packages
):
    inventory = transaction_inventory(output)

    require(
        summary["upgraded"] == 0,
        "PACKAGE_UPGRADE_DENIED",
    )

    require(
        summary["removed"] == 0,
        "PACKAGE_REMOVAL_DENIED",
    )

    require(
        len(inventory) == summary["newly_installed"],
        "PACKAGE_INVENTORY_MISMATCH",
    )

    installed_names = {
        name.split(":", 1)[0]
        for name in installed_packages
    }

    for name in inventory:
        require(
            name.split(":", 1)[0]
            not in installed_names,
            "EXISTING_PACKAGE_CHANGE_DENIED",
        )

    return inventory


def pinned_arguments(inventory):
    return [
        f"{name}={version}"
        for name, version in sorted(inventory.items())
    ]


def compare_transactions(approved, current):
    require(
        approved == current,
        "APT_TRANSACTION_DRIFT",
    )
