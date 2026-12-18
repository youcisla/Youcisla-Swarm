"""Deterministic repository maps, reference validation and text search (S5-02)."""

from __future__ import annotations

import hashlib
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .context_budget import TokenMeasurement, measure_tokens

EXCLUDED_DIRS = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        ".venv",
        "venv",
        "env",
        "node_modules",
        "__pycache__",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        "dist",
        "build",
        "coverage",
        "htmlcov",
        ".tox",
        ".nox",
    }
)
PRIVATE_PREFIXES = ("docs/research/", "plans/")
EXCLUDED_EXACT = frozenset({"docs/research", "plans"})

LANGUAGE_BY_SUFFIX: Mapping[str, str] = {
    ".py": "Python",
    ".pyi": "Python",
    ".js": "JavaScript",
    ".mjs": "JavaScript",
    ".cjs": "JavaScript",
    ".jsx": "JavaScript",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
    ".go": "Go",
    ".rs": "Rust",
    ".java": "Java",
    ".kt": "Kotlin",
    ".sh": "Shell",
    ".bash": "Shell",
    ".md": "Markdown",
    ".json": "JSON",
    ".yaml": "YAML",
    ".yml": "YAML",
    ".toml": "TOML",
    ".css": "CSS",
    ".html": "HTML",
    ".sql": "SQL",
    ".c": "C",
    ".h": "C",
    ".cpp": "C++",
    ".hpp": "C++",
}

_PY_SYMBOL = re.compile(
    r"^[ \t]*(?:async[ \t]+)?(def|class)[ \t]+([A-Za-z_][A-Za-z0-9_]*)", re.MULTILINE
)
_JS_SYMBOL = re.compile(
    r"^[ \t]*(?:export[ \t]+)?(?:async[ \t]+)?(function|class|interface|type)[ \t]+"
    r"([A-Za-z_$][A-Za-z0-9_$]*)",
    re.MULTILINE,
)
_GO_SYMBOL = re.compile(
    r"^[ \t]*(?:func|type)[ \t]+(?:\([^)]*\)[ \t]*)?([A-Za-z_][A-Za-z0-9_]*)", re.MULTILINE
)
_RUST_SYMBOL = re.compile(
    r"^[ \t]*(?:pub[ \t]+)?(?:async[ \t]+)?(fn|struct|enum|trait|mod)[ \t]+([A-Za-z_][A-Za-z0-9_]*)",
    re.MULTILINE,
)
_JAVA_SYMBOL = re.compile(
    r"^[ \t]*(?:public[ \t]+|private[ \t]+|protected[ \t]+)?(class|interface|enum|record)[ \t]+"
    r"([A-Za-z_][A-Za-z0-9_]*)",
    re.MULTILINE,
)
_SHELL_SYMBOL = re.compile(
    r"^[ \t]*(?:function[ \t]+)?([A-Za-z_][A-Za-z0-9_]*)[ \t]*\([ \t]*\)[ \t]*\{", re.MULTILINE
)
_MD_HEADING = re.compile(r"^#{1,6}[ \t]+(.+?)[ \t]*#*[ \t]*$", re.MULTILINE)


@dataclass(frozen=True)
class Symbol:
    name: str
    kind: str
    line: int


@dataclass(frozen=True)
class RepoFile:
    path: str
    language: str | None
    size: int
    mtime_ns: int
    sha256: str
    symbols: tuple[Symbol, ...] = ()


@dataclass(frozen=True)
class RepoMap:
    root: str
    files: tuple[RepoFile, ...]
    rendered: str
    tokens: int
    token_method: str
    truncated: bool
    diagnostics: tuple[str, ...]
    language_coverage: Mapping[str, int]

    def to_dict(self) -> dict[str, Any]:
        return {
            "root": self.root,
            "file_count": len(self.files),
            "rendered": self.rendered,
            "tokens": self.tokens,
            "token_method": self.token_method,
            "truncated": self.truncated,
            "diagnostics": list(self.diagnostics),
            "language_coverage": dict(self.language_coverage),
            "files": [
                {
                    "path": item.path,
                    "language": item.language,
                    "size": item.size,
                    "mtime_ns": item.mtime_ns,
                    "sha256": item.sha256,
                    "symbols": [
                        {"name": sym.name, "kind": sym.kind, "line": sym.line}
                        for sym in item.symbols
                    ],
                }
                for item in self.files
            ],
        }


