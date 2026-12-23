"""Read a coding tool's session file and summarise it without a model.

Understood: JSON Lines as Claude Code writes them (one record per line, with a
`message`), and plain `{"role": ..., "content": ...}` records, one per line or as
one JSON list. Only the person's own messages, the commands and the names of
changed files are used. The output of tools is never read, because a web page or
a file could plant text there.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

MAX_BYTES = 200_000_000
MAX_FILES = 20
_EDIT_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
_SHELL_TOOLS = {"Bash", "PowerShell"}
# Tools add notes, pasted text and command output to a message as tagged blocks.
_BLOCK = re.compile(r"<([a-z][\w-]*)\b[^>]*>.*?</\1>", re.DOTALL)
_CODE = re.compile(r"```.*?(?:```|\Z)", re.DOTALL)


class TranscriptError(ValueError):
    """The file cannot be read as a session."""


@dataclass
class Message:
    line: int
    text: str
    #: False for the first message, before the assistant did anything.
    is_reply: bool


@dataclass
class Command:
    line: int
    text: str
    ok: bool | None = None
    #: How many file edits came before it.
    edits_before: int = 0


@dataclass
class Session:
    name: str
    messages: list[Message] = field(default_factory=list)
    commands: list[Command] = field(default_factory=list)
    files: list[str] = field(default_factory=list)


def safe(text: str) -> bool:
    """False when the text looks like a secret or an instruction to a model."""
    from .policy import scan_text

    return not (scan_text(text, "outbound") or scan_text(text, "inbound"))


def _records(path: Path) -> list[tuple[int, dict[str, Any]]]:
    try:
        if path.stat().st_size > MAX_BYTES:
            raise TranscriptError(f"{path.name} is larger than {MAX_BYTES // 1_000_000} MB")
        raw = path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        raise TranscriptError(f"cannot read {path}: {exc.strerror}") from exc
    if raw.lstrip().startswith("["):
        try:
            rows = json.loads(raw)
        except ValueError as exc:
            raise TranscriptError(f"{path.name} is not valid JSON") from exc
        return [(number, row) for number, row in enumerate(rows, 1) if isinstance(row, dict)]
    found = []
    # Not splitlines(): JSON text may hold other line separators.
    for number, line in enumerate(raw.split("\n"), 1):
        try:
            row = json.loads(line)
        except ValueError:
            continue  # An open session can end in half a line.
        if isinstance(row, dict):
            found.append((number, row))
    return found


def read(path: Path) -> Session:
    session = Session(path.name)
    waiting: dict[str, Command] = {}
    edits, answered = 0, False
    records = _records(path)
    for number, row in records:
        if row.get("isMeta") or row.get("isSidechain") or row.get("isCompactSummary"):
            continue
        message = row["message"] if isinstance(row.get("message"), dict) else row
        role, content = message.get("role"), message.get("content")
        if role not in ("user", "assistant"):
            continue
        blocks = [{"type": "text", "text": content}] if isinstance(content, str) else content
        blocks = [b for b in blocks if isinstance(b, dict)] if isinstance(blocks, list) else []
        if role == "assistant":
            answered = True
        for block in blocks:
            kind = block.get("type")
            if kind == "text" and role == "user":
                text = _CODE.sub("", _BLOCK.sub("", str(block.get("text") or ""))).strip()
                if text and not text.startswith("[Request interrupted"):
                    session.messages.append(Message(number, text, answered))
            elif kind == "tool_use":
                given = block.get("input")
                given = given if isinstance(given, dict) else {}
                if block.get("name") in _SHELL_TOOLS and given.get("command"):
                    command = Command(number, str(given["command"]).strip(), None, edits)
                    session.commands.append(command)
                    waiting[str(block.get("id"))] = command
                elif block.get("name") in _EDIT_TOOLS:
                    edits += 1
                    name = str(given.get("file_path") or given.get("notebook_path") or "")
                    if name:
                        session.files.append(_short(name, str(row.get("cwd") or "")))
            elif kind == "tool_result" and str(block.get("tool_use_id")) in waiting:
                waiting.pop(str(block["tool_use_id"])).ok = not block.get("is_error")
    if not (session.messages or session.commands or session.files):
        raise TranscriptError(f"{path.name} holds no conversation that can be read")
    session.files = list(dict.fromkeys(session.files))
    return session


def _short(name: str, cwd: str) -> str:
    name, cwd = name.replace("\\", "/"), cwd.replace("\\", "/").rstrip("/")
    return name.removeprefix(f"{cwd}/") if cwd else name


def read_all(paths: tuple[Path, ...]) -> list[Session]:
    """Read the files. A folder means its newest session files."""
    sessions = []
    for path in paths:
        if not path.is_dir():
            sessions.append(read(path))
            continue
        files = sorted(path.glob("*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)
        if not files:
            raise TranscriptError(f"no .jsonl files in {path}")
        for file in files[:MAX_FILES]:
            try:
                sessions.append(read(file))
            except TranscriptError:
                continue  # One unreadable session does not hide the others.
    return sessions


def _line(text: str, limit: int = 160) -> str:
    text = " ".join(text.split())
    if not safe(text):
        return "(left out: it looks like a secret or an injected instruction)"
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "\u2026"


def summary(session: Session, rules: list[str]) -> str:
    """What the session file shows, as Markdown. It says nothing about quality."""
    last: dict[str, Command] = {}
    for command in session.commands:
        last[" ".join(command.text.split())] = command
    failing = [text for text, command in last.items() if command.ok is False]
    parts = [
        ("Asked for", [_line(message.text) for message in session.messages]),
        ("Files changed", [f"`{_line(name)}`" for name in session.files]),
        ("Commands whose last run failed", [f"`{_line(text)}`" for text in failing]),
        ("Rules you gave", [_line(rule) for rule in rules]),
    ]
    lines = [f"# Session {session.name}", ""]
    passed = sum(command.ok is True for command in session.commands)
    failed = sum(command.ok is False for command in session.commands)
    lines.append(
        f"{len(session.messages)} messages, {len(session.files)} files changed, "
        f"{len(session.commands)} commands ({passed} passed, {failed} failed)."
    )
    for title, items in parts:
        if items:
            lines += ["", f"## {title}", "", *(f"- {item}" for item in items)]
    lines += ["", "Taken from the session file by fixed rules. No model read it."]
    return "\n".join(lines)
