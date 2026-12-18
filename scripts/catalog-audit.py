#!/usr/bin/env python3
"""Generate or check the deterministic catalog audit (S3-01)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agent_foundry.catalog_audit import audit_repository

DEFAULT_OUT = ROOT / "evals" / "catalog" / "audit.json"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--out", type=Path, default=None, help="write audit JSON")
    parser.add_argument("--check", action="store_true", help="compare with committed audit")
    parser.add_argument("--json", action="store_true", help="print machine-readable summary")
    args = parser.parse_args(argv)
    root = args.root.resolve()
    audit = audit_repository(root)
    rendered = json.dumps(audit, indent=2, sort_keys=True) + "\n"
    if args.check:
        path = args.out if args.out is not None else root / "evals" / "catalog" / "audit.json"
        if not path.is_file():
            print(f"catalog audit missing: {path}", file=sys.stderr)
            return 2
        current = path.read_text(encoding="utf-8")
        if current != rendered:
            print(f"catalog audit is stale: {path}", file=sys.stderr)
            return 1
        print(f"catalog audit current: {path}")
        return 0
    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(rendered, encoding="utf-8", newline="\n")
        print(f"catalog audit written: {args.out}")
    if args.json or args.out is None:
        payload = {
            "schema_version": audit["schema_version"],
            "summary": audit["summary"],
            "conflicts": len(audit["conflicts"]),
        }
        print(json.dumps(payload, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
