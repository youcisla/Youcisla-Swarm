#!/usr/bin/env python3
"""Inspect the host capability matrix or validate a capability descriptor (S2-02)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agent_foundry import capabilities


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--matrix", action="store_true", help="print support matrix")
    parser.add_argument("--descriptor", type=Path, default=None, help="descriptor JSON file")
    parser.add_argument("--json", action="store_true", help="machine-readable output")
    args = parser.parse_args(argv)
    if args.matrix:
        if args.json:
            print(json.dumps(list(capabilities.SUPPORT_MATRIX), sort_keys=True))
        else:
            print(capabilities.render_support_matrix_markdown())
        return 0
    if args.descriptor is not None:
        resolution = capabilities.load_descriptor(args.descriptor)
        descriptor = resolution.descriptor
        payload = {
            "ok": not resolution.fallback_used,
            "descriptor": descriptor.to_dict(),
            "effective": {
                name: descriptor.effective_state(name) for name in capabilities.CAPABILITY_NAMES
            },
            "warnings": list(resolution.warnings),
            "fallback_used": resolution.fallback_used,
        }
        if args.json:
            print(json.dumps(payload, sort_keys=True))
        else:
            print(f"adapter: {descriptor.adapter} (schema {descriptor.schema_version})")
            for name in capabilities.CAPABILITY_NAMES:
                print(f"  {name}: {payload['effective'][name]}")
            for warning in resolution.warnings:
                print(f"warning: {warning}", file=sys.stderr)
        return 0 if payload["ok"] else 1
    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
