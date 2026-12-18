"""Offline distribution metadata validation and publish-boundary checks (S9-03)."""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import tomllib

from .packaging import PACKAGE_NAME, PLUGIN_MANIFESTS, REGISTRY_TYPES

REQUIRED_DOCS = (
    "docs/harness-compatibility.md",
    "docs/releasing.md",
    "CHANGELOG.md",
    "LICENSE",
)
REQUIRED_DOC_SECTIONS = {
    "docs/releasing.md": ("Migration and deprecation windows", "Troubleshooting"),
}
EXPECTED_MCP_NAME = "io.github.youcisla/agent-foundry"
EXPECTED_PYTHON_NAME = "agent-foundry-runtime"
EXPECTED_PLUGIN_NAME = "agent-foundry"


@dataclass(frozen=True)
class DistributionReport:
    ok: bool
    root: str
    versions: Mapping[str, str] = field(default_factory=dict)
    package_name: str = ""
    mcp_name: str = ""
    plugin_name: str = ""
    issues: tuple[dict[str, str], ...] = ()
    checked_files: tuple[str, ...] = ()
    mandatory_telemetry: bool = False
    network_used: bool = False
    published: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "root": self.root,
            "versions": dict(self.versions),
            "package_name": self.package_name,
            "mcp_name": self.mcp_name,
            "plugin_name": self.plugin_name,
            "issues": [dict(item) for item in self.issues],
            "checked_files": list(self.checked_files),
            "mandatory_telemetry": self.mandatory_telemetry,
            "network_used": self.network_used,
            "published": self.published,
        }


def _issue(code: str, path: str, message: str) -> dict[str, str]:
    return {"code": code, "path": path, "message": message}


def _looks_telemetry(key: str, value: Any) -> bool:
    key_lower = str(key).lower()
    value_lower = str(value).lower()
    if "telemetry" in key_lower or "analytics" in key_lower:
        return True
    actions = ("send", "upload", "post", "report", "track", "collect")
    return (
        ("telemetry" in value_lower or "analytics" in value_lower)
        and any(action in value_lower for action in actions)
        and "disabled" not in value_lower
    )


