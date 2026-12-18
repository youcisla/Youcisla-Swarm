#!/usr/bin/env python3
"""Source-first release reservation and reconcile helpers (AF-010).

The GitHub Actions release workflow uses this module for the deterministic
parts of the release contract; offline tests exercise the same functions with
fake tag, registry, and asset stores (acceptance A-H).

Release identity is pinned in the annotated tag message as a canonical JSON
manifest. The tag is the atomic reservation: a retry reads the tag and reuses
its version and manifest; it never recomputes a different version.

CLI examples:
  python scripts/release_state.py declared-version
  python scripts/release_state.py manifest --source-sha SHA --version V \
      --release-commit-sha SHA --workflow-run-id ID --workflow-ref REF \
      --npm-tarball FILE --wheel FILE --sdist FILE --out manifest.json
  python scripts/release_state.py tag-message --manifest-file manifest.json
  python scripts/release_state.py parse-tag --message-file msg.txt
  python scripts/release_state.py plan --source-sha SHA --declared V \
      --tags-file tags.json --published-file published.json
  python scripts/release_state.py verify-assets --manifest-file manifest.json --dir DIR
  python scripts/release_state.py npm-decision --manifest-file manifest.json --probe-file probe.json
  python scripts/release_state.py pypi-decision --manifest-file manifest.json --probe-file probe.json

Exit codes: 0 ok, 1 release-contract failure (code printed in JSON), 2 usage.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import re
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

try:
    import tomllib
except ModuleNotFoundError:  # Python 3.10 uses the tomli backport dependency
    import tomli as tomllib

SCHEMA_VERSION = 1
TAG_PREFIX = "v"
MANIFEST_ASSET_NAME = "release-manifest.json"
TAG_MARKER = "release-manifest:"
VERSION_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")


class ReleaseError(Exception):
    """A release contract failure with a stable machine-readable code."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def parse_version(raw: str) -> tuple[int, int, int]:
    match = VERSION_RE.match(raw.strip())
    if not match:
        raise ReleaseError("INVALID_VERSION", f"version must be MAJOR.MINOR.PATCH, got {raw!r}")
    return int(match.group(1)), int(match.group(2)), int(match.group(3))


def format_version(parts: tuple[int, int, int]) -> str:
    return f"{parts[0]}.{parts[1]}.{parts[2]}"


def bump_patch(version: str) -> str:
    major, minor, patch = parse_version(version)
    return format_version((major, minor, patch + 1))


def declared_version(repo: Path) -> str:
    """Read package.json and pyproject.toml and require exact version parity."""
    package = json.loads((repo / "package.json").read_text(encoding="utf-8"))
    pyproject = tomllib.loads((repo / "pyproject.toml").read_text(encoding="utf-8"))
    npm_version = str(package.get("version", "")).strip()
    py_version = str(pyproject.get("project", {}).get("version", "")).strip()
    if not npm_version or npm_version != py_version:
        raise ReleaseError(
            "VERSION_SYNC_MISMATCH",
            f"package.json {npm_version!r} != pyproject.toml {py_version!r}",
        )
    parse_version(npm_version)
    return npm_version


