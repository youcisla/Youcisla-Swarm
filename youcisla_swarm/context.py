"""Reference material for a run: a repository map, and what fits in a budget.

Token counts are estimates (four characters per token), as elsewhere.
"""

from __future__ import annotations

import ast
import hashlib
import re
import subprocess
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from .executor import estimate_prompt_tokens
from .lexical import terms

MAX_FILE_BYTES = 512 * 1024
MAX_FILES = 5000
_SKIP_PARTS = {".git", "node_modules", "__pycache__", "dist", "build", "vendor", ".venv", "venv"}
_SECRET_NAME = re.compile(r"(^\.env|\.pem$|\.key$|credential|secret|id_rsa|\.pfx$)", re.IGNORECASE)
#: One pattern per language family. A file without a pattern is listed by name only.
_SYMBOLS = {
    (".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs"): (
        r"^\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?(?:function\*?|class|interface|enum)\s+(\w+)"
        r"|^\s*export\s+(?:const|let|type)\s+(\w+)"
    ),
    (".go",): r"^func\s+(?:\([^)]*\)\s*)?(\w+)|^type\s+(\w+)",
    (".rs",): r"^\s*(?:pub(?:\([^)]*\))?\s+)?(?:async\s+)?(?:fn|struct|enum|trait)\s+(\w+)",
    (".java", ".kt", ".cs"): (
        r"^\s*(?:(?:public|private|protected|internal|static|final|abstract|data|sealed)\s+)*"
        r"(?:class|interface|enum|record|object|fun)\s+(\w+)"
    ),
    (".rb",): r"^\s*(?:def|class|module)\s+([\w.?!]+)",
    (
        ".php",
    ): r"^\s*(?:(?:public|private|protected|static|abstract|final)\s+)*(?:function|class|interface|trait)\s+(\w+)",
    (
        ".c",
        ".h",
        ".cc",
        ".cpp",
        ".hpp",
    ): r"^\s*(?:class|struct|enum)\s+(\w+)\s*[{:]|^\w[\w\s*&:<>]*\s[*&]?(\w+)\([^;]*$",
    (".sh", ".bash"): r"^\s*(?:function\s+)?(\w+)\s*\(\)\s*\{",
}
_PATTERNS = {
    suffix: re.compile(pattern) for suffixes, pattern in _SYMBOLS.items() for suffix in suffixes
}


@dataclass(frozen=True)
class Symbol:
    name: str
    line: int


def repository_files(root: Path) -> list[Path]:
    """Files git knows about, or a plain walk where it knows none. Secret-like names are left out."""
    try:
        listed = subprocess.run(
            [
                "git",
                "-C",
                str(root),
                "ls-files",
                "-z",
                "--cached",
                "--others",
                "--exclude-standard",
            ],
            capture_output=True,
            check=True,
            timeout=30,
        ).stdout.decode("utf-8", "replace")
        names = [Path(name) for name in listed.split("\0") if name]
    except (OSError, subprocess.SubprocessError):
        names = []
    if not names:  # not a repository, or a folder that git ignores
        names = [path.relative_to(root) for path in root.rglob("*") if path.is_file()]
    kept = []
    # Windows compares paths without case, so sort by text to get one order everywhere.
    for name in sorted(set(names), key=Path.as_posix):
        if _SKIP_PARTS & set(name.parts) or _SECRET_NAME.search(name.name):
            continue
        path = root / name
        if path.is_symlink() or not path.is_file():
            continue
        kept.append(name)
    return kept[:MAX_FILES]


def symbols(path: Path) -> list[Symbol]:
    """Top-level names in one file. Unreadable or unparsable files give none."""
    suffix = path.suffix.lower()
    if suffix != ".py" and suffix not in _PATTERNS:
        return []
    try:
        if path.stat().st_size > MAX_FILE_BYTES:
            return []
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return []
    if suffix == ".py":
        try:
            tree = ast.parse(text)
        except (SyntaxError, ValueError, RecursionError):
            return []
        found = []
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                found.append(Symbol(node.name, node.lineno))
            if isinstance(node, ast.ClassDef):
                found += [
                    Symbol(f"{node.name}.{child.name}", child.lineno)
                    for child in node.body
                    if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef))
                    and not child.name.startswith("_")
                ]
        return found
    matches = ((i, _PATTERNS[suffix].match(line)) for i, line in enumerate(text.splitlines(), 1))
    return [Symbol(next(g for g in m.groups() if g), i) for i, m in matches if m]


