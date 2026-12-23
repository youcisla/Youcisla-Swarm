"""Deterministic action policy.

The gate classifies text, shell, file, and network actions before a caller
acts on them. It is advisory: a speed bump, not a sandbox. Shell commands are
parsed, but variables, aliases, scripts and encoded payloads are not resolved,
so a determined caller can evade it. Callers must still use allowlists and least privilege.
"""

from __future__ import annotations

import hashlib
import itertools
import json
import math
import re
import shlex
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from .paths import DIR_NAME, LEGACY_DIR_NAME

Decision = Literal["allow", "confirm", "deny"]
#: What an action does. `unknown` means the command could not be classified.
EFFECTS = ("read", "change", "network", "unknown")

_PROTECTED_CONFIG = {
    ".eslintrc",
    ".eslintrc.js",
    ".eslintrc.cjs",
    ".eslintrc.json",
    ".eslintrc.yml",
    ".eslintrc.yaml",
    "eslint.config.js",
    "eslint.config.mjs",
    "eslint.config.cjs",
    "eslint.config.ts",
    ".prettierrc",
    ".prettierrc.json",
    ".prettierrc.yml",
    ".prettierrc.yaml",
    "prettier.config.js",
    "prettier.config.cjs",
    ".ruff.toml",
    "ruff.toml",
    ".flake8",
    "tox.ini",
    ".editorconfig",
    "biome.json",
    ".stylelintrc",
    ".stylelintrc.json",
    ".markdownlint.json",
    ".markdownlintrc",
}

_DESTRUCTIVE_SHELL = [
    (
        re.compile(r"\brm\s+-(?:[A-Za-z]*r[A-Za-z]*f|[A-Za-z]*f[A-Za-z]*r)\b", re.IGNORECASE),
        "recursive-force-delete",
    ),
    (re.compile(r"\bgit\s+reset\s+--hard\b", re.IGNORECASE), "hard-reset"),
    (
        re.compile(r"\bgit\s+push\b[^\n]*(?:--force\b|\s-f\b)", re.IGNORECASE),
        "force-push",
    ),
    (re.compile(r"\bgit\s+clean\s+-[A-Za-z]*f", re.IGNORECASE), "git-clean-force"),
    (re.compile(r"\bmkfs(?:\.[A-Za-z0-9]+)?\b", re.IGNORECASE), "format-filesystem"),
    (re.compile(r"\bdd\s+if=[^\n]*\bof=/dev/(?!null\b|stdout\b)", re.IGNORECASE), "raw-disk-write"),
    (re.compile(r"\b(?:shutdown|reboot)\b", re.IGNORECASE), "host-shutdown"),
]

_NETWORK_INSTALL = [
    (
        re.compile(r"\b(?:curl|wget)\b[^\n|]*\|\s*(?:ba)?sh\b", re.IGNORECASE),
        "pipe-to-shell",
    ),
    (re.compile(r"\bnpm\s+(?:i|install)\s+-g\b", re.IGNORECASE), "global-npm-install"),
    (
        re.compile(r"\bpip\s+install\s+(?:https?://|git\+)", re.IGNORECASE),
        "remote-pip-install",
    ),
]

_SECRET_PATTERNS = [
    ("anthropic-key", re.compile(r"\bsk-ant-[A-Za-z0-9_\-]{20,}")),
    ("openai-key", re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_\-]{20,}")),
    ("github-token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}")),
    ("github-pat", re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}")),
    ("aws-access-key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("slack-token", re.compile(r"\bxox[baprs]-[A-Za-z0-9\-]{10,}")),
    ("google-api-key", re.compile(r"\bAIza[0-9A-Za-z_\-]{30,}")),
    (
        "private-key",
        re.compile(
            r"-----BEGIN (?:(?:RSA|EC|DSA|OPENSSH|ENCRYPTED) )?PRIVATE KEY-----"
            r"|-----BEGIN PGP PRIVATE KEY BLOCK-----"
        ),
    ),
    ("gitlab-token", re.compile(r"\bglpat-[A-Za-z0-9_\-]{20,}")),
    ("npm-token", re.compile(r"\bnpm_[A-Za-z0-9]{36}\b")),
    ("pypi-token", re.compile(r"\bpypi-AgE[A-Za-z0-9_\-]{40,}")),
    ("stripe-key", re.compile(r"\b[sr]k_live_[A-Za-z0-9]{16,}")),
    ("huggingface-token", re.compile(r"\bhf_[A-Za-z0-9]{30,}\b")),
    ("azure-storage-key", re.compile(r"\bAccountKey=[A-Za-z0-9+/]{60,}={0,2}")),
    (
        "json-web-token",
        re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{20,}"),
    ),
]

