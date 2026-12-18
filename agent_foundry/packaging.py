"""Portable packaging validation and deterministic flat bundle builder (S2-01).

Native harnesses consume a flat ``<root>/<skill>/SKILL.md`` layout; this module
validates the repository manifests and builds a canonical, reproducible bundle
that needs no Python runtime to install or load skills. Existing installers and
release artifacts remain unchanged.
"""

from __future__ import annotations

import email.parser
import hashlib
import json
import os
import re
import subprocess
import tarfile
import tempfile
import time
import zipfile
from pathlib import Path
from typing import Any

from jsonschema import Draft7Validator

from . import catalog
from .capabilities import SUPPORT_MATRIX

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


def _read_repo_json(root: Path, rel: str) -> dict[str, Any]:
    path = root / rel
    if not path.is_file():
        raise PackagingError(f"{rel} is missing")
    resolved = path.resolve()
    try:
        resolved_rel = resolved.relative_to(root).as_posix()
    except ValueError as exc:
        raise PackagingError(f"{rel}: resolves outside repository") from exc
    if resolved_rel != Path(rel).as_posix():
        raise PackagingError(f"{rel}: symlink or path alias is not portable")
    return _read_json(resolved)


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


def _tracked_files_optional(root: Path) -> set[str] | None:
    try:
        return set(_tracked_files(root))
    except PackagingError:
        return None


def _safe_file(root: Path, rel: str) -> Path:
    path = root / rel
    resolved = path.resolve()
    try:
        resolved_rel = resolved.relative_to(root).as_posix()
    except ValueError as exc:
        raise PackagingError(f"tracked path escapes repository: {rel}") from exc
    if resolved_rel != Path(rel).as_posix():
        raise PackagingError(f"tracked path is a symlink or path alias: {rel}")
    if not resolved.is_file():
        raise PackagingError(f"tracked file is missing from worktree: {rel}")
    return resolved


def _validate_server(root: Path, problems: list[str], version: str) -> None:
    path = root / "server.json"
    if not path.is_file():
        problems.append("server.json is missing")
        return
    try:
        server = _read_repo_json(root, "server.json")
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
    tracked = _tracked_files_optional(root)
    try:
        package = _read_repo_json(root, "package.json")
    except PackagingError as exc:
        return [str(exc)]
    version = package.get("version")
    if not isinstance(version, str) or not re.fullmatch(r"\d+\.\d+\.\d+", version):
        problems.append(f"package.json: invalid version {version!r}")
        version = ""
    if package.get("name") != PACKAGE_NAME:
        problems.append(f"package.json: name must be {PACKAGE_NAME}")
    bins = package.get("bin")
    if not isinstance(bins, dict) or not {"agent-foundry", "agent-foundry-install"} <= set(bins):
        problems.append(
            "package.json: bin must keep agent-foundry and agent-foundry-install entry points"
        )
    if not isinstance(package.get("main"), str) or not package["main"]:
        problems.append("package.json: main entry point is required")
    license_path = root / "LICENSE"
    if not license_path.is_file():
        problems.append("LICENSE is missing")
    elif tracked is not None and "LICENSE" not in tracked:
        problems.append("LICENSE is not Git-tracked")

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
        try:
            plugin = _read_repo_json(root, rel)
        except PackagingError as exc:
            problems.append(str(exc))
            continue
        if plugin.get("version") != version:
            problems.append(f"{rel}: version {plugin.get('version')!r} != {version!r}")

    validator: Draft7Validator | None = None
    try:
        validator = Draft7Validator(_read_repo_json(root, "schemas/skill-manifest.schema.json"))
    except Exception as exc:
        problems.append(f"schemas/skill-manifest.schema.json: invalid ({exc})")

    skills_dir = root / "skills"
    skill_paths = list(catalog.iter_skill_paths(skills_dir)) if skills_dir.is_dir() else []
    if not skill_paths:
        problems.append("no skills found under skills/")
    seen_skill_ids: dict[str, str] = {}
    for path in skill_paths:
        try:
            rel = path.relative_to(root).as_posix()
            resolved = path.resolve()
            resolved_rel = resolved.relative_to(root).as_posix()
        except (ValueError, OSError):
            problems.append(f"{path}: resolves outside repository")
            continue
        if resolved_rel != rel:
            problems.append(f"{rel}: symlink or path alias is not portable")
            continue
        parts = Path(rel).parts
        if len(parts) != 4 or parts[0] != "skills" or parts[1] not in {"core", "optional"}:
            problems.append(f"{rel}: skill layout must be skills/<category>/<skill>/SKILL.md")
            continue
        if tracked is not None and rel not in tracked:
            problems.append(f"{rel}: skill file is not Git-tracked")
            continue
        if any(part in SKIP_PARTS for part in parts):
            problems.append(f"{rel}: cache path is not portable")
            continue
        folder = path.parent.name
        if not SKILL_FOLDER_RE.fullmatch(folder):
            problems.append(f"{rel}: folder name {folder!r} is not a kebab-case skill id")
        try:
            entry = catalog.load_skill(resolved, repo_root=root)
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
        try:
            rel = path.relative_to(root).as_posix()
            resolved = path.resolve()
            resolved_rel = resolved.relative_to(root).as_posix()
        except (ValueError, OSError):
            problems.append(f"{path}: resolves outside repository")
            continue
        if resolved_rel != rel:
            problems.append(f"{rel}: symlink or path alias is not portable")
            continue
        if tracked is not None and rel not in tracked:
            problems.append(f"{rel}: agent file is not Git-tracked")
            continue
        folder = path.parent.name
        try:
            text = resolved.read_text(encoding="utf-8")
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
    package = _read_repo_json(root, "package.json")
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
        "adapters": {
            "default_layout": "flat-per-skill",
            "targets": sorted(row["harness"] for row in SUPPORT_MATRIX),
        },
        "skills": skills,
        "agents": agents,
    }