def _words(text: str) -> list[str]:
    """Terms of an identifier or path, with camelCase split."""
    return terms(re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", text).replace("_", " "))


def repo_map(root: Path, query: str = "", max_tokens: int = 1500) -> str:
    """`path: name(line), …` for the files that best match the query.

    Without a query, files with the most symbols come first. The last line says
    how many files were left out, so the reader knows the map is partial.
    """
    wanted = set(_words(query))
    ranked = []
    for name in repository_files(root):
        found = symbols(root / name)
        words = Counter(_words(str(name)))
        for symbol in found:
            words.update(_words(symbol.name))
        path_hits = len(wanted & set(_words(str(name))))
        hits = path_hits * 2 + len(wanted & set(words))
        if wanted and not hits:
            continue
        found.sort(key=lambda s: (-len(wanted & set(_words(s.name))), s.line))
        ranked.append((-hits, -len(found), str(name).replace("\\", "/"), found))
    ranked.sort(key=lambda item: item[:3])
    lines: list[str] = []
    left = max_tokens - 20
    for _, _, label, found in ranked:
        line = label
        for symbol in found:
            piece = f"{line}{',' if line != label else ':'} {symbol.name}({symbol.line})"
            if len(piece) > 400:
                line += ", …"
                break
            line = piece
        size = estimate_prompt_tokens(line + "\n")
        if size > left:
            break
        lines.append(line)
        left -= size
    omitted = len(ranked) - len(lines)
    if omitted:
        lines.append(f"({omitted} more matching files not shown)")
    return "\n".join(lines)


@dataclass(frozen=True)
class Part:
    """One piece of context. Required parts are never cut."""

    label: str
    text: str
    required: bool = False


class ContextOverflow(ValueError):
    """The required parts alone do not fit."""


def fit(parts: list[Part], max_tokens: int) -> tuple[str, list[str]]:
    """Join parts within a budget. Returns the text and what was left out.

    Repeated text is kept once. An optional part is cut at a line end with a
    note, or dropped when nothing useful of it fits.
    """
    seen: set[str] = set()
    unique: list[Part] = []
    notes: list[str] = []
    for part in parts:
        digest = hashlib.sha256(part.text.strip().encode("utf-8")).hexdigest()
        if not part.text.strip():
            continue
        if digest in seen:
            notes.append(f"{part.label}: repeated, kept once")
            continue
        seen.add(digest)
        unique.append(part)

    def render(part: Part) -> str:
        return f"## {part.label}\n{part.text.strip()}\n"

    left = max_tokens - sum(estimate_prompt_tokens(render(p)) for p in unique if p.required)
    if left < 0:
        raise ContextOverflow(f"required context is {-left} tokens over the {max_tokens} budget")
    chosen: list[str] = []
    for part in unique:
        text = render(part)
        if not part.required:
            size = estimate_prompt_tokens(text)
            if size > left:
                marker = "\n(cut to fit)\n"
                room = left * 4 - len(marker)
                text = text[: max(0, room)].rpartition("\n")[0]
                if text.count("\n") < 1:
                    notes.append(f"{part.label}: left out")
                    continue
                text += marker
                notes.append(f"{part.label}: cut to fit")
                size = estimate_prompt_tokens(text)
            left -= size
        chosen.append(text)
    return "\n".join(chosen).strip(), notes


def overhead(skills: list, paths: dict[str, str]) -> dict[str, int]:
    """Tokens the catalog costs: listing it, reading one skill, offering MCP tools."""
    import json

    from .mcp_server import TOOLS

    real = [skill for skill in skills if not skill.is_fallback]
    bodies = [Path(paths[s.id]).stat().st_size // 4 for s in real if Path(paths[s.id]).is_file()]
    return {
        "skills": len(real),
        "skill_list_tokens": sum(
            estimate_prompt_tokens(f"{skill.id}: {skill.description}") for skill in real
        ),
        "median_skill_tokens": sorted(bodies)[len(bodies) // 2] if bodies else 0,
        "largest_skill_tokens": max(bodies, default=0),
        "mcp_tools_tokens": estimate_prompt_tokens(json.dumps(TOOLS)),
    }