@dataclass(frozen=True)
class SearchHit:
    path: str
    line: int
    text: str


@dataclass(frozen=True)
class SearchResult:
    query: str
    hits: tuple[SearchHit, ...]
    tokens: int
    token_method: str
    truncated: bool
    diagnostics: tuple[str, ...]


def _is_excluded(relative: str) -> bool:
    normalized = relative.replace("\\", "/")
    while normalized.startswith("./"):
        normalized = normalized[2:]
    normalized = normalized.lstrip("/").lower()
    if normalized in EXCLUDED_EXACT:
        return True
    if any(normalized.startswith(prefix) for prefix in PRIVATE_PREFIXES):
        return True
    parts = normalized.split("/")
    return any(part in EXCLUDED_DIRS for part in parts[:-1])


def _is_within(root: Path, candidate: Path) -> bool:
    try:
        root_resolved = root.resolve()
        candidate_resolved = candidate.resolve()
        candidate_resolved.relative_to(root_resolved)
        return True
    except (OSError, ValueError):
        return False


def _language_for(path: Path) -> str | None:
    return LANGUAGE_BY_SUFFIX.get(path.suffix.lower())


def _extract_symbols(text: str, language: str | None) -> tuple[Symbol, ...]:
    if language == "Python":
        return _regex_symbols(text, _PY_SYMBOL, kind_group=1, name_group=2)
    if language in {"JavaScript", "TypeScript"}:
        return _regex_symbols(text, _JS_SYMBOL, kind_group=1, name_group=2)
    if language == "Go":
        return tuple(
            Symbol(match.group(1), "symbol", line) for match, line in _match_lines(text, _GO_SYMBOL)
        )
    if language == "Rust":
        return _regex_symbols(text, _RUST_SYMBOL, kind_group=1, name_group=2)
    if language in {"Java", "Kotlin"}:
        return _regex_symbols(text, _JAVA_SYMBOL, kind_group=1, name_group=2)
    if language == "Shell":
        return tuple(
            Symbol(match.group(1), "function", line)
            for match, line in _match_lines(text, _SHELL_SYMBOL)
        )
    if language == "Markdown":
        return tuple(
            Symbol(match.group(1).strip()[:80], "heading", line)
            for match, line in _match_lines(text, _MD_HEADING)
        )
    return ()


def _match_lines(text: str, pattern: re.Pattern[str]) -> list[tuple[re.Match[str], int]]:
    found: list[tuple[re.Match[str], int]] = []
    for match in pattern.finditer(text):
        line = text.count("\n", 0, match.start()) + 1
        found.append((match, line))
    return found


def _regex_symbols(
    text: str, pattern: re.Pattern[str], *, kind_group: int, name_group: int
) -> tuple[Symbol, ...]:
    return tuple(
        Symbol(match.group(name_group), match.group(kind_group), line)
        for match, line in _match_lines(text, pattern)
    )


def scan_repository(
    root: Path | str,
    *,
    max_files: int = 500,
    max_bytes: int = 500_000,
) -> tuple[RepoFile, ...]:
    """Scan non-private, non-generated files deterministically."""
    if max_files < 0 or max_bytes < 0:
        raise ValueError("max_files and max_bytes must be non-negative")
    base = Path(root)
    if not base.is_dir():
        raise ValueError(f"repository root is not a directory: {root}")
    if max_files == 0:
        return ()
    files: list[RepoFile] = []
    for current, dirs, names in os.walk(base, followlinks=False):
        current_path = Path(current)
        relative_dir = current_path.relative_to(base).as_posix()
        dirs[:] = sorted(
            dirname
            for dirname in dirs
            if dirname not in EXCLUDED_DIRS
            and not _is_excluded(f"{relative_dir}/{dirname}" if relative_dir != "." else dirname)
        )
        for name in sorted(names):
            if len(files) >= max_files:
                return tuple(sorted(files, key=lambda item: item.path))
            candidate = current_path / name
            relative = candidate.relative_to(base).as_posix()
            if _is_excluded(relative):
                continue
            if candidate.is_symlink() or not candidate.is_file():
                continue
            if not _is_within(base, candidate):
                continue
            try:
                stat = candidate.stat()
            except OSError:
                continue
            if stat.st_size > max_bytes:
                continue
            try:
                raw = candidate.read_bytes()
            except OSError:
                continue
            if b"\x00" in raw:
                continue
            text = raw.decode("utf-8", errors="replace")
            language = _language_for(candidate)
            files.append(
                RepoFile(
                    path=relative,
                    language=language,
                    size=stat.st_size,
                    mtime_ns=int(stat.st_mtime_ns),
                    sha256=hashlib.sha256(raw).hexdigest(),
                    symbols=_extract_symbols(text, language),
                )
            )
    return tuple(sorted(files, key=lambda item: item.path))