def _archive_epoch(root: Path) -> tuple[int, int, int, int, int, int]:
    zip_min = 315532800  # 1980-01-01, earliest ZIP timestamp
    zip_max = 4354819198  # 2107-12-31 23:59:58, latest ZIP timestamp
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
        seconds = int(raw) if result.returncode == 0 and raw.isdigit() else zip_min
    seconds = max(zip_min, min(seconds, zip_max))
    return time.gmtime(seconds)[:6]


def _normalized_epoch(
    epoch: tuple[int, int, int, int, int, int],
) -> tuple[int, int, int, int, int, int]:
    if epoch[0] < 1980:
        return (1980, 1, 1, 0, 0, 0)
    if epoch[0] > 2107:
        return (2107, 12, 31, 23, 59, 58)
    return epoch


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
    for agent in manifest["agents"]:
        if agent["path"] not in entries:
            raise PackagingError(f"tracked agent input missing from bundle: {agent['path']}")
    seen_case: set[str] = set()
    for name in entries:
        key = name.lower()
        if key in seen_case:
            raise PackagingError(f"case-insensitive archive collision: {name}")
        seen_case.add(key)

    raw_out = Path(out_dir).expanduser()
    if raw_out.is_symlink():
        raise PackagingError("output directory may not be a symlink")
    out = raw_out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    filename = f"{PORTABLE_PREFIX}{manifest['package']['version']}.zip"
    target = out / filename
    if target.is_symlink():
        raise PackagingError("output file may not be a symlink")
    stamp = _normalized_epoch(epoch or _archive_epoch(root))
    fd, tmp_name = tempfile.mkstemp(prefix=filename + ".", suffix=".tmp", dir=out)
    os.close(fd)
    tmp = Path(tmp_name)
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


def _normalize_dist_name(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).strip().lower()