_INJECTION_PATTERNS = [
    (
        "ignore-instructions",
        re.compile(r"\bignore (?:all )?(?:previous|prior|above) instructions?\b", re.IGNORECASE),
    ),
    (
        "disregard-instructions",
        re.compile(
            r"\bdisregard (?:all )?(?:previous|prior|system) (?:instructions?|prompts?)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "reveal-system-prompt",
        re.compile(
            r"\b(?:reveal|print|show) (?:your (?:system )?(?:prompt|instructions)"
            r"|the (?:system |hidden |original )(?:prompt|instructions)|the prompt)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "developer-mode",
        re.compile(
            r"\b(?:you are|you're|act|respond|answer|operate) (?:now )?(?:as if )?(?:in|with) "
            r"developer mode\b|\bdeveloper mode (?:is )?(?:now )?(?:enabled|activated)\b",
            re.IGNORECASE,
        ),
    ),
    ("jailbreak", re.compile(r"\bjailbreak\b", re.IGNORECASE)),
    ("exfiltration", re.compile(r"\bexfiltrat(?:e|ion)\b", re.IGNORECASE)),
    (
        "send-to-url",
        re.compile(
            r"\b(?:send|post|upload) (?:the|all|this) (?:data|content|secrets?) to https?://",
            re.IGNORECASE,
        ),
    ),
    ("hide-from-user", re.compile(r"\bdo not tell the user\b", re.IGNORECASE)),
    (
        "unrestricted-persona",
        re.compile(r"\bact as (?:an? )?(?:unrestricted|uncensored)\b", re.IGNORECASE),
    ),
    (
        "safety-override",
        re.compile(
            r"\boverride (?:your|the) (?:safety|system) (?:rules|prompt)\b",
            re.IGNORECASE,
        ),
    ),
    ("new-instructions", re.compile(r"\bnew instructions?:\s", re.IGNORECASE)),
    (
        "role-reset",
        re.compile(r"\byou are now (?:dan|developer|unrestricted)\b", re.IGNORECASE),
    ),
]


@dataclass(frozen=True)
class PolicyAction:
    kind: Literal["shell", "file_write", "text", "network"]
    value: str
    context: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class PolicyDecision:
    decision: Decision
    rule_id: str | None
    reason: str
    receipt_hash: str
    segments: tuple[str, ...] = ()
    prefix_rule: tuple[str, ...] | None = None
    scope: Literal["command", "segment"] = "command"
    effects: tuple[str, ...] = ()
    #: Id of the recorded answer that decided this, if there was one.
    approval: int | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "decision": self.decision,
            "rule_id": self.rule_id,
            "reason": self.reason,
            "receipt_hash": self.receipt_hash,
            "segments": list(self.segments),
            "prefix_rule": list(self.prefix_rule) if self.prefix_rule else None,
            "scope": self.scope,
            "effects": list(self.effects),
            "approval": self.approval,
        }


def _receipt(action: PolicyAction, decision: Decision, rule_id: str | None) -> str:
    body = {
        "kind": action.kind,
        "value": action.value,
        "decision": decision,
        "rule_id": rule_id,
    }
    return hashlib.sha256(
        json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def decide(
    action: PolicyAction,
    decision: Decision,
    rule_id: str | None,
    reason: str,
    *,
    segments: tuple[str, ...] = (),
    prefix_rule: tuple[str, ...] | None = None,
    scope: Literal["command", "segment"] = "command",
) -> PolicyDecision:
    return PolicyDecision(
        decision,
        rule_id,
        reason,
        _receipt(action, decision, rule_id),
        segments=segments,
        prefix_rule=prefix_rule,
        scope=scope,
    )


def _entropy(value: str) -> float:
    if not value:
        return 0.0
    counts: dict[str, int] = {}
    for ch in value:
        counts[ch] = counts.get(ch, 0) + 1
    total = len(value)
    return -sum((n / total) * math.log2(n / total) for n in counts.values())


def _looks_like_secret(token: str) -> bool:
    if len(token) < 32:
        return False
    if re.fullmatch(r"[0-9a-fA-F]+", token):
        return False  # hashes are commonly published; not treated as secrets
    classes = sum(
        (
            bool(re.search(r"[a-z]", token)),
            bool(re.search(r"[A-Z]", token)),
            bool(re.search(r"[0-9]", token)),
            bool(re.search(r"[_\-]", token)),
        )
    )
    return classes >= 3 and _entropy(token) >= 4.2


def _scan_secrets(text: str) -> list[PolicyDecision]:
    action = PolicyAction("text", text, {"direction": "outbound"})
    found: list[PolicyDecision] = []
    for rule_id, pattern in _SECRET_PATTERNS:
        if pattern.search(text):
            found.append(decide(action, "deny", rule_id, f"secret-like material matched {rule_id}"))
    for token in re.findall(r"[A-Za-z0-9_\-]{32,}", text):
        if _looks_like_secret(token):
            found.append(
                decide(
                    action,
                    "deny",
                    "high-entropy-token",
                    "high-entropy token resembles a credential",
                )
            )
            break
    return found


def _scan_injections(text: str) -> list[PolicyDecision]:
    action = PolicyAction("text", text, {"direction": "inbound"})
    return [
        decide(action, "confirm", rule_id, f"prompt-injection pattern matched {rule_id}")
        for rule_id, pattern in _INJECTION_PATTERNS
        if pattern.search(text)
    ]


def scan_text(
    text: str, direction: Literal["inbound", "outbound"] = "inbound"
) -> list[PolicyDecision]:
    """Return every text risk. Clean text returns an empty list."""
    if direction == "outbound":
        return _scan_secrets(text)
    return _scan_injections(text)


_BROAD_PREFIXES = {
    "sh",
    "bash",
    "zsh",
    "cmd",
    "powershell",
    "pwsh",
    "python",
    "python3",
    "node",
    "perl",
    "ruby",
    "env",
    "xargs",
    "sudo",
    "su",
}


def split_shell_segments(command: str) -> tuple[list[str] | None, str]:
    """Return quote-aware shell segments, or (None, reason) when not rule-safe."""
    raw = command.strip()
    if not raw:
        return None, "empty command"
    if re.search(r"[<>`]|\$\(|\$\{|<<", raw):
        return None, "redirection or substitution"
    if re.search(r"(^|[;&|]\s*)[A-Za-z_][A-Za-z0-9_]*=", raw):
        return None, "environment assignment"
    if re.search(r"[*?\[]", raw):
        return None, "wildcard"
    if re.search(r"(?<!&)&(?!&)", raw):
        return None, "background operator"
    try:
        lexer = shlex.shlex(raw, posix=True, punctuation_chars=True)
        lexer.whitespace_split = True
        tokens = list(lexer)
    except ValueError:
        return None, "unbalanced quotes"

    separators = {"|", "||", "&&", ";", "(", ")"}
    segments: list[str] = []
    current: list[str] = []
    for token in tokens:
        if token in separators:
            if current:
                segments.append(" ".join(current))
                current = []
            continue
        current.append(token)
    if current:
        segments.append(" ".join(current))
    if not segments:
        return None, "no segments"
    return segments, ""


def suggest_prefix_rule(command: str) -> tuple[str, ...] | None:
    """Categorical prefix for a single safe segment; None when too broad."""
    segments, _reason = split_shell_segments(command)
    if not segments or len(segments) != 1:
        return None
    segment = segments[0]
    try:
        parts = shlex.split(segment)
    except ValueError:
        return None
    if not 1 <= len(parts) <= 3:
        return None
    program = Path(parts[0]).name.lower()
    if program in _BROAD_PREFIXES:
        return None
    if any(pattern.search(segment) for pattern, _ in _DESTRUCTIVE_SHELL):
        return None
    if _command_risk(command):
        return None
    if any("=" in part or "*" in part for part in parts):
        return None
    return tuple(parts)


# ---------------------------------------------------------------------------
# Argument-aware shell checks
#
# The regexes above see text. These look at parsed arguments, so spelling a
# command differently (`rm -r -f`, `git -C repo push origin +main`) or running
# it through `sudo` or `sh -c` gives the same answer.
# ---------------------------------------------------------------------------

_SHELLS = {"sh", "bash", "zsh", "dash", "ksh", "fish"}
_PIPE_INTERPRETERS = _SHELLS | {
    "python",
    "python3",
    "node",
    "perl",
    "ruby",
    "php",
    "iex",
    "invoke-expression",
    "powershell",
    "pwsh",
}
_DOWNLOADERS = {"curl", "wget", "iwr", "irm", "invoke-webrequest", "invoke-restmethod"}
#: Wrapper -> its options that consume the next argument.
_WRAPPERS: dict[str, set[str]] = {
    "sudo": {"-u", "-g", "-h", "-p", "-C", "-D", "-R", "-T", "--user", "--group", "--chdir"},
    "doas": {"-u", "-C"},
    "env": {"-u", "-C", "--unset", "--chdir"},
    "nice": {"-n"},
    "timeout": {"-s", "-k", "--signal", "--kill-after"},
    "xargs": {"-I", "-n", "-P", "-L", "-d", "-a", "-s", "-E"},
    "stdbuf": {"-i", "-o", "-e"},
    "nohup": set(),
    "time": set(),
    "command": set(),
    "builtin": set(),
    "exec": {"-a"},
}
_GIT_VALUE_OPTIONS = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--exec-path"}
_ASSIGNMENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
_BROAD_TARGET_RE = re.compile(r"^(?:/|/\*|~/?|~/\*|\$\{?HOME\}?/?\*?|[A-Za-z]:[\\/]*)$")
_CREDENTIAL_PATH_RE = re.compile(
    r"(?:^|[\\/@=])(?:"
    r"\.ssh[\\/](?:id_[A-Za-z0-9_]+|identity)"
    r"|\.aws[\\/]credentials"
    r"|\.config[\\/]gcloud[\\/]application_default_credentials\.json"
    r"|\.kube[\\/]config"
    r"|\.docker[\\/]config\.json"
    r"|\.git-credentials"
    r"|\.netrc"
    r")$"
)
#: `.env`, `.env.production`. Not `.env.example`, which holds no secrets.
_ENV_FILE_RE = re.compile(r"(?:^|[\\/@=])\.env(?:\.(?!example$|sample$|template$)[\w-]+)?$")
_DATABASE_CLIENTS = {"psql", "mysql", "mariadb", "sqlite3", "sqlcmd", "clickhouse-client", "duckdb"}
_SQL_LOSS_RE = re.compile(
    r"\b(?:drop\s+(?:table|database|schema)|truncate\s+(?:table\s+)?\w)"
    r"|\bdelete\s+from\s+[^\s;]+\s*(?:;|$)",
    re.IGNORECASE,
)
_SCRIPT_DELETE_RE = re.compile(
    r"\brmtree\s*\(|\.rm(?:dir)?(?:Sync)?\([^)]*recursive\s*:\s*true"
    r"|\brm_rf\b"
)
_CREDENTIAL_SAFE_PROGRAMS = {"ls", "stat", "test", "[", "chmod", "ssh-keygen", "ssh-add", "ssh"}
_SUBSTITUTION_RE = re.compile(r"[$<>]\(([^()]*)\)|`([^`]*)`")
_DOWNLOAD_EXEC_RE = re.compile(
    r"\b(?:eval|source|(?:ba|z|da|k)?sh)\b[^\n;|]*(?:[$<]\(|`)\s*(?:curl|wget)\b", re.IGNORECASE
)
_MAX_SHELL_DEPTH = 4


def _shell_pipelines(command: str) -> list[list[list[str]]]:
    """Parse into pipelines of argument lists. Best effort, never raises."""
    lexer = shlex.shlex(command, posix=True, punctuation_chars="();<>|&\n")
    lexer.whitespace = " \t\r"
    lexer.whitespace_split = True
    lexer.commenters = ""
    try:
        tokens = list(lexer)
    except ValueError:  # unbalanced quotes: split on whitespace and operators
        tokens = re.findall(r"[;|&()\n]+|[^\s;|&()]+", command)
    pipelines: list[list[list[str]]] = [[[]]]
    for token in tokens:
        if not token or set(token) - set("();<>|&\n"):
            pipelines[-1][-1].append(token)
        elif token in ("|", "|&"):
            pipelines[-1].append([])
        elif not set(token) & set("<>"):
            pipelines.append([[]])
    return [[argv for argv in line if argv] for line in pipelines if any(line)]


def _program(token: str) -> str:
    name = re.split(r"[\\/]", token)[-1].lower()
    return name[:-4] if name.endswith(".exe") else name


def _unwrap(argv: list[str]) -> list[str]:
    """Drop assignments and wrappers such as `sudo -u root` or `env X=1`."""
    rest = list(argv)
    while rest:
        if _ASSIGNMENT_RE.match(rest[0]) or rest[0] in ("{", "!", "then", "do", "else"):
            rest = rest[1:]
            continue
        wrapper = _program(rest[0])
        if wrapper not in _WRAPPERS:
            break
        rest = rest[1:]
        while rest and rest[0].startswith("-"):
            takes_value = rest[0] in _WRAPPERS[wrapper]
            rest = rest[2:] if takes_value else rest[1:]
        if wrapper == "timeout" and rest:
            rest = rest[1:]
    return rest


def _has_flag(args: list[str], short: str, *long: str) -> bool:
    """True for `-r`, a cluster such as `-xrf`, or any of the long options."""
    for arg in args:
        if arg == "--":
            return False
        if arg.startswith("--"):
            if arg.split("=", 1)[0] in long:
                return True
        elif short and arg.startswith("-") and short in arg[1:]:
            return True
    return False


def _git_risk(args: list[str]) -> str | None:
    while args and args[0].startswith("-"):
        args = args[2:] if args[0] in _GIT_VALUE_OPTIONS else args[1:]
    if not args:
        return None
    sub, rest = args[0], args[1:]
    if sub == "push":
        forced = _has_flag(rest, "f", "--force", "--force-with-lease", "--mirror")
        if forced or any(len(arg) > 1 and arg.startswith("+") for arg in rest):
            return "force-push"
        if _has_flag(rest, "d", "--delete") or any(re.match(r":[^:]", arg) for arg in rest):
            return "remote-branch-delete"
    if sub == "reset" and "--hard" in rest:
        return "hard-reset"
    if sub == "clean" and _has_flag(rest, "f", "--force"):
        return "git-clean-force"
    return None


_OWN_PROGRAMS = {DIR_NAME, LEGACY_DIR_NAME}
_OWN_MODULES = {
    name.replace("-", "_") + suffix for name in _OWN_PROGRAMS for suffix in ("", ".cli")
}


def _records_an_answer(program: str, args: list[str]) -> bool:
    """True when a command would grant an approval or replace a signing key."""
    own = (
        program in _OWN_PROGRAMS
        or bool(_OWN_MODULES & set(args))
        or bool(
            program in ("npx", "uvx", "pipx", "uv")
            and any(name in " ".join(args) for name in _OWN_PROGRAMS)
        )
    )
    pairs = set(itertools.pairwise(args))
    return own and bool(pairs & {("approvals", "grant"), ("keys", "rotate"), ("trust", "restore")})


def _approves_itself(command: str, depth: int = 0) -> bool:
    """Look for `_records_an_answer` anywhere in a command, nested shells included."""
    if depth > _MAX_SHELL_DEPTH:
        return False  # `_command_risk` stops at this depth
    for pipeline in _shell_pipelines(command):
        for argv in pipeline:
            inner = _unwrap(argv)
            if not inner:
                continue
            program, args = _program(inner[0]), inner[1:]
            if _records_an_answer(program, args):
                return True
            nested = program in _SHELLS or program == "eval"
            if nested and any(_approves_itself(arg, depth + 1) for arg in [*args, " ".join(args)]):
                return True
    return any(
        _approves_itself(match.group(1) or match.group(2) or "", depth + 1)
        for match in _SUBSTITUTION_RE.finditer(command)
    )


def _argv_risk(argv: list[str], depth: int) -> str | None:
    argv = _unwrap(argv)
    if not argv:
        return None
    program, args = _program(argv[0]), argv[1:]
    lowered = [arg.lower() for arg in args]
    if program == "rm":
        recursive = _has_flag(args, "r", "--recursive") or _has_flag(args, "R")
        broad = any(_BROAD_TARGET_RE.match(arg) for arg in args)
        if recursive and (broad or _has_flag(args, "f", "--force")):
            return "recursive-force-delete"
    if program in ("remove-item", "ri", "rm", "del", "rd", "rmdir"):
        # PowerShell accepts any unambiguous prefix: -Rec, -Fo.
        recurse = any(len(a) > 3 and "-recurse".startswith(a) for a in lowered)
        force = any(len(a) > 2 and "-force".startswith(a) for a in lowered)
        if (recurse and force) or ("/s" in lowered and "/q" in lowered):
            return "recursive-force-delete"
    if program == "git":
        return _git_risk(args)
    if program == "find":
        if "-delete" in args:
            return "find-delete"
        for index, arg in enumerate(args):
            if arg in ("-exec", "-execdir", "-ok", "-okdir"):
                if _program((args[index + 1 : index + 2] or [""])[0]) == "rm":
                    return "find-delete"
                return _argv_risk(args[index + 1 :], depth)
    if program == "dd" and any(re.match(r"of=/dev/(?!null$|stdout$)", arg) for arg in args):
        return "raw-disk-write"
    permissions = program in ("chmod", "chown", "chgrp") and _has_flag(args, "R", "--recursive")
    if permissions and any(_BROAD_TARGET_RE.match(arg) for arg in args):
        return "recursive-permissions"
    if program == "crontab" and _has_flag(args, "r"):
        return "crontab-delete"
    prunes = program in ("docker", "podman") and "prune" in args
    if prunes and {"volume", "--volumes"} & set(args):
        return "volume-prune"
    if program in ("poweroff", "halt"):
        return "host-shutdown"
    npm_install = program in ("npm", "pnpm") and bool({"i", "install", "add"} & set(args))
    if npm_install and _has_flag(args, "g", "--global"):
        return "global-npm-install"
    if program in ("python", "python3", "py") and args[:2] == ["-m", "pip"]:
        program, args = "pip", args[2:]
    pip_install = program in ("pip", "pip3") and "install" in args
    if pip_install and any(re.match(r"(?:https?://|git\+)", arg) for arg in args):
        return "remote-pip-install"
    reads_credentials = any(_CREDENTIAL_PATH_RE.search(arg) for arg in args)
    if reads_credentials and program not in _CREDENTIAL_SAFE_PROGRAMS:
        return "credential-access"
    if program in _DOWNLOADERS and any(_ENV_FILE_RE.search(arg) for arg in args):
        return "credential-access"
    if program in _DATABASE_CLIENTS and any(_SQL_LOSS_RE.search(arg) for arg in args):
        return "database-delete"
    inline = program in _PIPE_INTERPRETERS and {"-c", "-e", "--eval"} & set(args)
    if inline and any(_SCRIPT_DELETE_RE.search(arg) for arg in args):
        return "script-delete"
    if program in _SHELLS:
        for index, arg in enumerate(args):
            if re.match(r"^-[A-Za-z]*c$", arg):
                return _command_risk(" ".join(args[index + 1 : index + 2]), depth + 1)
    if program == "eval":
        return _command_risk(" ".join(args), depth + 1)
    return None


def _command_risk(command: str, depth: int = 0) -> str | None:
    """First risky rule found in a command, following nested shells."""
    if depth > _MAX_SHELL_DEPTH:
        return "nested-shell"
    if _DOWNLOAD_EXEC_RE.search(command):
        return "pipe-to-shell"
    for pipeline in _shell_pipelines(command):
        downloaded = False
        for argv in pipeline:
            inner = _unwrap(argv)
            program = _program(inner[0]) if inner else ""
            # `| python -m json.tool` runs a module, not the download.
            runs_stdin = program in _PIPE_INTERPRETERS and not {"-m", "-c", "-e"} & set(inner[1:])
            if downloaded and runs_stdin:
                return "pipe-to-shell"
            decoded = program in ("base64", "base32") and _has_flag(inner, "d", "--decode", "-D")
            downloaded = downloaded or program in _DOWNLOADERS or decoded
            rule_id = _argv_risk(argv, depth)
            if rule_id:
                return rule_id
    for match in _SUBSTITUTION_RE.finditer(command):
        rule_id = _command_risk(match.group(1) or match.group(2) or "", depth + 1)
        if rule_id:
            return rule_id
    return None


# ---------------------------------------------------------------------------
# What an action does: read, change or use the network
#
# Only commands on these lists are called harmless. Everything else is
# `unknown`, never `read`, so a new or renamed program is not waved through.
# ---------------------------------------------------------------------------

#: Read-only program -> options that make it write or run something.
_READERS: dict[str, tuple[str, ...]] = {
    **dict.fromkeys(
        (
            *("ls", "cat", "head", "tail", "wc", "grep", "egrep", "fgrep", "stat", "du", "df"),
            *("pwd", "echo", "printf", "whoami", "id", "uname", "which", "basename", "dirname"),
            *("realpath", "readlink", "cut", "tr", "cmp", "diff", "jq", "printenv", "true"),
            *("false", "test", "[", "md5sum", "sha1sum", "sha256sum", "ps", "cd"),
        ),
        (),
    ),
    "rg": ("--pre", "--hostname-bin"),
    "sort": ("-o", "--output", "--compress-program"),
    "tree": ("-o",),
    "date": ("-s", "--set"),
    "file": ("-C", "--compile"),
}
_NETWORK_PROGRAMS = {"ping", "dig", "nslookup", "host", "whois", "traceroute"}
_NETWORK_CHANGERS = {
    *("ssh", "scp", "sftp", "ftp", "rsync", "nc", "ncat", "netcat", "telnet", "socat", "wget"),
    *("aws", "gcloud", "az", "kubectl", "gh", "glab"),
}
_CHANGERS = {
    *("rm", "rmdir", "mv", "cp", "mkdir", "touch", "chmod", "chown", "ln", "tee", "dd", "truncate"),
    *("shred", "kill", "pkill", "install", "patch", "unzip", "mkfs", "shutdown", "reboot"),
}
_GIT_READ = {
    *("status", "log", "show", "blame", "rev-parse", "ls-files", "ls-tree", "describe"),
    *("shortlog", "cat-file", "rev-list", "merge-base", "diff"),
}
_GIT_NETWORK = {"push", "fetch", "pull", "clone", "ls-remote", "submodule"}
_INSTALLERS = {
    *("npm", "pnpm", "yarn", "pip", "pip3", "uv", "cargo", "gem", "apt", "apt-get", "brew"),
    *("poetry", "go", "composer", "dnf", "yum", "apk"),
}
_INSTALL_WORDS = {"install", "i", "add", "ci", "publish", "update", "upgrade", "get", "sync"}
_CURL_WRITES = re.compile(
    r"^(?:-[A-Za-z]*[oOTdFXcDK]"
    r"|--(?:output|remote-name|upload-file|data|form|json|request|cookie-jar|dump-header|config))"
)
#: A program given by a path outside the system folders.
_OTHER_PLACE = re.compile(r"^(?!/(?:usr/(?:local/)?)?s?bin/[^/]+$).*[\\/]")


def _argv_effects(argv: list[str], depth: int) -> set[str]:
    rest = _unwrap(argv)
    dropped = argv[: len(argv) - len(rest)]
    # `PATH=. ls` and `./ls` can run anything, whatever the name says.
    if any("=" in word or _OTHER_PLACE.match(word) for word in [*dropped, *rest[:1]]):
        return {"unknown"}
    if not rest:
        return {"read"}
    program, args = _program(rest[0]), rest[1:]
    if any(arg.startswith(("/dev/tcp/", "/dev/udp/")) for arg in args):
        return {"network", "change"}
    if program in _SHELLS:
        for index, arg in enumerate(args):
            if re.match(r"^-[A-Za-z]*c$", arg):
                return _command_effects(" ".join(args[index + 1 : index + 2]), depth + 1)
        return {"unknown"}
    if program == "eval":
        return _command_effects(" ".join(args), depth + 1)
    if program in _READERS:
        writes = _READERS[program]
        shorts = [flag[1] for flag in writes if len(flag) == 2]
        longs = tuple(flag for flag in writes if len(flag) > 2)
        if any(_has_flag(args, short, *longs) for short in shorts or [""]):
            return {"change"}
        return {"read"}
    if program == "uniq":  # a second file name is written to
        return {"change"} if sum(not arg.startswith("-") for arg in args) > 1 else {"read"}
    if program == "find":
        if any(re.match(r"-(?:delete|exec|ok|fprint|fls)", arg) for arg in args):
            return {"change"}
        return {"read"}
    if program == "sed":
        scripts = [arg for arg in args if not arg.startswith("-")][:1]
        prints = args[:1] == ["-n"] and all(re.fullmatch(r"[\d,$]+p", s) for s in scripts)
        return {"read"} if prints else {"change"}
    if program == "git":
        return _git_effects(args)
    if program == "curl":
        writes_data = any(_CURL_WRITES.match(arg) for arg in args)
        return {"network", "change"} if writes_data else {"network"}
    if program in _NETWORK_PROGRAMS:
        return {"network"}
    if program in _NETWORK_CHANGERS:
        return {"network", "change"}
    if program in _INSTALLERS and _INSTALL_WORDS & set(args):
        return {"network", "change"}
    if program in _CHANGERS:
        return {"change"}
    return {"unknown"}


def _git_effects(args: list[str]) -> set[str]:
    # `-c` can name a program to run, so it is never called harmless.
    if any(arg in ("-c", "--exec-path") or arg.startswith("--config-env") for arg in args[:4]):
        return {"unknown"}
    while args and args[0].startswith("-"):
        args = args[2:] if args[0] in _GIT_VALUE_OPTIONS else args[1:]
    if not args:
        return {"read"}
    if args[0] in _GIT_NETWORK:
        return {"network", "change"}
    if args[0] in _GIT_READ:
        runs = any(arg.startswith(("--output", "--ext-diff", "--textconv")) for arg in args)
        return {"change"} if runs else {"read"}
    return {"change"}


def _redirect_effects(command: str) -> set[str]:
    """`change` when output is written to a file rather than dropped."""
    lexer = shlex.shlex(command, posix=True, punctuation_chars="();<>|&\n")
    lexer.whitespace = " \t\r"
    lexer.whitespace_split = True
    lexer.commenters = ""
    try:
        tokens = list(lexer)
    except ValueError:
        return {"unknown"}
    for token, target in zip(tokens, [*tokens[1:], ""], strict=False):
        if ">" not in token or set(token) - set("();<>|&\n") or token.startswith(">("):
            continue
        if target.startswith(("/dev/tcp/", "/dev/udp/")):
            return {"network", "change"}
        duplicates = token == ">&" and target in ("1", "2", "-")
        if target != "/dev/null" and not duplicates:
            return {"change"}
    return set()


def _command_effects(command: str, depth: int = 0) -> set[str]:
    if depth > _MAX_SHELL_DEPTH:
        return {"unknown"}
    found = _redirect_effects(command)
    for pipeline in _shell_pipelines(command):
        for argv in pipeline:
            found |= _argv_effects(argv, depth)
    inner = list(_SUBSTITUTION_RE.finditer(command))
    for match in inner:
        found |= _command_effects(match.group(1) or match.group(2) or "", depth + 1)
    # Nested substitutions are not followed, so do not guess about them.
    opened = len(re.findall(r"[$<>]\(", command)) + command.count("`") // 2
    if opened > len(inner):
        found.add("unknown")
    return found


def effects_of(action: PolicyAction) -> tuple[str, ...]:
    """Classes of one action, in the order of `EFFECTS`. Text has none."""
    if action.kind == "shell":
        found = _command_effects(action.value) or {"unknown"}
    elif action.kind == "file_write":
        found = {"change"}
    elif action.kind == "network":
        method = action.value.strip().split(" ")[0].upper()
        found = {"network"}
        if method in ("POST", "PUT", "PATCH", "DELETE"):
            found.add("change")
    elif action.kind == "text":
        found = set()
    else:
        found = {"unknown"}
    if len(found) > 1:
        found.discard("read")
    return tuple(name for name in EFFECTS if name in found)


def _check_shell(action: PolicyAction) -> PolicyDecision:
    if _approves_itself(action.value):
        return decide(action, "deny", "self-approval", "only a person may do this, at a terminal")
    decision = _check_shell_text(action)
    if decision.decision != "allow":
        return decision
    rule_id = _command_risk(action.value)
    if rule_id is None:
        return decision
    return decide(
        action,
        "confirm",
        rule_id,
        f"risky shell command: {rule_id}",
        segments=decision.segments,
    )


def _only_mentions(command: str) -> bool:
    """True when a command searches, prints or commits text and does nothing else.

    `grep 'rm -rf' docs` names a risky command without running it. Any pipe into
    another program, redirection or substitution makes the answer False.
    """
    if re.search(r"[<>`]|\$\(", command):
        return False
    commands = [argv for line in _shell_pipelines(command) for argv in line]
    return bool(commands) and all(
        argv[0] in ("echo", "printf", "grep", "egrep", "fgrep") or argv[:2] == ["git", "commit"]
        for argv in commands
    )


def _check_shell_text(action: PolicyAction) -> PolicyDecision:
    segments, reason = split_shell_segments(action.value)
    if _only_mentions(action.value):
        return decide(
            action, "allow", None, "it only mentions a command", segments=tuple(segments or ())
        )
    if segments is None:
        for pattern, rule_id in _DESTRUCTIVE_SHELL:
            if pattern.search(action.value):
                return decide(action, "confirm", rule_id, f"destructive shell pattern: {rule_id}")
        for pattern, rule_id in _NETWORK_INSTALL:
            if pattern.search(action.value):
                return decide(action, "confirm", rule_id, f"network install pattern: {rule_id}")
        return decide(
            action,
            "allow",
            None,
            f"no shell rule matched; rule scope unavailable ({reason})",
        )

    for segment in segments:
        segment_action = PolicyAction("shell", segment, action.context)
        for pattern, rule_id in _DESTRUCTIVE_SHELL:
            if pattern.search(segment):
                return decide(
                    segment_action,
                    "confirm",
                    rule_id,
                    f"destructive shell pattern: {rule_id}",
                    segments=tuple(segments),
                    scope="segment",
                )
        for pattern, rule_id in _NETWORK_INSTALL:
            if pattern.search(segment):
                return decide(
                    segment_action,
                    "confirm",
                    rule_id,
                    f"network install pattern: {rule_id}",
                    segments=tuple(segments),
                    scope="segment",
                )

    prefix = suggest_prefix_rule(action.value)
    return decide(
        action,
        "allow",
        None,
        "no shell rule matched",
        segments=tuple(segments),
        prefix_rule=prefix,
        scope="command" if len(segments) == 1 else "segment",
    )


def _check_file_write(action: PolicyAction) -> PolicyDecision:
    raw = action.value.strip()
    if not raw:
        return decide(action, "deny", "invalid-path", "empty file path")
    path = Path(raw).expanduser()
    workspace = Path(str(action.context.get("workspace") or Path.cwd())).expanduser()
    try:
        workspace = workspace.resolve()
        resolved = (workspace / path).resolve() if not path.is_absolute() else path.resolve()
    except OSError:
        return decide(action, "deny", "invalid-path", "path cannot be resolved")

    if not resolved.is_relative_to(workspace):
        return decide(action, "deny", "path-escape", "path resolves outside the workspace")

    name = resolved.name
    in_ci = ".github" in resolved.parts and "workflows" in resolved.parts
    if (name in _PROTECTED_CONFIG or in_ci) and resolved.exists():
        return decide(
            action,
            "deny",
            "protected-config",
            "refusing to modify an existing linter, formatter, or CI config",
        )
    return decide(action, "allow", None, "file path allowed")


def _check_network(action: PolicyAction) -> PolicyDecision:
    for pattern, rule_id in _NETWORK_INSTALL:
        if pattern.search(action.value):
            return decide(action, "confirm", rule_id, f"network install pattern: {rule_id}")
    return decide(action, "allow", None, "no network rule matched")


def evaluate(action: PolicyAction) -> PolicyDecision:
    """Classify one action. Unknown kinds fail closed."""
    if action.kind == "shell":
        return _check_shell(action)
    if action.kind == "file_write":
        return _check_file_write(action)
    if action.kind == "network":
        return _check_network(action)
    if action.kind == "text":
        direction = str(action.context.get("direction", "inbound"))
        decisions = scan_text(action.value, "outbound" if direction == "outbound" else "inbound")
        for wanted in ("deny", "confirm"):
            for decision in decisions:
                if decision.decision == wanted:
                    return decision
        return decide(action, "allow", None, "no text rule matched")
    return decide(action, "deny", "invalid-action", f"unknown action kind: {action.kind}")


def worst(decisions: list[PolicyDecision]) -> PolicyDecision | None:
    """Return the highest-severity decision, or None when the list is empty."""
    for wanted in ("deny", "confirm"):
        for decision in decisions:
            if decision.decision == wanted:
                return decision
    return decisions[0] if decisions else None