def validate_local_distribution(root: Path | str) -> DistributionReport:
    """Validate local manifests/docs/version consistency without network/publish."""
    base = Path(root)
    issues: list[dict[str, str]] = []
    versions: dict[str, str] = {}
    checked: list[str] = []

    package: dict[str, Any] = {}
    package_path = base / "package.json"
    if not package_path.is_file():
        issues.append(_issue("MISSING_FILE", "package.json", "package manifest missing"))
    else:
        checked.append("package.json")
        try:
            package = json.loads(package_path.read_text(encoding="utf-8"))
            if not isinstance(package, dict):
                raise ValueError("not an object")
        except (OSError, ValueError) as exc:
            issues.append(_issue("INVALID_JSON", "package.json", str(exc)))
            package = {}
    package_name = str(package.get("name") or "")
    if package and not package_name:
        issues.append(_issue("MISSING_FIELD", "package.json", "name is required"))
    elif package_name and package_name != PACKAGE_NAME:
        issues.append(
            _issue(
                "PACKAGE_ID_MISMATCH",
                "package.json",
                f"expected package name {PACKAGE_NAME}",
            )
        )
    if package:
        for key in ("version", "description", "license", "repository"):
            if not package.get(key):
                issues.append(_issue("MISSING_FIELD", "package.json", f"{key} is required"))
        if package.get("version"):
            versions["package.json"] = str(package["version"])
        if package.get("license") and package.get("license") != "MIT":
            issues.append(_issue("LICENSE_MISMATCH", "package.json", "license must be MIT"))
        raw_scripts = package.get("scripts")
        if raw_scripts is not None and not isinstance(raw_scripts, dict):
            issues.append(_issue("INVALID_FIELD", "package.json", "scripts must be a mapping"))
            if "telemetry" in json.dumps(raw_scripts).lower():
                issues.append(
                    _issue(
                        "MANDATORY_TELEMETRY",
                        "package.json",
                        "mandatory telemetry script present",
                    )
                )
            scripts: Mapping[str, Any] = {}
        else:
            scripts = raw_scripts if isinstance(raw_scripts, dict) else {}
        if any(_looks_telemetry(key, value) for key, value in scripts.items()):
            issues.append(
                _issue("MANDATORY_TELEMETRY", "package.json", "mandatory telemetry script present")
            )
        if (
            package.get("repository")
            and "youcisla" not in json.dumps(package["repository"]).lower()
        ):
            issues.append(
                _issue("REPOSITORY_MISMATCH", "package.json", "repository does not match identity")
            )

    pyproject_path = base / "pyproject.toml"
    py_name = ""
    if not pyproject_path.is_file():
        issues.append(_issue("MISSING_FILE", "pyproject.toml", "python package metadata missing"))
    else:
        checked.append("pyproject.toml")
        try:
            pyproject = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))
            project = pyproject.get("project", {}) if isinstance(pyproject, dict) else {}
            if not isinstance(project, Mapping):
                issues.append(_issue("INVALID_TOML", "pyproject.toml", "project must be a table"))
                project = {}
            py_name = str(project.get("name") or "")
            py_version = str(project.get("version") or "")
            if not py_name:
                issues.append(_issue("MISSING_FIELD", "pyproject.toml", "project.name required"))
            elif py_name != EXPECTED_PYTHON_NAME:
                issues.append(
                    _issue(
                        "PACKAGE_ID_MISMATCH",
                        "pyproject.toml",
                        f"expected project.name {EXPECTED_PYTHON_NAME}",
                    )
                )
            if not py_version:
                issues.append(_issue("MISSING_FIELD", "pyproject.toml", "project.version required"))
            else:
                versions["pyproject.toml"] = py_version
        except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
            issues.append(_issue("INVALID_TOML", "pyproject.toml", str(exc)))

    plugin_name = ""
    for relative in PLUGIN_MANIFESTS:
        plugin_path = base / relative
        if not plugin_path.is_file():
            if relative == "claude_code_plugin.json":
                issues.append(_issue("MISSING_FILE", relative, "plugin manifest missing"))
            continue
        checked.append(relative)
        try:
            plugin = json.loads(plugin_path.read_text(encoding="utf-8"))
            if not isinstance(plugin, dict):
                raise ValueError("not an object")
            current_plugin_name = str(plugin.get("name") or "")
            if not current_plugin_name:
                issues.append(_issue("MISSING_FIELD", relative, "name required"))
            elif current_plugin_name != EXPECTED_PLUGIN_NAME:
                issues.append(
                    _issue(
                        "PACKAGE_ID_MISMATCH",
                        relative,
                        f"expected plugin name {EXPECTED_PLUGIN_NAME}",
                    )
                )
            if relative == "claude_code_plugin.json":
                plugin_name = current_plugin_name
                commands = plugin.get("commands")
                if not isinstance(commands, (dict, list)) or not commands:
                    issues.append(_issue("MISSING_FIELD", relative, "commands required"))
            if not plugin.get("version"):
                issues.append(_issue("MISSING_FIELD", relative, "version required"))
            else:
                versions[relative] = str(plugin["version"])
            if not plugin.get("license"):
                issues.append(_issue("MISSING_FIELD", relative, "license required"))
            elif plugin.get("license") != "MIT":
                issues.append(_issue("LICENSE_MISMATCH", relative, "expected MIT"))
        except (OSError, ValueError) as exc:
            issues.append(_issue("INVALID_JSON", relative, str(exc)))

    server_path = base / "server.json"
    mcp_name = ""
    if not server_path.is_file():
        issues.append(_issue("MISSING_FILE", "server.json", "MCP registry manifest missing"))
    else:
        checked.append("server.json")
        try:
            server = json.loads(server_path.read_text(encoding="utf-8"))
            if not isinstance(server, dict):
                raise ValueError("not an object")
            mcp_name = str(server.get("name") or "")
            if not mcp_name:
                issues.append(_issue("MISSING_FIELD", "server.json", "name required"))
            elif mcp_name != EXPECTED_MCP_NAME:
                issues.append(
                    _issue(
                        "PACKAGE_ID_MISMATCH",
                        "server.json",
                        f"expected server name {EXPECTED_MCP_NAME}",
                    )
                )
            if not server.get("version"):
                issues.append(_issue("MISSING_FIELD", "server.json", "version required"))
            else:
                versions["server.json"] = str(server["version"])
            repository = server.get("repository")
            if not isinstance(repository, Mapping) or not repository.get("url"):
                issues.append(_issue("MISSING_FIELD", "server.json", "repository.url required"))
            packages = server.get("packages")
            if not isinstance(packages, list) or not packages:
                issues.append(_issue("MISSING_FIELD", "server.json", "packages required"))
            else:
                for index, entry in enumerate(packages):
                    prefix = f"server.json:packages[{index}]"
                    if not isinstance(entry, Mapping):
                        issues.append(
                            _issue("INVALID_FIELD", prefix, "package entry must be an object")
                        )
                        continue
                    version = entry.get("version")
                    if not version:
                        issues.append(_issue("MISSING_FIELD", prefix, "version required"))
                    else:
                        versions[prefix] = str(version)
                    identifier = entry.get("identifier")
                    if not isinstance(identifier, str) or not identifier.strip():
                        issues.append(_issue("MISSING_FIELD", prefix, "identifier required"))
                    registry_type = entry.get("registryType")
                    if registry_type not in REGISTRY_TYPES:
                        issues.append(_issue("INVALID_FIELD", prefix, "unsupported registryType"))
                    elif registry_type == "pypi" and py_name and identifier != py_name:
                        issues.append(
                            _issue(
                                "PACKAGE_ID_MISMATCH",
                                prefix,
                                f"expected pypi identifier {py_name}",
                            )
                        )
                    elif registry_type == "npm" and package_name and identifier != package_name:
                        issues.append(
                            _issue(
                                "PACKAGE_ID_MISMATCH",
                                prefix,
                                f"expected npm identifier {package_name}",
                            )
                        )
        except (OSError, ValueError) as exc:
            issues.append(_issue("INVALID_JSON", "server.json", str(exc)))

    if len(set(versions.values())) > 1:
        issues.append(
            _issue(
                "VERSION_MISMATCH",
                "manifests",
                "versions disagree: " + ", ".join(f"{k}={v}" for k, v in sorted(versions.items())),
            )
        )
    telemetry = package.get("telemetry") if isinstance(package, dict) else None
    mandatory_telemetry = bool(isinstance(telemetry, Mapping) and telemetry.get("required"))
    if mandatory_telemetry:
        issues.append(
            _issue("MANDATORY_TELEMETRY", "package.json", "required telemetry is not allowed")
        )

    for relative in REQUIRED_DOCS:
        path = base / relative
        if not path.is_file() or not path.read_text(encoding="utf-8", errors="replace").strip():
            issues.append(_issue("MISSING_DOC", relative, "required packaging/compatibility doc"))
        else:
            checked.append(relative)
            content = path.read_text(encoding="utf-8", errors="replace").lower()
            for section in REQUIRED_DOC_SECTIONS.get(relative, ()):
                if section.lower() not in content:
                    issues.append(
                        _issue(
                            "MISSING_DOC_SECTION",
                            relative,
                            f"required section missing: {section}",
                        )
                    )

    return DistributionReport(
        ok=not issues,
        root=str(base),
        versions=versions,
        package_name=package_name,
        mcp_name=mcp_name,
        plugin_name=plugin_name,
        issues=tuple(issues),
        checked_files=tuple(checked),
        mandatory_telemetry=mandatory_telemetry,
        network_used=False,
        published=False,
    )


def publish_preconditions(
    env: Mapping[str, str],
    *,
    explicit_authorization: bool = False,
    release_state_confirmed: bool = False,
    distribution_report_ok: bool = False,
) -> dict[str, Any]:
    """Registry/marketplace publication boundary; never publishes itself."""
    raw_enabled = env.get("RELEASE_ENABLED")
    enabled = isinstance(raw_enabled, str) and raw_enabled == "true"
    explicit = explicit_authorization is True
    confirmed = release_state_confirmed is True
    distribution_ok = distribution_report_ok is True
    allowed = bool(enabled and explicit and confirmed and distribution_ok)
    reasons: list[str] = []
    if not enabled:
        reasons.append("RELEASE_ENABLED_NOT_TRUE")
    if not explicit:
        reasons.append("EXPLICIT_AUTHORIZATION_REQUIRED")
    if not confirmed:
        reasons.append("RELEASE_STATE_NOT_CONFIRMED")
    if not distribution_ok:
        reasons.append("DISTRIBUTION_VALIDATION_REQUIRED")
    return {
        "allowed": allowed,
        "published": False,
        "network_used": False,
        "reasons": reasons,
        "note": "Publication requires explicit human authorization, release-state confirmation and valid local distribution metadata.",
    }