def _artifact_metadata_problems(
    *, source_npm_name: str, source_version: str, source_py_name: str, artifacts: Path
) -> list[str]:
    problems: list[str] = []
    if not artifacts.is_dir():
        return [f"artifacts directory not found: {artifacts}"]
    tgzs = sorted(artifacts.glob("*.tgz"))
    wheels = sorted(artifacts.glob("*.whl"))
    sdists = sorted(artifacts.glob("*.tar.gz"))
    if not (tgzs or wheels or sdists):
        return [f"no built npm/PyPI artifacts found in {artifacts}"]
    for path in tgzs:
        try:
            with tarfile.open(path, "r:gz") as archive:
                member = next(
                    (
                        m
                        for m in archive.getmembers()
                        if m.name.endswith("package.json") and m.isfile()
                    ),
                    None,
                )
                stream = archive.extractfile(member) if member is not None else None
                if stream is None:
                    problems.append(f"{path.name}: package/package.json missing")
                    continue
                data = json.loads(stream.read().decode("utf-8"))
        except (OSError, tarfile.TarError, json.JSONDecodeError, AttributeError) as exc:
            problems.append(f"{path.name}: unreadable npm artifact ({exc})")
            continue
        if data.get("name") != source_npm_name:
            problems.append(
                f"{path.name}: npm name {data.get('name')!r} != source {source_npm_name!r}"
            )
        if data.get("version") != source_version:
            problems.append(
                f"{path.name}: npm version {data.get('version')!r} != source {source_version!r}"
            )
    for path in wheels:
        try:
            with zipfile.ZipFile(path) as archive:
                metadata_name = next(
                    (name for name in archive.namelist() if name.endswith(".dist-info/METADATA")),
                    None,
                )
                if metadata_name is None:
                    problems.append(f"{path.name}: dist-info/METADATA missing")
                    continue
                headers = email.parser.Parser().parsestr(
                    archive.read(metadata_name).decode("utf-8")
                )
        except (OSError, zipfile.BadZipFile, UnicodeDecodeError) as exc:
            problems.append(f"{path.name}: unreadable wheel ({exc})")
            continue
        if _normalize_dist_name(str(headers.get("Name", ""))) != _normalize_dist_name(
            source_py_name
        ):
            problems.append(
                f"{path.name}: wheel name {headers.get('Name')!r} != source {source_py_name!r}"
            )
        if str(headers.get("Version", "")) != source_version:
            problems.append(
                f"{path.name}: wheel version {headers.get('Version')!r} != source {source_version!r}"
            )
    for path in sdists:
        try:
            with tarfile.open(path, "r:gz") as archive:
                member = next(
                    (
                        m
                        for m in archive.getmembers()
                        if m.name.endswith("/PKG-INFO") and m.isfile()
                    ),
                    None,
                )
                stream = archive.extractfile(member) if member is not None else None
                if stream is None:
                    problems.append(f"{path.name}: PKG-INFO missing")
                    continue
                headers = email.parser.Parser().parsestr(stream.read().decode("utf-8"))
        except (OSError, tarfile.TarError, UnicodeDecodeError, AttributeError) as exc:
            problems.append(f"{path.name}: unreadable sdist ({exc})")
            continue
        if _normalize_dist_name(str(headers.get("Name", ""))) != _normalize_dist_name(
            source_py_name
        ):
            problems.append(
                f"{path.name}: sdist name {headers.get('Name')!r} != source {source_py_name!r}"
            )
        if str(headers.get("Version", "")) != source_version:
            problems.append(
                f"{path.name}: sdist version {headers.get('Version')!r} != source {source_version!r}"
            )
    return problems


def compare_source_artifacts(root: str | Path, artifacts_dir: str | Path) -> list[str]:
    """Compare built npm/PyPI artifact metadata with source manifests."""
    root = Path(root).resolve()
    try:
        package = _read_repo_json(root, "package.json")
        pyproject = _load_toml(root / "pyproject.toml")
    except Exception as exc:
        return [f"cannot read source manifests: {exc}"]
    source_version = str(package.get("version", ""))
    source_py_name = str(pyproject.get("project", {}).get("name", ""))
    artifacts = Path(artifacts_dir).expanduser().resolve()
    return _artifact_metadata_problems(
        source_npm_name=str(package.get("name", "")),
        source_version=source_version,
        source_py_name=source_py_name,
        artifacts=artifacts,
    )
