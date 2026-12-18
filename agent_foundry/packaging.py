"""Portable packaging validation and deterministic flat bundle builder (S2-01).

Native harnesses consume a flat ``<root>/<skill>/SKILL.md`` layout; this module
validates the repository manifests and builds a canonical, reproducible bundle
that needs no Python runtime to install or load skills. Existing installers and
release artifacts remain unchanged.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import time
import zipfile
from pathlib import Path
from typing import Any

from jsonschema import Draft7Validator

from . import catalog

PORTABLE_SCHEMA_VERSION = 1
PORTABLE_MANIFEST_NAME = "manifest.json"
PORTABLE_PREFIX = "agent-foundry-portable-"
PACKAGE_NAME = "@youcisla/agent-foundry"
SKILL_NAME_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
SKILL_FOLDER_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
PLUGIN_MANIFESTS = (
    ".claude-plugin/plugin.json",
    ".codex-plugin/plugin.json",
    ".cursor-plugin/plugin.json",
    "claude_code_plugin.json",
)
SKIP_PARTS = {"__pycache__", ".pytest_cache"}
REGISTRY_TYPES = {"npm", "pypi", "oci", "mcpb", "nuget"}


class PackagingError(ValueError):
    """Raised when portable packaging validation or building fails."""


def _load_toml(path: Path) -> dict[str, Any]:
    try:
        import tomllib
    except ModuleNotFoundError:  # Python 3.10
        import tomli as tomllib  # type: ignore[no-redef]
    return tomllib.loads(path.read_text(encoding="utf-8"))


def _read_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise PackagingError(f"{path}: invalid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise PackagingError(f"{path}: expected a JSON object")
    return data


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _relative_to_root(root: Path, path: Path) -> str:
    try:
        return path.resolve().relative_to(root).as_posix()
    except ValueError as exc:
        raise PackagingError(f"path resolves outside repository: {path}") from exc


def _tracked_files(root: Path) -> list[str]:
    result = subprocess.run(
        ["git", "-C", str(root), "ls-files", "-z"], capture_output=True, check=False
    )
    if result.returncode != 0:
        detail = result.stderr.decode("utf-8", "replace").strip()
        raise PackagingError(f"cannot list tracked files: {detail or result.returncode}")
    return sorted(entry for entry in result.stdout.decode("utf-8").split("\0") if entry)


def _safe_file(root: Path, rel: str) -> Path:
    path = root / rel
    resolved = path.resolve()
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise PackagingError(f"tracked path escapes repository: {rel}") from exc
    if not resolved.is_file():
        raise PackagingError(f"tracked file is missing from worktree: {rel}")
    return resolved


def _validate_server(root: Path, problems: list[str], version: str) -> None:
    path = root / "server.json"
    if not path.is_file():
        problems.append("server.json is missing")
        return
    try:
        server = _read_json(path)
    except PackagingError as exc:
        problems.append(str(exc))
        return
    name = server.get("name")
    if not isinstance(name, str) or "/" not in name:
        problems.append("server.json: name must be a registry identifier")
    if server.get("version") != version:
        problems.append(
            f"server.json: version {server.get('version')!r} != package.json {version!r}"
        )
    repository = server.get("repository")
    if not isinstance(repository, dict) or not isinstance(repository.get("url"), str):
        problems.append("server.json: repository.url is required")
    packages = server.get("packages")
    if not isinstance(packages, list) or not packages:
        problems.append("server.json: packages must be a non-empty list")
        return
    for index, package in enumerate(packages):
        prefix = f"server.json: packages[{index}]"
        if not isinstance(package, dict):
            problems.append(f"{prefix} must be an object")
            continue
        registry_type = package.get("registryType")
        if registry_type not in REGISTRY_TYPES:
            problems.append(f"{prefix}: unsupported registryType {registry_type!r}")
        identifier = package.get("identifier")
        if not isinstance(identifier, str) or not identifier.strip():
            problems.append(f"{prefix}: identifier is required")
        if package.get("version") != version:
            problems.append(f"{prefix}: version {package.get('version')!r} != {version!r}")
        transport = package.get("transport")
        if not isinstance(transport, dict) or transport.get("type") != "stdio":
            problems.append(f"{prefix}: stdio transport is required")


def validate_manifests(root: str | Path) -> list[str]:
    """Return every manifest/skill/agent contract problem for ``root``."""
    root = Path(root).resolve()
    problems: list[str] = []
    try:
        package = _read_json(root / "package.json")
    except PackagingError as exc:
        return [str(exc)]
    version = package.get("version")
    if not isinstance(version, str) or not re.fullmatch(r"\d+\.\d+\.\d+", version):
        problems.append(f"package.json: invalid version {version!r}")
        version = ""
    if package.get("name") != PACKAGE_NAME:
        problems.append(f"package.json: name must be {PACKAGE_NAME}")

    pyproject_path = root / "pyproject.toml"
    if not pyproject_path.is_file():
        problems.append("pyproject.toml is missing")
    else:
        try:
            pyproject = _load_toml(pyproject_path)
        except Exception as exc:
            problems.append(f"pyproject.toml: unreadable ({exc})")
        else:
            py_version = str(pyproject.get("project", {}).get("version", ""))
            if py_version != version:
                problems.append(
                    f"pyproject.toml: version {py_version!r} != package.json {version!r}"
                )

    _validate_server(root, problems, version)

    for rel in PLUGIN_MANIFESTS:
        path = root / rel
        if not path.is_file():
            problems.append(f"{rel} is missing")
            continue
        try:
            plugin = _read_json(path)
        except PackagingError as exc:
            problems.append(str(exc))
            continue
        if plugin.get("version") != version:
            problems.append(f"{rel}: version {plugin.get('version')!r} != {version!r}")

    schema_path = root / "schemas" / "skill-manifest.schema.json"
    validator: Draft7Validator | None = None
    if not schema_path.is_file():
        problems.append("schemas/skill-manifest.schema.json is missing")
    else:
        try:
            validator = Draft7Validator(_read_json(schema_path))
        except Exception as exc:
            problems.append(f"schemas/skill-manifest.schema.json: invalid ({exc})")

    skills_dir = root / "skills"
    skill_paths = list(catalog.iter_skill_paths(skills_dir)) if skills_dir.is_dir() else []
    if not skill_paths:
        problems.append("no skills found under skills/")
    seen_skill_ids: dict[str, str] = {}
    for path in skill_paths:
        rel = _relative_to_root(root, path)
        try:
            path.resolve().relative_to((root / "skills").resolve())
        except ValueError:
            problems.append(f"{rel}: resolves outside skills/")
            continue
        if any(part in SKIP_PARTS for part in Path(rel).parts):
            problems.append(f"{rel}: cache path is not portable")
            continue
        folder = path.parent.name
        if not SKILL_FOLDER_RE.fullmatch(folder):
            problems.append(f"{rel}: folder name {folder!r} is not a kebab-case skill id")
        try:
            entry = catalog.load_skill(path, repo_root=root)
        except (OSError, UnicodeDecodeError) as exc:
            problems.append(f"{rel}: unreadable ({exc})")
            continue
        fm = entry.frontmatter
        manifest = entry.manifest
        name = fm.get("name")
        if name != folder:
            problems.append(f"{rel}: frontmatter name {name!r} must match folder {folder!r}")
        description = catalog.clean_description(fm.get("description"))
        if not description:
            problems.append(f"{rel}: description is required")
        if len(description) > 500:
            problems.append(f"{rel}: description exceeds 500 characters")
        if validator is not None:
            for error in sorted(validator.iter_errors(manifest), key=lambda e: list(e.path)):
                location = "/".join(str(part) for part in error.path) or "<root>"
                problems.append(f"{rel}: schema {location}: {error.message}")
        skill_id = manifest["id"]
        if skill_id in seen_skill_ids:
            problems.append(
                f"duplicate skill id {skill_id!r}: {seen_skill_ids[skill_id]} and {rel}"
            )
        else:
            seen_skill_ids[skill_id] = rel

    agents_dir = root / "agents"
    agent_paths = sorted(agents_dir.glob("*/AGENT.md")) if agents_dir.is_dir() else []
    if not agent_paths:
        problems.append("no agents found under agents/*/AGENT.md")
    for path in agent_paths:
        rel = _relative_to_root(root, path)
        try:
            path.resolve().relative_to((root / "agents").resolve())
        except ValueError:
            problems.append(f"{rel}: resolves outside agents/")
            continue
        folder = path.parent.name
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            problems.append(f"{rel}: unreadable ({exc})")
            continue
        agent_fm = catalog.parse_frontmatter(text)
        if not agent_fm:
            problems.append(f"{rel}: missing frontmatter")
            continue
        if agent_fm.get("name") != folder:
            problems.append(
                f"{rel}: frontmatter name {agent_fm.get('name')!r} must match {folder!r}"
            )
        if not str(agent_fm.get("description") or "").strip():
            problems.append(f"{rel}: description is required")
    return sorted(set(problems))


def _portable_sources(root: Path) -> tuple[dict[str, bytes], dict[str, bytes]]:
    """Return (skill archive entries, agent archive entries) from tracked files."""
    tracked = _tracked_files(root)
    skill_entries: dict[str, bytes] = {}
    agent_entries: dict[str, bytes] = {}
    for rel in tracked:
        parts = Path(rel).parts
        if any(part in SKIP_PARTS for part in parts) or rel.endswith((".pyc", ".pyo")):
            raise PackagingError(f"tracked cache/compiled file is not portable: {rel}")
        if parts and parts[0] == "skills":
            if len(parts) < 2 or parts[1] not in {"core", "optional"}:
                raise PackagingError(f"skill input is outside core/optional: {rel}")
            if len(parts) < 4:
                raise PackagingError(f"skill input is not inside a skill folder: {rel}")
            arcname = f"skills/{parts[2]}/{'/'.join(parts[3:])}"
            target = skill_entries
        elif parts and parts[0] == "agents":
            if len(parts) < 3:
                raise PackagingError(f"agent input is not inside an agent folder: {rel}")
            arcname = f"agents/{parts[1]}/{'/'.join(parts[2:])}"
            target = agent_entries
        else:
            continue
        resolved = _safe_file(root, rel)
        if arcname in target:
            raise PackagingError(f"duplicate archive entry: {arcname}")
        target[arcname] = resolved.read_bytes()
    return skill_entries, agent_entries


def canonical_portable_manifest(root: str | Path) -> dict[str, Any]:
    """Build the deterministic portable manifest after validating ``root``."""
    root = Path(root).resolve()
    problems = validate_manifests(root)
    if problems:
        raise PackagingError("; ".join(problems))
    package = _read_json(root / "package.json")
    skills = []
    for entry in catalog.iter_skills(root / "skills", repo_root=root):
        manifest = entry.manifest
        skills.append(
            {
                "id": manifest["id"],
                "name": manifest["name"],
                "category": manifest["category"],
                "version": manifest["version"],
                "path": f"skills/{manifest['id']}/SKILL.md",
                "sha256": manifest["sha256"],
                "description": manifest["description"],
            }
        )
    skills.sort(key=lambda item: item["id"])
    agents = []
    for path in sorted((root / "agents").glob("*/AGENT.md")):
        agent_fm = catalog.parse_frontmatter(path.read_text(encoding="utf-8")) or {}
        agents.append(
            {
                "id": path.parent.name,
                "name": str(agent_fm.get("name") or path.parent.name),
                "path": f"agents/{path.parent.name}/AGENT.md",
                "sha256": _sha256_file(path.resolve()),
            }
        )
    agents.sort(key=lambda item: item["id"])
    return {
        "schema_version": PORTABLE_SCHEMA_VERSION,
        "package": {"name": package["name"], "version": package["version"]},
        "layout": "flat-per-skill",
        "skills": skills,
        "agents": agents,
    }


def _archive_epoch(root: Path) -> tuple[int, int, int, int, int, int]:
    explicit = os.environ.get("SOURCE_DATE_EPOCH")
    if explicit:
        try:
            seconds = int(explicit)
        except ValueError as exc:
            raise PackagingError("SOURCE_DATE_EPOCH must be an integer") from exc
    else:
        result = subprocess.run(
            ["git", "-C", str(root), "log", "-1", "--format=%ct"],
            capture_output=True,
            text=True,
            check=False,
        )
        raw = result.stdout.strip()
        seconds = int(raw) if result.returncode == 0 and raw.isdigit() else 315532800
    return time.gmtime(seconds)[:6]


def build_portable_package(
    root: str | Path,
    out_dir: str | Path,
    *,
    epoch: tuple[int, int, int, int, int, int] | None = None,
) -> dict[str, Any]:
    """Build a deterministic portable zip and return its manifest/digest."""
    root = Path(root).resolve()
    manifest = canonical_portable_manifest(root)
    skill_entries, agent_entries = _portable_sources(root)
    license_path = root / "LICENSE"
    if "LICENSE" not in _tracked_files(root) or not license_path.is_file():
        raise PackagingError("tracked LICENSE is required")
    manifest_bytes = (
        json.dumps(manifest, sort_keys=True, separators=(",", ":"), ensure_ascii=True) + "\n"
    ).encode("utf-8")
    entries: dict[str, bytes] = {}
    for name, data in (*skill_entries.items(), *agent_entries.items()):
        entries[name] = data
    entries[PORTABLE_MANIFEST_NAME] = manifest_bytes
    entries["LICENSE"] = license_path.read_bytes()
    for skill in manifest["skills"]:
        if skill["path"] not in entries:
            raise PackagingError(f"tracked skill input missing from bundle: {skill['path']}")
    seen_case: set[str] = set()
    for name in entries:
        key = name.lower()
        if key in seen_case:
            raise PackagingError(f"case-insensitive archive collision: {name}")
        seen_case.add(key)

    out = Path(out_dir).expanduser().resolve()
    if out.is_symlink():
        raise PackagingError("output directory may not be a symlink")
    out.mkdir(parents=True, exist_ok=True)
    filename = f"{PORTABLE_PREFIX}{manifest['package']['version']}.zip"
    target = out / filename
    if target.is_symlink():
        raise PackagingError("output file may not be a symlink")
    stamp = epoch or _archive_epoch(root)
    tmp = target.with_name(target.name + ".tmp")
    try:
        with zipfile.ZipFile(tmp, "w") as archive:
            for name in sorted(entries):
                info = zipfile.ZipInfo(name, date_time=stamp)
                info.compress_type = zipfile.ZIP_DEFLATED
                info.create_system = 3
                info.external_attr = (0o100644 & 0xFFFF) << 16
                archive.writestr(info, entries[name], compresslevel=9)
        os.replace(tmp, target)
    finally:
        tmp.unlink(missing_ok=True)
    return {
        "path": str(target),
        "filename": filename,
        "sha256": _sha256_file(target),
        "files": len(entries),
        "manifest": manifest,
    }
