#!/usr/bin/env python3
"""Offline AF-000 baseline measurement for the skill corpus and runtime.

Measures, without any provider call or network access:

* environment identity (commit, version, OS, toolchains, dependencies, harness);
* every skill's frontmatter metadata and body token footprint;
* session-start context cost (skill metadata, compact/full index, bootstrap);
* MCP tool-schema token cost from the real ``agent_foundry.mcp_server.TOOLS``;
* current lexical routing results on the committed corpus;
* per-file results of the offline pytest suite (``--run-tests``).

Usage:
  python scripts/foundry-baseline.py                 # print summary, write JSON
  python scripts/foundry-baseline.py --run-tests     # include pytest results
  python scripts/foundry-baseline.py --check         # compare with committed JSON
  python scripts/foundry-baseline.py --json          # print JSON to stdout
  python scripts/foundry-baseline.py --out PATH      # override output path

Exit codes: 0 ok / match, 1 check mismatch or test failure (only with
``--fail-on-test-failure``), 2 usage/configuration error.
"""

from __future__ import annotations

import argparse
import importlib.metadata
import importlib.util
import json
import os
import platform
import re
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agent_foundry import catalog

DEFAULT_OUT = ROOT / "evals" / "baseline" / "af-000-baseline.json"
SKILLS_DIR = ROOT / "skills"
COMPACT_INDEX = ROOT / "hooks" / "skill-index.txt"
FULL_INDEX = ROOT / "hooks" / "skill-index-full.txt"
SESSION_START = ROOT / "hooks" / "session-start.sh"
AGENTS_FILE = ROOT / "AGENTS.md"
CLAUDEMD_FILE = ROOT / "CLAUDE.md"
ROUTE_EVAL = ROOT / "scripts" / "foundry-route-eval.py"
ROUTE_BASELINE = ROOT / "evals" / "routing" / "baseline.json"
SCHEMA_VERSION = 1
RUNTIME_DEPS = (
    "pydantic",
    "jsonschema",
    "click",
    "fastapi",
    "uvicorn",
    "httpx",
    "pyyaml",
    "python-frontmatter",
    "litellm",
    "tiktoken",
)
DEV_DEPS = ("pytest", "pytest-cov", "ruff", "mypy")
HARNESS_ENV_ALLOWLIST = (
    "CLAUDE_CODE_ENTRYPOINT",
    "CLAUDE_AGENT_SDK_VERSION",
    "ANTHROPIC_MODEL",
    "ANTHROPIC_DEFAULT_SONNET_MODEL",
    "CLAUDE_CODE_EFFORT_LEVEL",
    "AGENT_FOUNDRY_MODEL",
)
TOKEN_DEFINITIONS = {
    "name_tokens": "tokens of the skill name alone",
    "description_tokens": "tokens of the cleaned description alone",
    "session_metadata_tokens": "tokens of 'name newline description' as a host skill listing",
    "frontmatter_tokens": "tokens of the raw YAML frontmatter block including fences",
    "body_tokens": "tokens of the Markdown body after frontmatter (activation cost)",
    "activation_total_tokens": "session_metadata_tokens + body_tokens",
}
TEST_SUMMARY_KEYS = ("tests", "passed", "failed", "errors", "skipped")


def _safe_url(raw: str) -> str:
    """Drop any userinfo before recording a URL; never record credentials."""
    return re.sub(r"//[^/@]+@", "//", raw)