def canonical_json(document: dict) -> bytes:
    return json.dumps(document, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode(
        "utf-8"
    )


def manifest_sha256(manifest: dict) -> str:
    return hashlib.sha256(canonical_json(manifest)).hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha512_bytes(data: bytes) -> str:
    return hashlib.sha512(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


def sha512_file(path: Path) -> str:
    return sha512_bytes(path.read_bytes())


def sha512_hex_to_ssri(hex_digest: str) -> str:
    """Convert a hex SHA-512 digest to the npm dist.integrity SSRI form."""
    raw = bytes.fromhex(hex_digest)
    if len(raw) != 64:
        raise ReleaseError("INVALID_DIGEST", "npm_tarball_sha512 must be 64-byte SHA-512 hex")
    return "sha512-" + base64.b64encode(raw).decode("ascii")


def _valid_hex(value: Any, length: int) -> bool:
    return (
        isinstance(value, str)
        and len(value) == length
        and all(ch in "0123456789abcdef" for ch in value)
    )


def validate_manifest(manifest: dict) -> dict:
    if not isinstance(manifest, dict):
        raise ReleaseError("INVALID_MANIFEST", "manifest must be a JSON object")
    parse_version(str(manifest.get("version", "")))
    artifacts = manifest.get("artifacts")
    filenames = manifest.get("filenames")
    if not isinstance(artifacts, dict) or not isinstance(filenames, dict):
        raise ReleaseError("INVALID_MANIFEST", "manifest requires artifacts and filenames objects")
    if not _valid_hex(artifacts.get("npm_tarball_sha512"), 128):
        raise ReleaseError("INVALID_MANIFEST", "invalid npm_tarball_sha512 digest")
    if not _valid_hex(artifacts.get("wheel_sha256"), 64):
        raise ReleaseError("INVALID_MANIFEST", "invalid wheel_sha256 digest")
    if not _valid_hex(artifacts.get("sdist_sha256"), 64):
        raise ReleaseError("INVALID_MANIFEST", "invalid sdist_sha256 digest")
    npm_sha256 = artifacts.get("npm_tarball_sha256")
    if npm_sha256 not in ("", None) and not _valid_hex(npm_sha256, 64):
        raise ReleaseError("INVALID_MANIFEST", "invalid npm_tarball_sha256 digest")
    names: list[str] = []
    for key in ("npm_tarball", "wheel", "sdist"):
        name = filenames.get(key)
        if (
            not isinstance(name, str)
            or not name
            or name in (".", "..")
            or "/" in name
            or "\\" in name
            or Path(name).name != name
        ):
            raise ReleaseError("INVALID_MANIFEST", f"unsafe or missing filename for {key}")
        names.append(name)
    if len(set(names)) != len(names):
        raise ReleaseError("INVALID_MANIFEST", "manifest filenames must be distinct basenames")
    return manifest


def build_manifest(
    *,
    source_sha: str,
    version: str,
    artifacts: dict[str, str],
    filenames: dict[str, str],
    workflow_run_id: str | int,
    workflow_ref: str,
    release_commit_sha: str,
) -> dict:
    for key in ("npm_tarball_sha512", "wheel_sha256", "sdist_sha256"):
        if key not in artifacts or not artifacts[key]:
            raise ReleaseError("INVALID_MANIFEST", f"missing artifact hash {key}")
    manifest = {
        "schema_version": SCHEMA_VERSION,
        "source_sha": source_sha,
        "version": version,
        "artifacts": {
            "npm_tarball_sha512": artifacts["npm_tarball_sha512"],
            "npm_tarball_sha256": artifacts.get("npm_tarball_sha256", ""),
            "wheel_sha256": artifacts["wheel_sha256"],
            "sdist_sha256": artifacts["sdist_sha256"],
        },
        "filenames": {
            "npm_tarball": filenames["npm_tarball"],
            "wheel": filenames["wheel"],
            "sdist": filenames["sdist"],
        },
        "workflow_run_id": str(workflow_run_id),
        "workflow_ref": workflow_ref,
        "release_commit_sha": release_commit_sha,
    }
    validate_manifest(manifest)
    return manifest


def format_tag_message(manifest: dict) -> str:
    payload = canonical_json(manifest).decode("utf-8")
    return (
        f"Release v{manifest['version']} for source {manifest['source_sha']}\n\n"
        f"release-source-sha: {manifest['source_sha']}\n"
        f"release-version: {manifest['version']}\n"
        f"release-manifest-sha256: {manifest_sha256(manifest)}\n"
        f"{TAG_MARKER} {payload}\n"
    )


def parse_tag_message(message: str) -> dict | None:
    """Parse the release manifest embedded in an annotated tag message."""
    if not message:
        return None
    payload_line = None
    marker_lines = [line for line in message.splitlines() if line.startswith(TAG_MARKER)]
    if not marker_lines:
        if "release-source-sha:" in message:
            raise ReleaseError(
                "INVALID_TAG_MANIFEST", "tag has release source marker but no manifest"
            )
        return None
    if len(marker_lines) > 1:
        raise ReleaseError("INVALID_TAG_MANIFEST", "tag message contains multiple manifests")
    payload_line = marker_lines[0][len(TAG_MARKER) :].strip()
    try:
        manifest = json.loads(payload_line)
    except json.JSONDecodeError as exc:
        raise ReleaseError(
            "INVALID_TAG_MANIFEST", f"tag manifest is not valid JSON: {exc}"
        ) from exc
    if not isinstance(manifest, dict) or manifest.get("schema_version") != SCHEMA_VERSION:
        raise ReleaseError("INVALID_TAG_MANIFEST", "tag manifest schema_version is not 1")
    expected_digest = manifest_sha256(manifest)
    digest_lines = [
        line.split(":", 1)[1].strip()
        for line in message.splitlines()
        if line.startswith("release-manifest-sha256:")
    ]
    if not digest_lines or digest_lines[0] != expected_digest:
        raise ReleaseError("INVALID_TAG_MANIFEST", "tag manifest digest mismatch")
    source_lines = [
        line.split(":", 1)[1].strip()
        for line in message.splitlines()
        if line.startswith("release-source-sha:")
    ]
    if not source_lines or source_lines[0] != manifest.get("source_sha"):
        raise ReleaseError("INVALID_TAG_MANIFEST", "tag source SHA mismatch")
    validate_manifest(manifest)
    return manifest


@dataclass
class TagEntry:
    commit: str
    message: str


def _reservations(tags: dict[str, TagEntry], source_sha: str) -> list[tuple[str, dict, TagEntry]]:
    found: list[tuple[str, dict, TagEntry]] = []
    for version, entry in sorted(tags.items()):
        manifest = parse_tag_message(entry.message)
        if manifest is None:
            continue
        if manifest.get("version") != version:
            raise ReleaseError(
                "INVALID_TAG_MANIFEST",
                f"tag v{version} manifest declares version {manifest.get('version')!r}",
            )
        if manifest.get("source_sha") == source_sha:
            found.append((version, manifest, entry))
    return found


def next_unpublished_version(candidate: str, tags: dict[str, TagEntry], published: set[str]) -> str:
    current = candidate
    while True:
        current = bump_patch(current)
        if current not in tags and current not in published:
            return current


def plan_decision(
    *,
    source_sha: str,
    declared: str,
    tags: dict[str, TagEntry],
    published_versions: set[str],
) -> dict:
    """Resolve an existing reservation or choose the next version to build."""
    reservations = _reservations(tags, source_sha)
    if len(reservations) > 1:
        raise ReleaseError(
            "CONFLICTING_RESERVATIONS",
            f"{len(reservations)} tags claim source {source_sha}: "
            + ", ".join(f"v{version}" for version, _, _ in reservations),
        )
    if len(reservations) == 1:
        version, manifest, entry = reservations[0]
        return {
            "action": "reuse",
            "version": version,
            "manifest": manifest,
            "tag_commit": entry.commit,
        }

    v0 = parse_version(declared)
    published_parts = [parse_version(v) for v in published_versions if VERSION_RE.match(v)]
    highest_published = max(published_parts) if published_parts else None
    candidate = (
        format_version(v0)
        if highest_published is None or v0 > highest_published
        else (bump_patch(format_version(highest_published)))
    )
    while candidate in tags:
        entry = tags[candidate]
        manifest = parse_tag_message(entry.message)
        if manifest is not None and manifest.get("source_sha") == source_sha:
            return {
                "action": "reuse",
                "version": candidate,
                "manifest": manifest,
                "tag_commit": entry.commit,
            }
        candidate = next_unpublished_version(candidate, tags, published_versions)
    if candidate in published_versions:
        candidate = next_unpublished_version(candidate, tags, published_versions)
    return {"action": "build", "version": candidate}


def resolve_release(
    *,
    source_sha: str,
    declared: str,
    get_tags: Callable[[], dict[str, TagEntry]],
    get_published_versions: Callable[[], set[str]],
    build: Callable[[str], dict],
    reserve: Callable[[str, dict], bool],
    workflow_run_id: str | int,
    workflow_ref: str,
    max_attempts: int = 8,
) -> dict:
    """Source-first reservation loop. `reserve` must be atomic (tag push)."""
    for attempt in range(1, max_attempts + 1):
        tags = get_tags()
        published = get_published_versions()
        plan = plan_decision(
            source_sha=source_sha,
            declared=declared,
            tags=tags,
            published_versions=published,
        )
        if plan["action"] == "reuse":
            return {
                "action": "reuse",
                "version": plan["version"],
                "manifest": plan["manifest"],
                "tag_commit": plan["tag_commit"],
                "attempts": attempt,
            }
        version = plan["version"]
        built = build(version)
        manifest = build_manifest(
            source_sha=source_sha,
            version=version,
            artifacts=built["artifacts"],
            filenames=built["filenames"],
            workflow_run_id=workflow_run_id,
            workflow_ref=workflow_ref,
            release_commit_sha=built["release_commit_sha"],
        )
        if reserve(version, manifest):
            return {
                "action": "reserved",
                "version": version,
                "manifest": manifest,
                "tag_commit": built["release_commit_sha"],
                "attempts": attempt,
            }
    raise ReleaseError(
        "RESERVATION_RETRY_EXHAUSTED",
        f"could not reserve a version for {source_sha} after {max_attempts} attempts",
    )


def expected_asset_hashes(manifest: dict) -> dict[str, dict[str, str]]:
    validate_manifest(manifest)
    artifacts = manifest["artifacts"]
    filenames = manifest["filenames"]
    npm_sha256 = artifacts.get("npm_tarball_sha256") or ""
    manifest_bytes = canonical_json(manifest)
    return {
        filenames["npm_tarball"]: {
            "sha512": artifacts["npm_tarball_sha512"],
            **({"sha256": npm_sha256} if npm_sha256 else {}),
        },
        filenames["wheel"]: {"sha256": artifacts["wheel_sha256"]},
        filenames["sdist"]: {"sha256": artifacts["sdist_sha256"]},
        MANIFEST_ASSET_NAME: {"sha256": sha256_bytes(manifest_bytes)},
    }


def asset_matches(name: str, data: bytes, expected: dict[str, str]) -> bool:
    if "sha256" in expected and sha256_bytes(data) != expected["sha256"]:
        return False
    return not ("sha512" in expected and sha512_bytes(data) != expected["sha512"])


def verify_assets(manifest: dict, files: dict[str, bytes]) -> list[str]:
    problems: list[str] = []
    expected = expected_asset_hashes(manifest)
    for name, hashes in expected.items():
        if name not in files:
            problems.append(f"missing asset: {name}")
            continue
        if not asset_matches(name, files[name], hashes):
            problems.append(f"digest mismatch: {name}")
    return problems


def asset_status(manifest: dict, files: dict[str, bytes]) -> dict:
    """Classify manifest assets as ok, missing, or mismatched."""
    expected = expected_asset_hashes(manifest)
    status: dict[str, list[str]] = {"ok": [], "missing": [], "mismatched": []}
    for name, hashes in expected.items():
        if name not in files:
            status["missing"].append(name)
        elif asset_matches(name, files[name], hashes):
            status["ok"].append(name)
        else:
            status["mismatched"].append(name)
    return status


def ensure_durable_assets(
    manifest: dict,
    store: Any,
    *,
    built_files: dict[str, bytes] | None = None,
    rebuild_fn: Callable[[], dict[str, bytes]] | None = None,
) -> dict:
    """Create/reuse draft release, upload exact assets, and verify downloads."""
    tag = f"{TAG_PREFIX}{manifest['version']}"
    store.ensure_draft_release(tag)
    expected = expected_asset_hashes(manifest)
    existing = dict(store.list_assets(tag))
    missing: list[str] = []
    for name, hashes in expected.items():
        if name in existing:
            if not asset_matches(name, existing[name], hashes):
                raise ReleaseError(
                    "BLOCKED_ARTIFACT_RECOVERY",
                    f"stored release asset {name} does not match manifest",
                )
        else:
            missing.append(name)

    uploaded: list[str] = []
    if missing:
        available = dict(built_files or {})
        needs_rebuild = [
            name for name in missing if name != MANIFEST_ASSET_NAME and name not in available
        ]
        if needs_rebuild:
            if rebuild_fn is None:
                raise ReleaseError(
                    "BLOCKED_ARTIFACT_RECOVERY",
                    "assets missing and no rebuild source: " + ", ".join(needs_rebuild),
                )
            rebuilt = rebuild_fn()
            for name in needs_rebuild:
                if name not in rebuilt:
                    raise ReleaseError(
                        "BLOCKED_ARTIFACT_RECOVERY", f"rebuild did not produce {name}"
                    )
                available[name] = rebuilt[name]
        for name in missing:
            if name == MANIFEST_ASSET_NAME:
                data = canonical_json(manifest)
            else:
                if name not in available:
                    raise ReleaseError("BLOCKED_ARTIFACT_RECOVERY", f"no bytes for asset {name}")
                data = available[name]
            if not asset_matches(name, data, expected[name]):
                raise ReleaseError(
                    "BLOCKED_ARTIFACT_RECOVERY",
                    f"rebuilt asset {name} hash differs from the reservation manifest",
                )
            store.upload_asset(tag, name, data)
            uploaded.append(name)

    final = dict(store.list_assets(tag))
    problems = verify_assets(manifest, final)
    if problems:
        raise ReleaseError("BLOCKED_ARTIFACT_RECOVERY", "; ".join(problems))
    return {"tag": tag, "uploaded": uploaded, "verified": True, "asset_names": sorted(expected)}


def decide_npm(manifest: dict, probe: dict) -> str:
    if not probe.get("present"):
        return "PUBLISH"
    expected = sha512_hex_to_ssri(manifest["artifacts"]["npm_tarball_sha512"])
    if probe.get("integrity") != expected:
        return "COLLISION"
    return "SKIP_PRESENT"


def decide_pypi(manifest: dict, probe: dict) -> str:
    if not probe.get("present"):
        return "PUBLISH"
    present = set(probe.get("sha256") or [])
    expected = {
        manifest["artifacts"]["wheel_sha256"],
        manifest["artifacts"]["sdist_sha256"],
    }
    return "SKIP_PRESENT" if expected <= present else "COLLISION"


def reconcile_registry(
    *,
    registry: str,
    manifest: dict,
    probe_fn: Callable[[str], dict],
    publish_fn: Callable[[str], None],
) -> dict:
    version = manifest["version"]
    probe = probe_fn(version)
    decision = decide_npm(manifest, probe) if registry == "npm" else decide_pypi(manifest, probe)
    if decision == "COLLISION":
        return {"status": "COLLISION", "decision": "COLLISION"}
    if decision == "SKIP_PRESENT":
        return {"status": "SKIP_PRESENT", "decision": "SKIP_PRESENT"}
    try:
        publish_fn(version)
    except Exception as exc:  # registry failure is reported, retry reconciles the missing side
        return {"status": "FAILED", "decision": "PUBLISH", "error": f"{type(exc).__name__}: {exc}"}
    post_probe = probe_fn(version)
    post_decision = (
        decide_npm(manifest, post_probe) if registry == "npm" else decide_pypi(manifest, post_probe)
    )
    if post_decision != "SKIP_PRESENT":
        return {
            "status": "FAILED",
            "decision": "PUBLISH",
            "error": "post-publish verification did not match the manifest",
        }
    return {"status": "PUBLISHED", "decision": "PUBLISH"}


def reconcile_release(
    manifest: dict,
    *,
    npm_probe: Callable[[str], dict],
    npm_publish: Callable[[str], None],
    pypi_probe: Callable[[str], dict],
    pypi_publish: Callable[[str], None],
) -> dict:
    npm_result = reconcile_registry(
        registry="npm", manifest=manifest, probe_fn=npm_probe, publish_fn=npm_publish
    )
    if npm_result["status"] == "COLLISION":
        pypi_result = {"status": "NOT_ATTEMPTED", "decision": "NOT_ATTEMPTED"}
    else:
        pypi_result = reconcile_registry(
            registry="pypi", manifest=manifest, probe_fn=pypi_probe, publish_fn=pypi_publish
        )
    ok = {"PUBLISHED", "SKIP_PRESENT"}
    complete = npm_result["status"] in ok and pypi_result["status"] in ok
    if not complete:
        overall = "INCOMPLETE"
    elif npm_result["status"] == "SKIP_PRESENT" and pypi_result["status"] == "SKIP_PRESENT":
        overall = "NO_CHANGE"
    else:
        overall = "COMPLETE"
    return {
        "version": manifest["version"],
        "npm": npm_result,
        "pypi": pypi_result,
        "complete": complete,
        "overall": overall,
    }


def hash_artifacts(npm_tarball: Path, wheel: Path, sdist: Path) -> tuple[dict, dict]:
    return (
        {
            "npm_tarball_sha512": sha512_file(npm_tarball),
            "npm_tarball_sha256": sha256_file(npm_tarball),
            "wheel_sha256": sha256_file(wheel),
            "sdist_sha256": sha256_file(sdist),
        },
        {"npm_tarball": npm_tarball.name, "wheel": wheel.name, "sdist": sdist.name},
    )


def _load_tags(path: Path) -> dict[str, TagEntry]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    return {
        version: TagEntry(
            commit=str(entry.get("commit", "")), message=str(entry.get("message", ""))
        )
        for version, entry in raw.items()
    }


def parse_for_each_ref(output: str) -> dict[str, dict[str, str]]:
    """Parse NUL-safe git for-each-ref records without splitting multiline messages."""
    tags: dict[str, dict[str, str]] = {}
    for raw in (output or "").split("\x1e"):
        record = raw.lstrip("\n")
        if not record.strip():
            continue
        parts = record.split("\x1f")
        if len(parts) != 3:
            raise ReleaseError("INVALID_TAG_LIST", "git for-each-ref returned a malformed record")
        refname, commit, message = parts
        refname = refname.strip()
        if not refname.startswith("v"):
            continue
        version = refname[1:]
        if not VERSION_RE.match(version):
            continue
        tags[version] = {"commit": commit.strip(), "message": message}
    return tags


def _git_tag_list() -> dict[str, dict[str, str]]:
    result = subprocess.run(
        [
            "git",
            "for-each-ref",
            "--format=%(refname:short)%1f%(objectname)%1f%(contents)%1e",
            "refs/tags",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise ReleaseError(
            "GIT_TAG_LIST_FAILED", result.stderr.strip() or "git for-each-ref failed"
        )
    return parse_for_each_ref(result.stdout)


def _emit_error(exc: ReleaseError) -> int:
    print(json.dumps({"error": exc.code, "message": exc.message}, sort_keys=True), file=sys.stderr)
    return 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="AF-010 release reservation helpers.")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("declared-version").add_argument("--repo", type=Path, default=Path("."))

    manifest_p = sub.add_parser("manifest")
    manifest_p.add_argument("--source-sha", required=True)
    manifest_p.add_argument("--version", required=True)
    manifest_p.add_argument("--release-commit-sha", required=True)
    manifest_p.add_argument("--workflow-run-id", required=True)
    manifest_p.add_argument("--workflow-ref", required=True)
    manifest_p.add_argument("--npm-tarball", type=Path, required=True)
    manifest_p.add_argument("--wheel", type=Path, required=True)
    manifest_p.add_argument("--sdist", type=Path, required=True)
    manifest_p.add_argument("--out", type=Path, required=True)

    tag_p = sub.add_parser("tag-message")
    tag_p.add_argument("--manifest-file", type=Path, required=True)

    parse_p = sub.add_parser("parse-tag")
    parse_p.add_argument("--message-file", type=Path, required=True)

    plan_p = sub.add_parser("plan")
    plan_p.add_argument("--source-sha", required=True)
    plan_p.add_argument("--declared", required=True)
    plan_p.add_argument("--tags-file", type=Path, required=True)
    plan_p.add_argument("--published-file", type=Path, required=True)

    tags_p = sub.add_parser("tags-json")
    tags_p.add_argument("--out", type=Path, required=True)

    verify_p = sub.add_parser("verify-assets")
    verify_p.add_argument("--manifest-file", type=Path, required=True)
    verify_p.add_argument("--dir", type=Path, required=True)

    status_p = sub.add_parser("asset-status")
    status_p.add_argument("--manifest-file", type=Path, required=True)
    status_p.add_argument("--dir", type=Path, required=True)

    for name in ("npm-decision", "pypi-decision"):
        dec_p = sub.add_parser(name)
        dec_p.add_argument("--manifest-file", type=Path, required=True)
        dec_p.add_argument("--probe-file", type=Path, required=True)

    args = parser.parse_args(argv)
    try:
        if args.command == "declared-version":
            print(declared_version(args.repo))
            return 0
        if args.command == "manifest":
            artifacts, filenames = hash_artifacts(args.npm_tarball, args.wheel, args.sdist)
            document = build_manifest(
                source_sha=args.source_sha,
                version=args.version,
                artifacts=artifacts,
                filenames=filenames,
                workflow_run_id=args.workflow_run_id,
                workflow_ref=args.workflow_ref,
                release_commit_sha=args.release_commit_sha,
            )
            args.out.write_bytes(canonical_json(document))
            print(
                json.dumps({"manifest_sha256": manifest_sha256(document), "version": args.version})
            )
            return 0
        if args.command == "tag-message":
            manifest = json.loads(args.manifest_file.read_text(encoding="utf-8"))
            print(format_tag_message(manifest), end="")
            return 0
        if args.command == "parse-tag":
            manifest = parse_tag_message(args.message_file.read_text(encoding="utf-8"))
            if manifest is None:
                raise ReleaseError("INVALID_TAG_MANIFEST", "tag message has no release manifest")
            sys.stdout.buffer.write(canonical_json(manifest))
            return 0
        if args.command == "plan":
            tags = _load_tags(args.tags_file)
            published = set(json.loads(args.published_file.read_text(encoding="utf-8")))
            print(
                json.dumps(
                    plan_decision(
                        source_sha=args.source_sha,
                        declared=args.declared,
                        tags=tags,
                        published_versions=published,
                    ),
                    sort_keys=True,
                )
            )
            return 0
        if args.command == "tags-json":
            tags = _git_tag_list()
            args.out.write_bytes(
                (json.dumps(tags, ensure_ascii=True, sort_keys=True) + "\n").encode("utf-8")
            )
            return 0
        if args.command == "verify-assets":
            manifest = json.loads(args.manifest_file.read_text(encoding="utf-8"))
            expected = expected_asset_hashes(manifest)
            files = {
                name: (args.dir / name).read_bytes()
                for name in expected
                if (args.dir / name).is_file()
            }
            problems = verify_assets(manifest, files)
            print(json.dumps({"ok": not problems, "problems": problems}, sort_keys=True))
            return 0 if not problems else 1
        if args.command == "asset-status":
            manifest = json.loads(args.manifest_file.read_text(encoding="utf-8"))
            expected = expected_asset_hashes(manifest)
            files = {
                name: (args.dir / name).read_bytes()
                for name in expected
                if (args.dir / name).is_file()
            }
            status = asset_status(manifest, files)
            print(json.dumps(status, sort_keys=True))
            return 0 if not status["mismatched"] else 1
        if args.command in ("npm-decision", "pypi-decision"):
            manifest = json.loads(args.manifest_file.read_text(encoding="utf-8"))
            probe = json.loads(args.probe_file.read_text(encoding="utf-8"))
            decision = (
                decide_npm(manifest, probe)
                if args.command == "npm-decision"
                else decide_pypi(manifest, probe)
            )
            print(json.dumps({"decision": decision}, sort_keys=True))
            return 0 if decision != "COLLISION" else 1
    except ReleaseError as exc:
        return _emit_error(exc)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
