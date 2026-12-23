#!/usr/bin/env python3
"""Decide whether a push to `main` should become a release, and which kind.

The answer comes from the `Unreleased` section of CHANGELOG.md, so a release
always has notes, and work that no user notices does not make a version:

  Added, Changed or Deprecated  -> minor
  Fixed, Security or other      -> patch
  Removed, or the word breaking -> none: a person has to decide
  an empty or missing section   -> none

Usage:
    python scripts/release_plan.py decide [--released]
    python scripts/release_plan.py reserved --run <workflow run id>

`decide` prints `bump=` and `reason=` lines for GITHUB_OUTPUT. Without
`--released` the answer is none, because the current version is not finished.
`reserved` prints the tag that an earlier attempt of the same run has made.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUN_TRAILER = "Release-Run"
MINOR = {"added", "changed", "deprecated"}


def unreleased(changelog: str) -> list[str]:
    """The entries below `## Unreleased`, each as one line."""
    section = re.search(r"^## Unreleased\s*$(.*?)(?=^## |\Z)", changelog, re.M | re.S)
    if section is None:
        return []
    entries = re.split(r"^- ", section.group(1), flags=re.M)[1:]
    return [" ".join(entry.split()) for entry in entries]


def decide(changelog: str, *, released: bool) -> tuple[str, str]:
    """(bump, reason). The bump is minor, patch or none."""
    if not released:
        return "none", "the current version is not completely released yet"
    entries = unreleased(changelog)
    if not entries:
        return "none", "the changelog has nothing under Unreleased"
    kinds = {entry.split(":", 1)[0].strip().lower() for entry in entries if ":" in entry}
    if "removed" in kinds or any(re.search(r"\bbreaking\b", entry, re.I) for entry in entries):
        return "none", "something was removed or breaks, so a person has to choose the version"
    return ("minor" if kinds & MINOR else "patch"), f"{len(entries)} changes are waiting"


def reserved(run: str, root: Path = ROOT) -> str | None:
    """The version tag whose commit was made by workflow run `run`."""
    listed = subprocess.run(
        [
            "git",
            "for-each-ref",
            "refs/tags/v*",
            f"--format=%(refname:short) %(*trailers:key={RUN_TRAILER},valueonly,separator=%x2C)",
        ],
        cwd=root,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    for line in listed.splitlines():
        tag, _, value = line.partition(" ")
        if value.strip() == run:
            return tag
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    deciding = commands.add_parser("decide")
    deciding.add_argument("--released", action="store_true")
    commands.add_parser("reserved").add_argument("--run", required=True)
    args = parser.parse_args()
    if args.command == "reserved":
        print(reserved(args.run) or "")
        return 0
    text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    bump, reason = decide(text, released=args.released)
    print(f"bump={bump}\nreason={reason}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