def _cmd(args: list[str], *, cwd: Path = ROOT, timeout: int = 30) -> str | None:
    try:
        proc = subprocess.run(
            args,
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0:
        return None
    return (proc.stdout or "").strip()


def _dependency_versions(names: tuple[str, ...]) -> dict[str, str]:
    out: dict[str, str] = {}
    for name in names:
        try:
            out[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            out[name] = "UNAVAILABLE"
    return out


def environment() -> dict[str, Any]:
    pkg = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))
    remote = _cmd(["git", "remote", "get-url", "origin"]) or "UNAVAILABLE"
    porcelain = _cmd(["git", "status", "--porcelain"]) or ""
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    match = re.search(r'^version\s*=\s*"([^"]+)"', pyproject, re.MULTILINE)
    harness_env = {
        key: (_safe_url(os.environ[key]) if key.endswith("_URL") else os.environ[key])
        for key in HARNESS_ENV_ALLOWLIST
        if key in os.environ and not re.search(r"KEY|TOKEN|SECRET|PASSWORD", key, re.I)
    }
    try:
        from agent_foundry.model_catalog import DEFAULT_MODEL
    except Exception:  # pragma: no cover - import failure is reported, not hidden
        DEFAULT_MODEL = "UNAVAILABLE"
    return {
        "generated_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "source_commit": _cmd(["git", "rev-parse", "HEAD"]) or "UNAVAILABLE",
        "source_commit_short": _cmd(["git", "rev-parse", "--short", "HEAD"]) or "UNAVAILABLE",
        "branch": _cmd(["git", "rev-parse", "--abbrev-ref", "HEAD"]) or "UNAVAILABLE",
        "working_tree": {"clean": not porcelain.strip()},
        "remote_slug": remote,
        "version": {
            "package_json": pkg.get("version", "UNAVAILABLE"),
            "pyproject": match.group(1) if match else "UNAVAILABLE",
        },
        "python": {
            "version": platform.python_version(),
            "implementation": platform.python_implementation(),
            "executable": Path(sys.executable).name,
        },
        "node": _cmd(["node", "--version"]) or "UNAVAILABLE",
        "npm": _cmd(["npm", "--version"]) or "UNAVAILABLE",
        "os": {
            "system": platform.system(),
            "release": platform.release(),
            "version": platform.version(),
            "machine": platform.machine(),
            "platform": sys.platform,
        },
        "dependencies": {
            "runtime": _dependency_versions(RUNTIME_DEPS),
            "dev": _dependency_versions(DEV_DEPS),
        },
        "harness": {
            "observed_env": harness_env,
            "agent_foundry_default_model": DEFAULT_MODEL,
        },
    }


class TokenCounter:
    """cl100k_base tokenizer when available, always alongside a byte estimate."""

    def __init__(self) -> None:
        self._encode = None
        self.details: dict[str, Any] = {
            "primary": "UNAVAILABLE",
            "label": "APPROXIMATE",
            "note": "Claude's tokenizer is not exposed to the host; cl100k_base is an approximation.",
        }
        try:
            import tiktoken

            encoding = tiktoken.get_encoding("cl100k_base")
            self._encode = encoding.encode
            self.details.update(
                {
                    "primary": "tiktoken:cl100k_base",
                    "tiktoken_version": getattr(tiktoken, "__version__", "UNAVAILABLE"),
                    "label": "APPROXIMATE",
                }
            )
        except Exception as exc:  # tokenizer is optional evidence, not a hard dependency
            self.details["unavailable_reason"] = f"{type(exc).__name__}: {exc}"

    def tokens(self, text: str) -> int | None:
        if self._encode is None:
            return None
        return len(self._encode(text))

    def byte_estimate(self, text: str) -> int:
        return (len(text.encode("utf-8")) + 3) // 4

    def measure(self, text: str) -> dict[str, int | None]:
        return {"tokens": self.tokens(text), "approx_byte_div4": self.byte_estimate(text)}


def _frontmatter_block(text: str) -> str:
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    match = re.match(r"\A---\n(.*?)\n---", normalized, re.DOTALL)
    return f"---\n{match.group(1)}\n---" if match else ""