def _render_file(item: RepoFile) -> str:
    language = item.language or "unknown"
    if item.symbols:
        symbols = ", ".join(f"{sym.name}({sym.line})" for sym in item.symbols[:24])
        return f"{item.path} ({language}): {symbols}"
    if item.language is None:
        return f"{item.path} (unknown): symbols unavailable; use text search"
    return f"{item.path} ({language})"


def build_repo_map(
    root: Path | str,
    *,
    max_tokens: int,
    tokenizer: Any = None,
    allow_tiktoken: bool = True,
    max_files: int = 500,
) -> RepoMap:
    """Build a token-bounded deterministic repo map."""
    if max_tokens < 0:
        raise ValueError("max_tokens must be non-negative")
    if max_files < 0:
        raise ValueError("max_files must be non-negative")
    all_files = scan_repository(root, max_files=max_files + 1)
    hit_limit = len(all_files) > max_files
    files = all_files[:max_files]
    diagnostics: list[str] = []
    if hit_limit:
        diagnostics.append("FILE_LIMIT_REACHED")
    coverage: dict[str, int] = {}
    for item in files:
        key = item.language or "unknown"
        coverage[key] = coverage.get(key, 0) + 1
    header = "# repo map (deterministic; token-bounded)"
    header_measurement: TokenMeasurement = measure_tokens(
        header, tokenizer=tokenizer, allow_tiktoken=allow_tiktoken
    )
    method = header_measurement.method
    if header_measurement.tokens > max_tokens:
        diagnostics.append("BUDGET_EXHAUSTED_HEADER")
        return RepoMap(
            root=str(Path(root).resolve()),
            files=(),
            rendered="",
            tokens=0,
            token_method=method,
            truncated=True,
            diagnostics=tuple(diagnostics),
            language_coverage=coverage,
        )
    lines = [header]
    rendered_files: list[RepoFile] = []
    current_tokens = header_measurement.tokens
    truncated = hit_limit
    for item in files:
        if len(item.symbols) > 24:
            diagnostics.append(f"SYMBOLS_TRUNCATED:{item.path}")
        line = _render_file(item)
        candidate = "\n".join([*lines, line])
        count = measure_tokens(candidate, tokenizer=tokenizer, allow_tiktoken=allow_tiktoken).tokens
        if count <= max_tokens:
            lines.append(line)
            rendered_files.append(item)
            current_tokens = count
        else:
            truncated = True
            diagnostics.append(f"BUDGET_TRIM:{item.path}")
    if truncated:
        lines.append("...[map truncated by token budget]")
        count = measure_tokens(
            "\n".join(lines), tokenizer=tokenizer, allow_tiktoken=allow_tiktoken
        ).tokens
        if count > max_tokens:
            lines.pop()
            count = current_tokens
        rendered = "\n".join(lines)
        current_tokens = count
    else:
        rendered = "\n".join(lines)
    return RepoMap(
        root=str(Path(root).resolve()),
        files=tuple(rendered_files),
        rendered=rendered,
        tokens=current_tokens,
        token_method=method,
        truncated=truncated,
        diagnostics=tuple(diagnostics),
        language_coverage=coverage,
    )


