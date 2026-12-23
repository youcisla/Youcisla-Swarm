#!/usr/bin/env python3
"""Decide whether a push to `main` should become a release, and which kind.

The answer comes from the waiting changes: the files in changes/ and the
`Unreleased` section of CHANGELOG.md. So a release always has notes, and work
that no user notices does not make a version:

  Added, Changed or Deprecated  -> minor
  Fixed, Security or other      -> patch
  Removed, or the word breaking -> none: a person has to decide
  no waiting changes            -> none

Usage:
    python scripts/release_plan.py decide [--released]
    python scripts/release_plan.py reserved --run <workflow run id>
    python scripts/release_plan.py collect --version <new version>

`decide` prints `bump=` and `reason=` lines for GITHUB_OUTPUT. Without
`--released` the answer is none, because the current version is not finished.
`reserved` prints the tag that an earlier attempt of the same run has made.
`collect` moves the waiting changes below a heading for the new version.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUN_TRAILER = "Release-Run"
MINOR = {"added", "changed", "deprecated"}


def change_files(root: Path = ROOT) -> list[Path]:
    """One file for each change, so that two pull requests never edit the same lines."""
    return [path for path in sorted((root / "changes").glob("*.md")) if path.name != "README.md"]


def with_changes(changelog: str, texts: list[str]) -> str:
    """The changelog with the entries of the change files at the top of Unreleased."""
    entries = "\n".join(text.strip() for text in texts if text.strip())
    if not entries:
        return changelog
    heading = re.search(r"^## Unreleased[ \t]*\n+", changelog, re.M)
    if heading:
        return f"{changelog[: heading.start()]}## Unreleased\n\n{entries}\n{changelog[heading.end() :]}"
    first = re.search(r"^## ", changelog, re.M)
    at = first.start() if first else len(changelog)
    return f"{changelog[:at]}## Unreleased\n\n{entries}\n\n{changelog[at:]}"


def collect(version: str, root: Path = ROOT) -> None:
    files = change_files(root)
    path = root / "CHANGELOG.md"
    text = with_changes(
        path.read_text(encoding="utf-8"), [file.read_text(encoding="utf-8") for file in files]
    )
    today = datetime.now(timezone.utc).date().isoformat()
    text = re.sub(r"^## Unreleased[ \t]*$", f"## {version} - {today}", text, count=1, flags=re.M)
    path.write_text(text, encoding="utf-8", newline="\n")
    for file in files:
        file.unlink()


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
        return "none", "no changes are waiting"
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
    commands.add_parser("collect").add_argument("--version", required=True)
    args = parser.parse_args()
    if args.command == "collect":
        collect(args.version)
        return 0
    if args.command == "reserved":
        print(reserved(args.run) or "")
        return 0
    text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    waiting = [file.read_text(encoding="utf-8") for file in change_files()]
    bump, reason = decide(with_changes(text, waiting), released=args.released)
    print(f"bump={bump}\nreason={reason}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