def skill_inventory(counter: TokenCounter) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    for entry in catalog.iter_skills(SKILLS_DIR, repo_root=ROOT):
        text = entry.path.read_text(encoding="utf-8")
        fm = entry.frontmatter
        manifest = entry.manifest
        description = catalog.clean_description(fm.get("description"))
        body = entry.body
        session_metadata = f"{manifest['name']}\n{description}"
        declared = fm.get("trigger_patterns")
        declared_list = [str(item) for item in declared] if isinstance(declared, list) else []
        dependencies = fm.get("dependencies")
        dep_list = [str(item) for item in dependencies] if isinstance(dependencies, list) else []
        body_tokens = counter.tokens(body)
        meta_tokens = counter.tokens(session_metadata)
        rows.append(
            {
                "path": entry.path.relative_to(ROOT).as_posix(),
                "id": manifest["id"],
                "name": manifest["name"],
                "category": manifest["category"],
                "description": description,
                "description_chars": len(description),
                "trigger_clauses": len(catalog.trigger_clauses(description)),
                "declared_triggers": declared_list,
                "derived_triggers": list(manifest["trigger_patterns"]),
                "dependencies": dep_list,
                "body_lines": len(body.splitlines()),
                "body_chars": len(body),
                "body_bytes": len(body.encode("utf-8")),
                "name_tokens": counter.tokens(manifest["name"]),
                "description_tokens": counter.tokens(description),
                "session_metadata_tokens": meta_tokens,
                "frontmatter_tokens": counter.tokens(_frontmatter_block(text)),
                "body_tokens": body_tokens,
                "activation_total_tokens": (
                    meta_tokens + body_tokens
                    if meta_tokens is not None and body_tokens is not None
                    else None
                ),
                "approx_byte_div4": {
                    "session_metadata": counter.byte_estimate(session_metadata),
                    "body": counter.byte_estimate(body),
                },
            }
        )
    rows.sort(key=lambda row: row["id"])
    core = [row for row in rows if row["category"] == "core"]
    optional = [row for row in rows if row["category"] == "optional"]

    def _sum(key: str) -> int | None:
        values = [row[key] for row in rows]
        if any(value is None for value in values):
            return None
        return sum(values)  # type: ignore[arg-type]

    return {
        "count": len(rows),
        "core_count": len(core),
        "optional_count": len(optional),
        "skills": rows,
        "totals": {
            "session_metadata_tokens": _sum("session_metadata_tokens"),
            "description_tokens": _sum("description_tokens"),
            "frontmatter_tokens": _sum("frontmatter_tokens"),
            "body_tokens": _sum("body_tokens"),
            "activation_total_tokens": _sum("activation_total_tokens"),
            "approx_byte_div4_session_metadata": sum(
                row["approx_byte_div4"]["session_metadata"] for row in rows
            ),
            "approx_byte_div4_body": sum(row["approx_byte_div4"]["body"] for row in rows),
        },
        "with_declared_triggers": sorted(row["id"] for row in rows if row["declared_triggers"]),
        "with_dependencies": sorted(row["id"] for row in rows if row["dependencies"]),
        "without_single_trigger_clause": sorted(
            row["id"] for row in rows if row["trigger_clauses"] != 1
        ),
    }


def _bootstrap_text() -> str | None:
    if not SESSION_START.is_file():
        return None
    text = SESSION_START.read_text(encoding="utf-8")
    blocks = re.findall(r"cat <<'EOF'\n(.*?)\nEOF", text, re.DOTALL)
    if len(blocks) < 2:
        return None
    index = COMPACT_INDEX.read_text(encoding="utf-8") if COMPACT_INDEX.is_file() else ""
    return blocks[0] + "\n" + index + blocks[1] + "\n"


def session_context(counter: TokenCounter, inventory: dict[str, Any]) -> dict[str, Any]:
    compact = COMPACT_INDEX.read_text(encoding="utf-8") if COMPACT_INDEX.is_file() else None
    full = FULL_INDEX.read_text(encoding="utf-8") if FULL_INDEX.is_file() else None
    bootstrap = _bootstrap_text()
    agents = AGENTS_FILE.read_text(encoding="utf-8") if AGENTS_FILE.is_file() else None
    claudemd = CLAUDEMD_FILE.read_text(encoding="utf-8") if CLAUDEMD_FILE.is_file() else None
    return {
        "skill_count": inventory["count"],
        "skill_metadata_tokens": inventory["totals"]["session_metadata_tokens"],
        "skill_description_tokens": inventory["totals"]["description_tokens"],
        "compact_index": {
            "path": COMPACT_INDEX.relative_to(ROOT).as_posix(),
            "present": compact is not None,
            "lines": compact.count("\n") if compact is not None else None,
            **counter.measure(compact or ""),
        },
        "full_index": {
            "path": FULL_INDEX.relative_to(ROOT).as_posix(),
            "present": full is not None,
            "lines": full.count("\n") if full is not None else None,
            **counter.measure(full or ""),
        },
        "session_start_bootstrap": {
            "present": bootstrap is not None,
            "includes_compact_index": bootstrap is not None,
            **counter.measure(bootstrap or ""),
        },
        "agents_md": {
            "present": agents is not None,
            **counter.measure(agents or ""),
        },
        "claude_md": {
            "present": claudemd is not None,
            **counter.measure(claudemd or ""),
        },
        "note": (
            "SessionStart hook injects the bootstrap block plus compact index; Claude Code "
            "also lists every skill name and description in the Skill tool metadata."
        ),
    }


