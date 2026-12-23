#!/usr/bin/env python3
"""Offline check that the old repository slug and product name are gone.

Reads the current repository slug from `git remote get-url origin` (or the
`--slug` override), scans tracked files for the legacy slug, and enforces a
path-plus-reason allowlist for historical documentation, tests, and the scanner
itself. Live operational files may never be allowlisted.

The old product name is searched separately. Registry names that cannot be
renamed in place are always allowed; every other use needs an entry with a
reason in `PRODUCT_ALLOWLIST`.

Exit codes: 0 clean, 1 violations/stale allowlist/policy errors, 2 usage error.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path
from urllib.parse import urlsplit

LEGACY_SLUG = "youcisla/Agent-Foundry"
_SLUG_RE = re.compile(r"(?i)youcisla[/\\]agent-foundry(?![A-Za-z0-9_-])")
_SLUG_SHAPE_RE = re.compile(r"^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+$")
_FULL_URL_PREFIX_RE = re.compile(r"(?i)((?:git\+)?(?:https?|ssh|git)://[^\s\"'<>()\[\]{}`,;]*)$")
_SCP_URL_PREFIX_RE = re.compile(r"(?i)((?:git\+)?git@github\.com:[^\s\"'<>()\[\]{}`,;]*)$")
_BARE_HOST_PREFIX_RE = re.compile(
    r"(?i)((?:(?:raw\.githubusercontent\.com|api\.github\.com|codeload\.github\.com|"
    r"github\.com))/[^\s\"'<>()\[\]{}`,;]*)$"
)

# Historical allowlist: path -> reason. Never line- or pattern-scoped, and
# live operational paths are rejected by scan_repository().
ALLOWLIST: dict[str, str] = {
    "docs/identity-migration.md": (
        "Migration record: documents the legacy repository slug and its allowlist."
    ),
    "docs/plans/MASTER_IMPLEMENTATION_PLAN.md": (
        "Historical plan: records the legacy repository slug in the rename context."
    ),
    "scripts/check-identity.py": (
        "Scanner source: contains the legacy slug literal and regex patterns it detects."
    ),
    "tests/test_identity_migration.py": (
        "Identity scanner tests: fixtures intentionally contain the legacy repository slug."
    ),
}

#: Any spelling of the old product name.
_PRODUCT_RE = re.compile(r"(?i)agent[-_ ]?foundry")
#: Names in public registries. They change only when the new ones are registered.
_REGISTRY_RE = re.compile(
    r"(?i)@youcisla(?:/|%2f)agent-foundry|%40youcisla%2fagent--foundry|io\.github\.youcisla/agent-foundry"
    r"|agent[-_]foundry[-_]runtime|pkgs/npm/agent-foundry"
)
_COMPAT = "Keeps installations, scripts or imports from before the rename working."
PRODUCT_ALLOWLIST: dict[str, str] = {
    ".claude-plugin/marketplace.json": "Marketplace id, and the rename entry for installed plugins.",
    "CHANGELOG.md": "Release history.",
    "INSTALL.md": "Tells existing users how to move.",
    "README.md": "Tells existing users how to move.",
    "agent_foundry/__init__.py": _COMPAT,
    "agent_foundry/__main__.py": _COMPAT,
    "docs/cli.md": "Generated help text of `migrate`.",
    "docs/identity-migration.md": "Migration record.",
    "docs/plans/MASTER_IMPLEMENTATION_PLAN.md": "Records the rename.",
    "hooks/session-end.sh": _COMPAT,
    "hooks/session-start.sh": _COMPAT,
    "package.json": _COMPAT,
    "pyproject.toml": _COMPAT,
    "scripts/check-identity.py": "This scanner.",
    "scripts/check_artifacts.py": _COMPAT,
    "scripts/install.js": _COMPAT,
    "scripts/test-install.js": "Tests the upgrade from the old name.",
    "scripts/wheel-contents.txt": _COMPAT,
    "tests/conftest.py": "Removes old variables from the test environment.",
    "tests/test_rename.py": "Tests the upgrade from the old name.",
    "youcisla_swarm/cli.py": _COMPAT,
    "youcisla_swarm/commands.py": "Help text of `migrate`.",
    "web/llms.txt": "Tells readers the old name.",
    "youcisla_swarm/paths.py": _COMPAT,
}

_LIVE_EXACT = frozenset(
    {
        "package.json",
        "pyproject.toml",
        "server.json",
        "README.md",
        "INSTALL.md",
        "SECURITY.md",
        "install.sh",
        "docs/releasing.md",
        "docs/launch-plan.md",
        "scripts/gen-site-data.py",
    }
)
_LIVE_PREFIXES = (
    ".github/",
    ".claude-plugin/",
    ".codex-plugin/",
    ".cursor-plugin/",
    ".antigravity/",
    ".claude/",
    ".codebuddy/",
    ".codex/",
    ".cursor/",
    ".gemini/",
    ".joycode/",
    ".kimi/",
    ".openclaw/",
    ".opencode/",
    ".qwen/",
    ".zed/",
    "web/",
    "skills/",
    "scripts/install",
    "scripts/test-install",
    "scripts/publish",
    "docs/npm-publish/",
)
_URL_DELIMITERS = set(" \t\r\n\"'<>()[]{}`,;")


def is_live_operational_path(path: str) -> bool:
    """Return True when a path is operational and may never be allowlisted."""
    normalized = path.replace("\\", "/")
    if normalized.startswith("./"):
        normalized = normalized[2:]
    return normalized in _LIVE_EXACT or normalized.startswith(_LIVE_PREFIXES)


def parse_remote_url(url: str) -> str:
    """Parse a GitHub remote URL into `owner/repo`."""
    value = url.strip()
    if not value:
        raise ValueError("empty remote URL")
    if value.lower().startswith("git+"):
        value = value[4:]
    if "://" in value:
        parts = urlsplit(value)
        host = (parts.hostname or "").lower()
        if host != "github.com":
            raise ValueError(f"unsupported remote host in {url!r}")
        path = parts.path
    else:
        match = re.match(r"(?i)^(?:[^@/\s]+@)?github\.com:(.+)$", value)
        if not match:
            raise ValueError(f"unsupported remote URL {url!r}")
        path = match.group(1)
    segments = [segment for segment in path.strip("/").split("/") if segment]
    if len(segments) < 2:
        raise ValueError(f"remote URL does not contain owner/repo: {url!r}")
    owner, repo = segments[0], segments[1]
    if repo.lower().endswith(".git"):
        repo = repo[:-4]
    slug = f"{owner}/{repo}"
    if not _SLUG_SHAPE_RE.match(slug):
        raise ValueError(f"invalid repository slug parsed from {url!r}")
    return slug


def _run_git(root: Path, *args: str) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        ["git", "-C", str(root), *args],
        capture_output=True,
        check=False,
    )


def _tracked_files(root: Path) -> list[str]:
    result = _run_git(root, "ls-files", "-z")
    if result.returncode != 0:
        stderr = result.stderr.decode("utf-8", "replace").strip()
        raise RuntimeError(f"git ls-files failed in {root}: {stderr}")
    names = [
        part.decode("utf-8", "surrogateescape").replace("\\", "/")
        for part in result.stdout.split(b"\0")
        if part
    ]
    return sorted(set(names))


def resolve_current_slug(root: Path, override: str | None = None) -> str:
    """Resolve the current slug from --slug or `git remote get-url origin`."""
    if override is not None:
        if not _SLUG_SHAPE_RE.match(override):
            raise ValueError(f"--slug must be owner/repo, got {override!r}")
        return override
    result = _run_git(root, "remote", "get-url", "origin")
    if result.returncode != 0:
        stderr = result.stderr.decode("utf-8", "replace").strip()
        detail = f": {stderr}" if stderr else ""
        raise ValueError(
            "cannot determine current repository slug: git remote get-url origin "
            f"failed{detail}; pass --slug owner/repo"
        )
    return parse_remote_url(result.stdout.decode("utf-8", "replace").strip())


def _is_ignored_occurrence(line: str, match: re.Match[str]) -> bool:
    prefix = line[: match.start()]
    if prefix.endswith("@"):
        before = prefix[-2] if len(prefix) >= 2 else ""
        lowered_prefix = prefix.lower()
        npm_url = before == "/" and any(
            marker in lowered_prefix
            for marker in ("npmjs.com/package/@", "registry.npmjs.org/@", "npm.im/@")
        )
        is_package = not prefix.lower().endswith("git@") and (
            not before or before.isspace() or before in "\"'`([{=,:;>"
        )
        return bool(is_package or npm_url)
    lowered = prefix.lower()
    if lowered.endswith("io.github."):
        head = prefix[: -len("io.github.")]
        if not head or head[-1].isspace() or head[-1] in "\"'`([{=,:;>":
            return True
    return False


def _classify_variant(url_prefix: str) -> str:
    lowered = url_prefix.lower()
    if "raw.githubusercontent.com" in lowered:
        return "raw"
    if "api.github.com" in lowered:
        return "api"
    if "codeload.github.com" in lowered:
        return "codeload"
    if "git+" in lowered:
        if "ssh" in lowered:
            return "git+ssh"
        if "http://" in lowered and "https://" not in lowered:
            return "git+http"
        return "git+https"
    if lowered.startswith("http://"):
        return "http"
    if lowered.startswith("https://"):
        return "https"
    if lowered.startswith("ssh://") or lowered.endswith("@github.com:"):
        return "ssh"
    if lowered.startswith("git://"):
        return "git"
    if "github.com/" in lowered:
        return "github"
    return "bare"


def _url_host_and_path(url_prefix: str, matched: str, suffix: str) -> tuple[str, str]:
    if not url_prefix:
        return "", matched + suffix
    stripped = url_prefix[4:] if url_prefix.lower().startswith("git+") else url_prefix
    if "://" not in stripped and ":" in stripped:
        # SCP-like git@github.com:owner/repo.git
        remainder = stripped.split(":", 1)[1]
        return "github.com", "/" + remainder + matched + suffix
    url_token = stripped + matched + suffix
    if "://" not in url_token:
        url_token = "https://" + url_token
    parts = urlsplit(url_token)
    return (parts.hostname or "").lower(), parts.path


def _build_hit(path: str, line_number: int, line: str, match: re.Match[str]) -> dict[str, object]:
    left = match.start()
    while left > 0 and line[left - 1] not in _URL_DELIMITERS:
        left -= 1
    right = match.end()
    while right < len(line) and line[right] not in _URL_DELIMITERS:
        right += 1
    token = line[left:right].rstrip(".,;:")
    token_match = _SLUG_RE.search(token)
    if token_match is None:
        token = match.group(0)
        token_match = match
    prefix = token[: token_match.start()]
    suffix = token[token_match.end() :]
    matched = token_match.group(0)

    url_prefix = ""
    for pattern in (
        _FULL_URL_PREFIX_RE,
        _SCP_URL_PREFIX_RE,
        _BARE_HOST_PREFIX_RE,
    ):
        prefix_match = pattern.search(prefix)
        if prefix_match:
            url_prefix = prefix_match.group(1)
            break

    host, url_path = _url_host_and_path(url_prefix, matched, suffix)
    variant = _classify_variant(url_prefix)
    flags: list[str] = []
    if matched != LEGACY_SLUG:
        flags.append("backslash" if "\\" in matched else "case-insensitive")
    if suffix.lower().startswith(".git") or url_path.lower().endswith(".git"):
        flags.append("git-suffix")

    return {
        "path": path,
        "line": line_number,
        "column": match.start() + 1,
        "matched": matched,
        "variant": variant,
        "flags": flags,
        "host": host,
        "url_path": url_path,
        "line_text": line.strip(),
    }


def scan_repository(
    root: Path,
    current_slug: str | None = None,
    allowlist: Mapping[str, str] | None = None,
) -> dict[str, object]:
    """Scan tracked files under root and return a deterministic result dict."""
    root = Path(root).resolve()
    allowlist_errors: list[str] = []
    normalized_allowlist: dict[str, str] = {}
    source_allowlist = ALLOWLIST if allowlist is None else allowlist
    for raw_path, reason in source_allowlist.items():
        path = raw_path.replace("\\", "/")
        if path.startswith("./"):
            path = path[2:]
        normalized_allowlist[path] = reason if isinstance(reason, str) else ""
        if not isinstance(reason, str) or not reason.strip():
            allowlist_errors.append(f"allowlist entry {path!r} must include a non-empty reason")
        if is_live_operational_path(path):
            allowlist_errors.append(
                f"allowlist entry {path!r} is a live operational path and may not be allowlisted"
            )

    resolved_slug = resolve_current_slug(root) if current_slug is None else current_slug
    if not _SLUG_SHAPE_RE.match(resolved_slug):
        raise ValueError(f"current slug must be owner/repo, got {resolved_slug!r}")

    tracked = _tracked_files(root)
    tracked_set = set(tracked)
    scan_paths = sorted(
        tracked_set | {path for path in normalized_allowlist if (root / path).is_file()}
    )

    violations: list[dict[str, object]] = []
    allowlisted_hits: list[dict[str, object]] = []
    for rel_path in scan_paths:
        file_path = root / rel_path
        try:
            resolved = file_path.resolve(strict=True)
            resolved.relative_to(root)
        except OSError:
            continue
        except ValueError:
            violations.append(
                {
                    "path": rel_path,
                    "line": 0,
                    "column": 1,
                    "matched": "",
                    "variant": "symlink-escape",
                    "flags": ["symlink"],
                    "host": "",
                    "url_path": "",
                    "line_text": "symlink resolves outside the repository",
                    "allowlisted": rel_path in normalized_allowlist,
                }
            )
            continue
        try:
            data = resolved.read_bytes()
        except OSError:
            continue
        if b"\0" in data:
            continue
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            continue
        for line_number, line in enumerate(text.splitlines(), 1):
            for match in _SLUG_RE.finditer(line):
                if _is_ignored_occurrence(line, match):
                    continue
                hit = _build_hit(rel_path, line_number, line, match)
                hit["allowlisted"] = rel_path in normalized_allowlist
                if rel_path in normalized_allowlist:
                    allowlisted_hits.append(hit)
                else:
                    violations.append(hit)

    hit_paths = {str(hit["path"]) for hit in allowlisted_hits}
    stale_allowlist = [
        {"path": path, "reason": reason}
        for path, reason in sorted(normalized_allowlist.items())
        if path not in hit_paths
    ]
    ok = not violations and not stale_allowlist and not allowlist_errors
    return {
        "ok": ok,
        "current_slug": resolved_slug,
        "legacy_slug": LEGACY_SLUG,
        "allowlist": dict(sorted(normalized_allowlist.items())),
        "violations": violations,
        "allowlisted_hits": allowlisted_hits,
        "stale_allowlist": stale_allowlist,
        "allowlist_errors": allowlist_errors,
    }


def scan_product_name(root: Path, allowlist: Mapping[str, str]) -> dict[str, list]:
    """Uses of the old product name outside the allowlist, and stale entries."""
    root = Path(root).resolve()
    hits: list[dict[str, object]] = []
    used = set()
    for path in _tracked_files(root):
        target = root / path
        if target.is_symlink() or not target.is_file():
            continue
        try:
            lines = target.read_text(encoding="utf-8").splitlines()
        except (OSError, UnicodeDecodeError):
            continue
        for number, line in enumerate([path, *lines]):
            if _PRODUCT_RE.search(_REGISTRY_RE.sub("", _SLUG_RE.sub("", line))):
                used.add(path)
                if path not in allowlist:
                    hits.append({"path": path, "line": number, "line_text": line.strip()[:160]})
    return {"product_name": hits, "stale_product_allowlist": sorted(set(allowlist) - used)}


def _print_human(result: Mapping[str, object]) -> None:
    print(
        f"identity check: current slug {result['current_slug']}; "
        f"legacy slug {result['legacy_slug']}"
    )
    violations = result["violations"]
    assert isinstance(violations, list)
    for hit in violations:
        assert isinstance(hit, dict)
        flags = ",".join(hit["flags"]) or "-"
        host = hit["host"] or "-"
        print(
            f"FAIL {hit['path']}:{hit['line']}:{hit['column']} "
            f"variant={hit['variant']} flags={flags} host={host} "
            f"path={hit['url_path']} matched={hit['matched']}"
        )
        print(f"  {hit['line_text']}")
    stale = result["stale_allowlist"]
    assert isinstance(stale, list)
    for entry in stale:
        assert isinstance(entry, dict)
        print(
            f"STALE allowlist entry {entry['path']}: no legacy slug occurrences remain "
            f"(reason: {entry['reason']})"
        )
    errors = result["allowlist_errors"]
    assert isinstance(errors, list)
    for message in errors:
        print(f"POLICY {message}")
    allowed_hits = result["allowlisted_hits"]
    assert isinstance(allowed_hits, list)
    for hit in result["product_name"]:  # type: ignore[attr-defined]
        print(f"FAIL {hit['path']}:{hit['line']} old product name: {hit['line_text']}")
    for path in result["stale_product_allowlist"]:  # type: ignore[attr-defined]
        print(f"STALE product name entry {path}")
    if result["ok"]:
        allowed_paths = {str(hit["path"]) for hit in allowed_hits}
        print(
            f"identity check OK: {len(allowed_hits)} allowlisted historical hit(s) "
            f"across {len(allowed_paths)} file(s); 0 unallowlisted hits"
        )
    else:
        print(
            f"identity check FAILED: {len(violations)} unallowlisted hit(s), "
            f"{len(stale)} stale allowlist entry(ies), {len(errors)} policy error(s)"
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Fail on live occurrences of the legacy repository slug."
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=None,
        help="repository root to scan (default: parent of scripts/)",
    )
    parser.add_argument(
        "--slug",
        default=None,
        help="override current owner/repo instead of reading origin remote",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="emit machine-readable JSON",
    )
    args = parser.parse_args(argv)

    root = args.root.resolve() if args.root is not None else Path(__file__).resolve().parent.parent
    if not root.is_dir():
        print(f"error: root is not a directory: {root}", file=sys.stderr)
        return 2
    try:
        result = scan_repository(root, current_slug=args.slug)
        product = scan_product_name(root, PRODUCT_ALLOWLIST if args.root is None else {})
        result.update(product)
        result["ok"] = bool(result["ok"]) and not any(product.values())
    except (OSError, RuntimeError, ValueError) as exc:
        if args.json:
            print(json.dumps({"ok": False, "error": str(exc)}, indent=2, sort_keys=True))
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(result, indent=2, sort_keys=True))
    else:
        _print_human(result)
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
