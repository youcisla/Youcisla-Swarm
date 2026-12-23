#!/usr/bin/env python3
"""Write and check `release-manifest.json`, the list of one release's files.

The files are built once and stored before anything is published. Every
registry then gets the stored file, and a release that stopped half way
continues with the same bytes. The manifest is signed, so its hashes cover all
files.

Usage:
    python scripts/release_files.py write DIR --version V --tag vV --commit SHA
    python scripts/release_files.py verify DIR --version V --tag vV

Needs only the standard library, and works on a folder from any version.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

MANIFEST = "release-manifest.json"
SIGNATURE = f"{MANIFEST}.sigstore.json"
NOT_LISTED = {MANIFEST, SIGNATURE}


def used_for(name: str) -> list[str]:
    if name.endswith(".tgz"):
        return ["npm", "github-packages", "github-release"]
    if name.startswith("youcisla_swarm-") and name.endswith((".whl", ".tar.gz")):
        return ["pypi", "github-release"]
    return ["github-release"]


def describe(folder: Path) -> list[dict[str, Any]]:
    return [
        {
            "name": path.name,
            "size": path.stat().st_size,
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "used_for": used_for(path.name),
        }
        for path in sorted(folder.iterdir())
        if path.name not in NOT_LISTED
    ]


def problems(files: list[dict[str, Any]], version: str) -> list[str]:
    """What is missing for a complete release."""
    names = [str(entry["name"]) for entry in files]
    wanted = {
        "npm package": f"-{version}.tgz",
        "wheel": f"youcisla_swarm-{version}-",
        "source package": f"youcisla_swarm-{version}.tar.gz",
        "list of dependencies": ".cdx.json",
        "checksums": "SHA256SUMS",
    }
    return [
        f"no {label} for {version}"
        for label, part in wanted.items()
        if not any(part in name for name in names)
    ]


def write(folder: Path, version: str, tag: str, commit: str) -> list[str]:
    files = describe(folder)
    found = problems(files, version)
    if not found:
        data = {"schema": 1, "version": version, "tag": tag, "commit": commit, "files": files}
        (folder / MANIFEST).write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return found


def verify(folder: Path, version: str, tag: str) -> list[str]:
    """Every difference between the folder and its manifest."""
    try:
        data = json.loads((folder / MANIFEST).read_text(encoding="utf-8"))
        listed = {str(entry["name"]): entry for entry in data["files"]}
        named = (data["version"], data["tag"])
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return [f"{MANIFEST} cannot be read: {exc}"]
    found = [] if named == (version, tag) else [f"the manifest is for {named[1]}, not {tag}"]
    present = {str(entry["name"]): entry for entry in describe(folder)}
    found += [f"{name} is missing" for name in sorted(set(listed) - set(present))]
    found += [f"{name} is not in the manifest" for name in sorted(set(present) - set(listed))]
    found += [
        f"{name} was changed"
        for name in sorted(set(present) & set(listed))
        if present[name]["sha256"] != listed[name].get("sha256")
    ]
    return found + problems(list(present.values()), version)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=["write", "verify"])
    parser.add_argument("folder", type=Path)
    parser.add_argument("--version", required=True)
    parser.add_argument("--tag", required=True)
    parser.add_argument("--commit", default="")
    args = parser.parse_args()
    if args.command == "write":
        found = write(args.folder, args.version, args.tag, args.commit)
    else:
        found = verify(args.folder, args.version, args.tag)
    for problem in found:
        print(f"FAIL {problem}")
    if not found:
        print(f"{MANIFEST}: {args.command} ok, {len(describe(args.folder))} files")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