def mcp_schema(counter: TokenCounter) -> dict[str, Any]:
    try:
        from agent_foundry import mcp_server
    except Exception as exc:
        return {"status": "UNAVAILABLE", "reason": f"{type(exc).__name__}: {exc}"}
    tools = mcp_server.TOOLS
    payload = json.dumps(
        {"tools": tools}, separators=(",", ":"), ensure_ascii=False, sort_keys=True
    )
    per_tool = []
    for tool in tools:
        name = str(tool.get("name", ""))
        serialized = json.dumps(tool, separators=(",", ":"), ensure_ascii=False, sort_keys=True)
        per_tool.append(
            {
                "name": name,
                "prefixed_name": f"mcp__agent-foundry__{name}",
                **counter.measure(serialized),
            }
        )
    prefixed = " ".join(f"mcp__agent-foundry__{tool.get('name', '')}" for tool in tools)
    return {
        "status": "PRESENT",
        "server_name": "agent-foundry",
        "tools_count": len(tools),
        "tools_list_payload": {
            "bytes": len(payload.encode("utf-8")),
            **counter.measure(payload),
        },
        "tool_names_prefixed": {
            **counter.measure(prefixed),
            "names": [f"mcp__agent-foundry__{tool.get('name', '')}" for tool in tools],
        },
        "per_tool": per_tool,
        "note": (
            "Session-start MCP cost is the tools/list payload (inputSchema, outputSchema, "
            "annotations, descriptions) plus the exposed tool names; skill body resources are "
            "listed only when requested and are not counted here."
        ),
    }


def _load_route_eval():
    spec = importlib.util.spec_from_file_location("foundry_route_eval", ROUTE_EVAL)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {ROUTE_EVAL}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def routing(counter: TokenCounter) -> dict[str, Any]:
    module = _load_route_eval()
    index = module.build_index(SKILLS_DIR, strict=False)
    cases = module.load_prompts(module.DEFAULT_PROMPTS)
    errors, stats = module.validate_corpus(cases, index)
    stats["sha256"] = module.corpus_digest(module.DEFAULT_PROMPTS)
    cfg = module.PlannerConfig(semantic_enabled=False, rerank_enabled=False)
    result = module.evaluate(cases, index, cfg)
    baseline_status = "UNAVAILABLE"
    gate_failures: list[str] = []
    if ROUTE_BASELINE.is_file():
        try:
            baseline = json.loads(ROUTE_BASELINE.read_text(encoding="utf-8"))
            thresholds = module.load_thresholds(module.DEFAULT_THRESHOLDS)
            result["corpus"] = stats
            gate_failures = module.gate_check(result, baseline, thresholds)
            baseline_status = "PASS" if not gate_failures else "FAIL"
        except Exception as exc:
            baseline_status = f"UNAVAILABLE: {type(exc).__name__}: {exc}"
    return {
        "evaluator": "scripts/foundry-route-eval.py",
        "corpus": stats,
        "validation_errors": errors,
        "index_warnings": list(index.warnings),
        "indexed_skills": len(index.skills),
        "fallback_skill": "generic-reasoning",
        "config": result["config"],
        "metrics": result["metrics"],
        "per_skill": result["per_skill"],
        "confusions": result["confusions"],
        "failures": result["failures"],
        "hard_negative_hits": result["hard_negative_hits"],
        "committed_baseline_gate": {
            "status": baseline_status,
            "failures": gate_failures,
        },
        "token_note": (
            "False-activation token cost needs a routing decision model; this offline "
            "baseline records selection metrics only."
        ),
    }


