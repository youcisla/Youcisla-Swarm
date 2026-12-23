#!/usr/bin/env python3
"""Compare `code find` and `code uses` with a type-aware tool on this package.

Not a CI gate: it needs `pip install jedi`, which nothing else here uses. Lines
that the type-aware tool reports are taken as right. It can miss dynamic uses,
so the share of right answers is, if anything, a little too low.

    python scripts/measure-code-search.py --names 40 --seed 1
"""

from __future__ import annotations

import argparse
import random
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--names", type=int, default=40, help="how many names to sample")
    parser.add_argument("--seed", type=int, default=1)
    args = parser.parse_args()
    try:
        import jedi
    except ImportError:
        print("This needs jedi: python -m pip install jedi", file=sys.stderr)
        return 2
    from youcisla_swarm import codesearch
    from youcisla_swarm.context import repository_files

    python = [path for path in repository_files(ROOT) if path.suffix == ".py"]
    lines = {p.as_posix(): (ROOT / p).read_text(encoding="utf-8").splitlines() for p in python}
    names = [
        d
        for path in python
        if path.parts[0] == "youcisla_swarm"
        for d in codesearch.definitions(ROOT, path)
        if d.kind != "value" and not d.name.rpartition(".")[2].startswith("__")
    ]
    names = random.Random(args.seed).sample(names, min(args.names, len(names)))
    project = jedi.Project(ROOT)
    found = expected = right = answered = text_lines = 0
    for d in names:
        found += any((x.path, x.line) == (d.path, d.line) for x in codesearch.find(ROOT, d.name))
        word = re.compile(rf"\b{re.escape(d.name.rpartition('.')[2])}\b")
        start = re.compile(rf"\b(?:def|class)\s+{re.escape(d.name.rpartition('.')[2])}\b")
        line = next(n for n in range(d.line, d.end + 1) if start.search(lines[d.path][n - 1]))
        column = word.search(lines[d.path][line - 1]).start()
        references = jedi.Script(path=ROOT / d.path, project=project).get_references(line, column)
        want = {
            (Path(r.module_path).relative_to(ROOT).as_posix(), r.line)
            for r in references
            if r.module_path and Path(r.module_path).is_relative_to(ROOT) and not r.is_definition()
        }
        got = {(u.path, u.line) for u in codesearch.uses(ROOT, d.name) if u.path in lines}
        expected += len(want)
        answered += len(got)
        right += len(want & got)
        text_lines += sum(bool(word.search(line)) for file in lines.values() for line in file)
    print(f"{len(names)} names, seed {args.seed}")
    print(f"definitions found: {found} of {len(names)}")
    print(f"uses found: {right} of {expected}")
    print(f"lines answered: {answered}, of which right: {right}")
    print(f"lines from a plain word search: {text_lines}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
