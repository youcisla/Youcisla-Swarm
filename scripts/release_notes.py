#!/usr/bin/env python3
"""Print the release notes of one version from a changelog.

Usage: python scripts/release_notes.py CHANGELOG.md 0.8.0
"""

from __future__ import annotations

import re
import sys
from pathlib import Path


def notes(changelog: str, version: str) -> str:
    match = re.search(
        rf"^## {re.escape(version)}(?!\S).*?$(.*?)(?=^## |\Z)", changelog, re.MULTILINE | re.DOTALL
    )
    return f"# Youcisla Swarm {version}\n\n{match.group(1).strip() if match else ''}\n"


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    print(notes(Path(sys.argv[1]).read_text(encoding="utf-8"), sys.argv[2]), end="")