def _file_for_case(case: ET.Element) -> str:
    file_attr = case.attrib.get("file")
    if file_attr:
        return file_attr.replace("\\", "/")
    classname = case.attrib.get("classname", "")
    parts = [part for part in classname.split(".") if part]
    if len(parts) >= 2:
        return f"tests/{parts[1]}.py"
    return "tests/unknown"


def run_tests(timeout: int) -> dict[str, Any]:
    if importlib.util.find_spec("pytest") is None:
        return {"status": "UNAVAILABLE", "reason": "pytest is not installed"}
    fd, xml_name = tempfile.mkstemp(prefix="af-baseline-", suffix=".xml")
    os.close(fd)
    xml_path = Path(xml_name)
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    started = time.perf_counter()
    try:
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "pytest",
                "tests",
                "-q",
                "-p",
                "no:cacheprovider",
                f"--junitxml={xml_path}",
            ],
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        duration = time.perf_counter() - started
        per_file: dict[str, dict[str, Any]] = {}
        if xml_path.is_file() and xml_path.stat().st_size > 0:
            tree = ET.parse(xml_path)
            for case in tree.iter("testcase"):
                path = _file_for_case(case)
                row = per_file.setdefault(
                    path,
                    {"tests": 0, "passed": 0, "failed": 0, "errors": 0, "skipped": 0},
                )
                row["tests"] += 1
                if case.find("failure") is not None:
                    row["failed"] += 1
                elif case.find("error") is not None:
                    row["errors"] += 1
                elif case.find("skipped") is not None:
                    row["skipped"] += 1
                else:
                    row["passed"] += 1
        totals = {key: sum(row[key] for row in per_file.values()) for key in TEST_SUMMARY_KEYS}
        tail = "\n".join((proc.stdout or "").strip().splitlines()[-8:])
        return {
            "status": "RAN",
            "command": "python -m pytest tests -q -p no:cacheprovider --junitxml=<tmp.xml>",
            "exit_code": proc.returncode,
            "duration_seconds": round(duration, 2),
            "totals": totals,
            "per_file": dict(sorted(per_file.items())),
            "tail": tail,
        }
    except subprocess.TimeoutExpired:
        return {"status": "TIMEOUT", "timeout_seconds": timeout}
    finally:
        xml_path.unlink(missing_ok=True)


def build(run_pytest: bool, test_timeout: int) -> dict[str, Any]:
    counter = TokenCounter()
    inventory = skill_inventory(counter)
    report: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "tool": "foundry-baseline",
        "task": "AF-000",
        "tokenizer": counter.details,
        "token_definitions": TOKEN_DEFINITIONS,
        "environment": environment(),
        "skills": inventory,
        "session_context": session_context(counter, inventory),
        "mcp_schema": mcp_schema(counter),
        "routing": routing(counter),
        "tests": run_tests(test_timeout) if run_pytest else {"status": "NOT_RUN"},
    }
    return report


def _comparable(report: dict[str, Any]) -> dict[str, Any]:
    # Volatile identity and test durations intentionally excluded.
    return {
        "tokenizer": {
            key: report.get("tokenizer", {}).get(key)
            for key in ("primary", "label", "tiktoken_version")
        },
        "skills": report.get("skills"),
        "session_context": report.get("session_context"),
        "mcp_schema": report.get("mcp_schema"),
        "routing": report.get("routing"),
    }


