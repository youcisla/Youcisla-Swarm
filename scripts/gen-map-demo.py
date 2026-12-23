#!/usr/bin/env python3
"""Record what `youcisla-swarm repo-map` answers about the sample shop.

The website shows these answers. tests/test_site_home.py asks again and compares,
so run this after a change to `repo_map` or to data/demo-shop, then rebuild the site.

Usage:
  python scripts/gen-map-demo.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

SHOP = ROOT / "data" / "demo-shop"
OUTPUT = ROOT / "data" / "map-demo.json"
QUERIES = ("login session", "cart total", "refund an order")


def record() -> dict:
    from youcisla_swarm.context import repo_map, repository_files

    return {
        "files": [path.as_posix() for path in repository_files(SHOP)],
        "answers": [{"query": query, "output": repo_map(SHOP, query)} for query in QUERIES],
    }


if __name__ == "__main__":
    OUTPUT.write_text(json.dumps(record(), indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {OUTPUT.relative_to(ROOT)}")