def validate_repo_map(
    repo_map: RepoMap,
    root: Path | str,
) -> tuple[str, ...]:
    """Validate map paths, containment and freshness against the current tree."""
    base = Path(root)
    diagnostics: list[str] = []
    for item in repo_map.files:
        relative = item.path.replace("\\", "/")
        if _is_excluded(relative):
            diagnostics.append(f"EXCLUDED_PATH:{item.path}")
            continue
        if Path(relative).is_absolute() or ".." in Path(relative).parts:
            diagnostics.append(f"PATH_ESCAPE:{item.path}")
            continue
        candidate = base / relative
        if candidate.is_symlink() or not _is_within(base, candidate):
            diagnostics.append(f"PATH_ESCAPE:{item.path}")
            continue
        try:
            stat = candidate.stat()
            raw = candidate.read_bytes()
        except OSError:
            diagnostics.append(f"MISSING_PATH:{item.path}")
            continue
        digest = hashlib.sha256(raw).hexdigest()
        if (
            stat.st_size != item.size
            or int(stat.st_mtime_ns) != item.mtime_ns
            or digest != item.sha256
        ):
            diagnostics.append(f"STALE_FILE:{item.path}")
    return tuple(sorted(set(diagnostics)))


def search_text(
    root: Path | str,
    query: str,
    *,
    max_results: int = 20,
    max_tokens: int = 1000,
    tokenizer: Any = None,
    allow_tiktoken: bool = True,
    max_files: int = 500,
) -> SearchResult:
    """Bounded literal text search fallback over the safe repository scope."""
    if max_results < 0 or max_tokens < 0:
        raise ValueError("max_results and max_tokens must be non-negative")
    if max_files < 0:
        raise ValueError("max_files must be non-negative")
    base = Path(root)
    if not query:
        return SearchResult("", (), 0, "bytes/4 (APPROXIMATE)", False, ("EMPTY_QUERY",))
    needle = query.lower()
    all_files = scan_repository(base, max_files=max_files + 1)
    hit_limit = len(all_files) > max_files
    files = all_files[:max_files]
    hits: list[SearchHit] = []
    lines: list[str] = []
    method = "bytes/4 (APPROXIMATE)"
    tokens = 0
    truncated = hit_limit
    diagnostics: list[str] = ["FILE_LIMIT_REACHED"] if hit_limit else []
    for item in files:
        candidate = base / item.path
        try:
            text = candidate.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for number, line in enumerate(text.splitlines(), start=1):
            if needle not in line.lower():
                continue
            if len(hits) >= max_results:
                truncated = True
                diagnostics.append("MAX_RESULTS_REACHED")
                return SearchResult(
                    query,
                    tuple(hits),
                    tokens,
                    method,
                    truncated,
                    tuple(diagnostics),
                )
            excerpt = line.strip()[:240]
            hit_line = f"{item.path}:{number}: {excerpt}"
            measurement = measure_tokens(
                hit_line, tokenizer=tokenizer, allow_tiktoken=allow_tiktoken
            )
            method = measurement.method
            candidate_tokens = tokens + measurement.tokens
            if candidate_tokens > max_tokens:
                truncated = True
                diagnostics.append("BUDGET_TRIM")
                return SearchResult(
                    query,
                    tuple(hits),
                    tokens,
                    method,
                    truncated,
                    tuple(diagnostics),
                )
            hits.append(SearchHit(item.path, number, excerpt))
            lines.append(hit_line)
            tokens = candidate_tokens
    if not hits:
        diagnostics.append("NO_MATCHES")
    return SearchResult(query, tuple(hits), tokens, method, truncated, tuple(diagnostics))


def select_retrieval_backend(
    *, native_search: bool = False, native_symbols: bool = False, lsp_available: bool = False
) -> dict[str, Any]:
    """Prefer native host tools; keep LSP optional and unrequired."""
    if native_symbols:
        backend = "native_symbols"
    elif native_search:
        backend = "native_search"
    else:
        backend = "repo_map+text_search"
    diagnostics: list[str] = []
    if lsp_available and backend == "repo_map+text_search":
        diagnostics.append("OPTIONAL_LSP_NOT_REQUIRED")
    return {
        "backend": backend,
        "native_preferred": backend.startswith("native_"),
        "lsp_required": False,
        "lsp_optional_available": bool(lsp_available),
        "fallback": "repo_map+text_search",
        "diagnostics": diagnostics,
    }