def check(current: dict[str, Any], baseline_path: Path) -> list[str]:
    if not baseline_path.is_file():
        return [f"baseline file not found: {baseline_path}"]
    try:
        expected = json.loads(baseline_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return [f"invalid baseline JSON: {exc}"]
    now = _comparable(current)
    old = _comparable(expected)
    problems: list[str] = []

    def walk(a: Any, b: Any, path: str) -> None:
        if isinstance(a, dict) and isinstance(b, dict):
            for key in sorted(set(a) | set(b)):
                if key not in a:
                    problems.append(f"{path}.{key}: missing in current run")
                elif key not in b:
                    problems.append(f"{path}.{key}: not in baseline")
                else:
                    walk(a[key], b[key], f"{path}.{key}")
        elif a != b:
            problems.append(f"{path}: baseline={b!r} current={a!r}")

    walk(now, old, "baseline")
    return problems


def summarize(report: dict[str, Any]) -> str:
    env = report["environment"]
    inv = report["skills"]
    ctx = report["session_context"]
    mcp = report["mcp_schema"]
    route = report["routing"]
    lines = [
        "AF-000 baseline (offline; no provider calls)",
        f"commit: {env['source_commit_short']}  branch: {env['branch']}  "
        f"version: {env['version']['package_json']}",
        f"remote: {env['remote_slug']}",
        f"python: {env['python']['version']}  node: {env['node']}  "
        f"os: {env['os']['system']} {env['os']['release']}",
        f"tokenizer: {report['tokenizer']['primary']} ({report['tokenizer']['label']})",
        f"skills: {inv['count']} ({inv['core_count']} core, {inv['optional_count']} optional)",
        f"session metadata tokens: {inv['totals']['session_metadata_tokens']}  "
        f"description-only: {inv['totals']['description_tokens']}",
        f"body tokens (all skills): {inv['totals']['body_tokens']}  "
        f"activation total: {inv['totals']['activation_total_tokens']}",
        f"compact index: {ctx['compact_index']['tokens']} tokens  "
        f"full index: {ctx['full_index']['tokens']} tokens  "
        f"bootstrap: {ctx['session_start_bootstrap']['tokens']} tokens",
    ]
    if mcp.get("status") == "PRESENT":
        lines.append(
            f"mcp tools: {mcp['tools_count']}  tools/list: "
            f"{mcp['tools_list_payload']['tokens']} tokens  "
            f"tool names: {mcp['tool_names_prefixed']['tokens']} tokens"
        )
    else:
        lines.append(f"mcp tools: {mcp.get('status')} ({mcp.get('reason', '')})")
    all_metrics = route["metrics"]["all"]
    lines.append(
        f"routing: top-1 {all_metrics['top1_rate']:.1%}  top-3 {all_metrics['top3_rate']:.1%}  "
        f"MRR {all_metrics['mrr']:.3f}  gate: {route['committed_baseline_gate']['status']}"
    )
    tests = report["tests"]
    if tests.get("status") == "RAN":
        totals = tests["totals"]
        lines.append(
            f"tests: {totals['passed']}/{totals['tests']} passed, {totals['failed']} failed, "
            f"{totals['errors']} errors, {totals['skipped']} skipped "
            f"(exit {tests['exit_code']}, {tests['duration_seconds']}s)"
        )
    else:
        lines.append(f"tests: {tests.get('status')}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Offline AF-000 baseline measurement.")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--baseline", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--run-tests", action="store_true", help="run non-live pytest")
    parser.add_argument("--test-timeout", type=int, default=900)
    parser.add_argument("--check", action="store_true", help="compare with committed baseline")
    parser.add_argument("--reason", default="", help="one-line reason recorded on baseline refresh")
    parser.add_argument("--fail-on-test-failure", action="store_true")
    parser.add_argument("--json", action="store_true", help="print JSON instead of summary")
    args = parser.parse_args(argv)

    report = build(args.run_tests, args.test_timeout)
    if args.reason:
        report["update_reason"] = args.reason
    if args.check:
        problems = check(report, args.baseline)
        if problems:
            print("BASELINE CHECK FAILED:")
            for problem in problems[:100]:
                print(f"  - {problem}")
            return 1
        print(f"baseline check passed: {args.baseline}")
        return 0

    args.out.parent.mkdir(parents=True, exist_ok=True)
    tmp = args.out.with_name(args.out.name + ".tmp")
    tmp.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    tmp.replace(args.out)
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print(summarize(report))
        shown = args.out.relative_to(ROOT).as_posix() if args.out.is_relative_to(ROOT) else args.out
        print(f"written: {shown}")
    if args.fail_on_test_failure and report["tests"].get("exit_code") not in (None, 0):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
