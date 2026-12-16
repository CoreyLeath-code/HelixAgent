"""Collect evidence that the release image excludes reviewed CLI-only components.

Run inside the actual candidate image, using the image ID captured by Docker.
Do not remove package metadata or alter scanner findings.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess


def inspect(image_id: str) -> dict:
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", image_id):
        raise ValueError("Invalid candidate image ID")
    # Query the entire package database once. A failed query is not evidence of absence.
    inventory = subprocess.run(
        ["dpkg-query", "-W", "-f=${binary:Package}\t${db:Status-Status}\n"],
        check=True, capture_output=True, text=True,
    ).stdout
    packages = set()
    for line in inventory.splitlines():
        package, status = line.split("\t")
        if status != "not-installed":
            packages.add(package.split(":")[0])
    if not {"dpkg", "libsqlite3-0"}.issubset(packages):
        raise ValueError("Expected Debian runtime package inventory is missing")
    checks = {
        "sqlite-cli": (
            "sqlite3" not in packages
            and shutil.which("sqlite3") is None
            and not any(os.path.lexists(path) for path in (
                "/usr/bin/sqlite3", "/usr/local/bin/sqlite3",
            ))
        ),
        "dpkg-source": (
            not {"dpkg-dev", "libdpkg-perl"}.intersection(packages)
            and shutil.which("dpkg-source") is None
            and not any(os.path.lexists(path) for path in (
                "/usr/bin/dpkg-source", "/usr/local/bin/dpkg-source",
                "/usr/share/perl5/Dpkg/Source/Package/V3/Quilt.pm",
            ))
        ),
    }
    return {"schema": 1, "image_id": image_id, "component_absent": checks}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image-id", required=True)
    args = parser.parse_args()
    evidence = inspect(args.image_id)
    print(json.dumps(evidence))
    # Fail closed if the minimal runtime gains either vulnerable executable.
    return 0 if all(evidence["component_absent"].values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
