#!/usr/bin/env python3
"""Validate manifests and build the deterministic portable skills bundle (S2-01).

Usage:
    python scripts/portable-package.py --check
    python scripts/portable-package.py --validate --json
    python scripts/portable-package.py --out dist/portable
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agent_foundry import packaging


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--check", action="store_true", help="validate repository only")
    parser.add_argument("--validate", action="store_true", help="alias for --check")
    parser.add_argument("--out", type=Path, default=None, help="build bundle into directory")
    parser.add_argument(
        "--check-artifacts",
        type=Path,
        default=None,
        help="compare built npm/PyPI artifact metadata with source manifests",
    )
    parser.add_argument("--json", action="store_true", help="machine-readable output")
    args = parser.parse_args(argv)

    root = args.root.resolve()
    try:
        if args.check_artifacts is not None:
            problems = packaging.compare_source_artifacts(root, args.check_artifacts)
            payload = {"ok": not problems, "problems": problems}
            if args.json:
                print(json.dumps(payload, sort_keys=True))
            elif problems:
                print("artifact metadata mismatch:", file=sys.stderr)
                for problem in problems:
                    print(f"  - {problem}", file=sys.stderr)
            else:
                print("artifact metadata matches source manifests")
            return 0 if payload["ok"] else 1
        if args.out is not None and not (args.check or args.validate):
            result = packaging.build_portable_package(root, args.out)
            payload = {
                "ok": True,
                "path": result["path"],
                "filename": result["filename"],
                "sha256": result["sha256"],
                "files": result["files"],
                "skills": len(result["manifest"]["skills"]),
                "agents": len(result["manifest"]["agents"]),
            }
            if args.json:
                print(json.dumps(payload, sort_keys=True))
            else:
                print(
                    f"portable bundle: {result['path']} ({result['files']} files, "
                    f"sha256 {result['sha256']})"
                )
            return 0
        problems = packaging.validate_manifests(root)
        manifest = None
        if not problems:
            manifest = packaging.canonical_portable_manifest(root)
        payload = {
            "ok": not problems,
            "problems": problems,
            "skills": len(manifest["skills"]) if manifest else 0,
            "agents": len(manifest["agents"]) if manifest else 0,
            "version": manifest["package"]["version"] if manifest else None,
        }
    except packaging.PackagingError as exc:
        payload = {"ok": False, "problems": [str(exc)]}
    if args.json:
        print(json.dumps(payload, sort_keys=True))
    elif payload["ok"]:
        print(
            f"portable packaging valid: {payload['skills']} skills, "
            f"{payload['agents']} agents, version {payload['version']}"
        )
    else:
        print("portable packaging failed:", file=sys.stderr)
        for problem in payload["problems"]:
            print(f"  - {problem}", file=sys.stderr)
    return 0 if payload["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
