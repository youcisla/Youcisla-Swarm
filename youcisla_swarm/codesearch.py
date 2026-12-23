"""Find where a name is defined and used, without a language server.

Python files are parsed. Other languages are matched by patterns on text whose
comments and strings were blanked. Both work by name: two things with the same
name are both reported, and an answer never claims to know types.
"""

from __future__ import annotations

import ast
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from difflib import get_close_matches
from pathlib import Path

from .context import _PATTERNS, _TEST_PATH, MAX_FILE_BYTES, MAX_FILES, repository_files
from .executor import estimate_prompt_tokens

_JS = {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs"}
_TYPED = {".java", ".kt", ".cs"}
_HASH_COMMENTS = {".rb", ".sh", ".bash"}
_NAME = re.compile(r"[^\W\d]\w*[?!]?(?:\.[^\W\d]\w*[?!]?)*")
_NOT_METHODS = {"if", "for", "while", "switch", "catch", "return", "function", "with", "do", "else"}
_METHOD = {
    **dict.fromkeys(
        _JS,
        re.compile(
            r"^\s+(?:(?:async|static|get|set|public|private|protected|readonly|override)\s+)*"
            r"[*#]?(\w+)\s*\([^;]*$|^(?:const|let|var)\s+(\w+)\s*[=:]"
        ),
    ),
    **dict.fromkeys(
        _TYPED,
        re.compile(
            r"^\s+(?:(?:public|private|protected|internal|static|final|abstract|override|virtual"
            r"|async|synchronized)\s+)+[\w<>\[\],.? ]+?\s(\w+)\s*\("
        ),
    ),
}
_KINDS = re.compile(
    r"\b(class|interface|enum|struct|trait|type|module|record|object|const|let|var)\b"
)


@dataclass(frozen=True)
class Definition:
    path: str
    name: str  # with its class, such as `Cart.total`
    kind: str
    line: int
    end: int
    signature: str


@dataclass(frozen=True)
class Use:
    path: str
    line: int
    inside: str  # the definition around it, or empty at file level
    text: str


class SearchRefused(ValueError):
    """The question cannot be answered as asked."""


def _blank(text: str, suffix: str) -> str:
    """Replace comments and strings by spaces, so that every position stays the same."""
    if suffix in _HASH_COMMENTS:
        comments = r"(?<![$\w{])#[^\n]*"
    else:
        comments = r"//[^\n]*|/\*.*?\*/"
        if suffix == ".php":
            comments += r"|#(?!\[)[^\n]*"
    strings = r'"(?:\\.|[^"\\\n])*"'
    # A single quote also starts a lifetime in Rust, and a text in JSX holds apostrophes.
    strings += r"|'(?:\\.|[^'\\\n])'" if suffix == ".rs" else r"|(?<!\w)'(?:\\.|[^'\\\n])*'"
    return re.sub(
        f"{comments}|{strings}",
        lambda found: re.sub(r"[^\n]", " ", found.group()),
        text,
        flags=re.DOTALL,
    )


def _read(path: Path) -> str | None:
    try:
        if path.stat().st_size > MAX_FILE_BYTES:
            return None
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def _parse(text: str) -> ast.Module | None:
    try:
        return ast.parse(text)
    except (SyntaxError, ValueError, RecursionError):
        return None


def _python(label: str, text: str, tree: ast.Module) -> list[Definition]:
    lines = text.splitlines()
    found: list[Definition] = []

    def add(node: ast.stmt, name: str, kind: str) -> None:
        signature = lines[node.lineno - 1].strip()
        found.append(
            Definition(label, name, kind, node.lineno, node.end_lineno or node.lineno, signature)
        )

    def visit(body: list[ast.stmt], prefix: str, inside: str) -> None:
        for node in body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                is_class = isinstance(node, ast.ClassDef)
                kind = "class" if is_class else "method" if inside == "class" else "function"
                add(node, prefix + node.name, kind)
                visit(node.body, f"{prefix}{node.name}.", "class" if is_class else "function")
            elif isinstance(node, (ast.Assign, ast.AnnAssign)) and inside != "function":
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                for target in targets:
                    if isinstance(target, ast.Name):
                        add(node, prefix + target.id, "value")
            else:  # definitions under `if`, `try` and `with`
                for field in ("body", "orelse", "finalbody"):
                    visit(getattr(node, field, None) or [], prefix, inside)
                for handler in getattr(node, "handlers", []):
                    visit(handler.body, prefix, inside)

    visit(tree.body, "", "")
    return found


def _end(lines: list[str], start: int, suffix: str) -> int:
    """Last line (from 1) of the block that starts at `lines[start]`."""
    if suffix == ".rb":
        indent = len(lines[start]) - len(lines[start].lstrip())
        closing = re.compile(rf"^\s{{{indent}}}end\b")
        return next(
            (i + 1 for i in range(start + 1, len(lines)) if closing.match(lines[i])), start + 1
        )
    depth, opened = 0, False
    brackets = 0  # a brace inside a parameter list does not open the body
    for i in range(start, len(lines)):
        for char in lines[i]:
            if char in "([":
                brackets += 1
            elif char in ")]":
                brackets -= 1
            elif brackets > 0:
                continue
            elif char == "{":
                depth, opened = depth + 1, True
            elif char == "}":
                depth -= 1
                if depth <= 0:
                    return i + 1
            elif char == ";" and depth == 0:
                return i + 1
        if not opened and brackets <= 0 and i > start:
            return start + 1
    return start + 1


def _has_body(lines: list[str], start: int, name: str) -> bool:
    """Whether `name(...)` is followed by a block, and so is not a call."""
    text = "\n".join(lines[start : start + 30])
    begin = text.find("(", text.find(name))
    depth = 0
    for i in range(begin, len(text)):
        depth += (text[i] == "(") - (text[i] == ")")
        if depth == 0:
            return bool(re.match(r"\s*(?::[^;={]+)?\{", text[i + 1 :]))
    return False


def _patterned(label: str, text: str, suffix: str) -> list[Definition]:
    original, lines = text.splitlines(), _blank(text, suffix).splitlines()
    patterns = [p for p in (_PATTERNS.get(suffix), _METHOD.get(suffix)) if p]
    found: list[Definition] = []
    for i, line in enumerate(lines):
        match = next((m for p in patterns if (m := p.match(line))), None)
        name = next((g for g in match.groups() if g), "") if match else ""
        if not name or name in _NOT_METHODS:
            continue
        in_class = suffix in _JS and line[0].isspace() and not patterns[0].match(line)
        if in_class and not _has_body(lines, i, name):
            continue
        end = _end(lines, i, suffix)
        word = _KINDS.search(line[: line.find(name)])
        kind = word.group(1) if word else "function"
        kind = "value" if kind in ("const", "let", "var") else kind
        around = [d for d in found if d.line <= i + 1 <= d.end and d.kind != "value"]
        prefix = f"{around[-1].name}." if around else ""
        found.append(Definition(label, prefix + name, kind, i + 1, end, original[i].strip()))
    return found


def definitions(root: Path, name: Path, text: str | None = None) -> list[Definition]:
    """Every definition in one file, in file order."""
    suffix = name.suffix.lower()
    text = _read(root / name) if text is None else text
    if text is None:
        return []
    if suffix == ".py":
        tree = _parse(text)
        return _python(name.as_posix(), text, tree) if tree else []
    return _patterned(name.as_posix(), text, suffix) if suffix in _PATTERNS else []


def _check(name: str) -> str:
    name = name.strip().removesuffix("()")
    if not _NAME.fullmatch(name):
        raise SearchRefused(f"{name[:60]!r} is not a name. Give one name, such as Cart.total")
    return name


def _mentions(root: Path, name: str) -> Iterator[tuple[Path, str]]:
    """Files that contain the name at all. Most files are skipped without parsing."""
    for path in repository_files(root):
        text = _read(root / path)
        if text is not None and name in text:
            yield path, text


def _is_test(path: str) -> bool:
    return bool(_TEST_PATH.search(path))


def find(root: Path, name: str) -> list[Definition]:
    """Definitions of `name`, `Class.name`, or a method given by its own name."""
    name = _check(name)
    found = [
        d
        for path, text in _mentions(root, name.rpartition(".")[2])
        for d in definitions(root, path, text)
        if d.name == name or d.name.endswith(f".{name}")
    ]
    return sorted(found, key=lambda d: (_is_test(d.path), d.name != name, d.path, d.line))


def _imported(tree: ast.Module) -> tuple[set[str], bool]:
    """Names that imports bind in a file, and whether one of them is a star import."""
    names, star = set(), False
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            for alias in node.names:
                star = star or alias.name == "*"
                names.add(alias.asname or alias.name.partition(".")[0])
    return names, star


@dataclass
class _Reach:
    """From where a name can be used, given how the project defines it."""

    member: bool = False  # in a class: through a dot
    outer: bool = False  # on its own: where it is defined or imported
    homes: set[str] = field(default_factory=set)
    #: Inside a function: only within these lines of a file.
    local: list[tuple[str, int, int]] = field(default_factory=list)


def _reach(root: Path, found: list[Definition]) -> _Reach:
    if not found:  # something the project only uses, such as a library
        return _Reach(member=True, outer=True)
    reach = _Reach()
    for d in found:
        parent = d.name.rpartition(".")[0]
        if not parent:
            reach.outer = True
            reach.homes.add(d.path)
            continue
        around = [
            p
            for p in definitions(root, Path(d.path))
            if p.name == parent and p.line <= d.line <= p.end
        ]
        if around and around[-1].kind in ("function", "method"):
            reach.local.append((d.path, around[-1].line, around[-1].end))
        else:
            reach.member = True
    return reach


def _python_uses(tree: ast.Module, last: str, reach: _Reach, path: str, known: bool) -> set[int]:
    """Lines that use the name in a way that fits what the project defines."""
    names, star = _imported(tree)
    outer = reach.outer
    bare = outer and (not known or path in reach.homes or star or last in names)
    dotted = reach.member

    def visible(line: int) -> bool:
        return bare or any(p == path and a <= line <= b for p, a, b in reach.local)

    lines = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and node.id == last:
            if not isinstance(node.ctx, ast.Store) and visible(node.lineno):
                lines.add(node.lineno)
        elif isinstance(node, ast.Attribute) and node.attr == last:
            base: ast.expr = node.value
            while isinstance(base, ast.Attribute):
                base = base.value
            if dotted or (isinstance(base, ast.Name) and base.id in names):
                # In a chain over several lines, the name stands where the attribute ends.
                lines.add(node.end_lineno or node.lineno)
        elif isinstance(node, (ast.Import, ast.ImportFrom)) and outer:
            lines |= {a.lineno for a in node.names if last in a.name.split(".")}
    return lines


def uses(root: Path, name: str) -> list[Use]:
    """Places in code that name it, without its definitions, comments and strings."""
    last = _check(name).rpartition(".")[2]
    defined = find(root, name)
    reach = _reach(root, defined)
    word = re.compile(rf"(?<![\w$]){re.escape(last)}(?![\w$])")
    found = []
    for path, text in _mentions(root, last):
        suffix = path.suffix.lower()
        tree = _parse(text) if suffix == ".py" else None
        if tree:
            lines = _python_uses(tree, last, reach, path.as_posix(), bool(defined))
        elif suffix in _PATTERNS:
            blank = _blank(text, suffix).splitlines()
            lines = {i for i, line in enumerate(blank, 1) if word.search(line)}
        else:
            continue
        known = definitions(root, path, text)
        if not tree:
            lines -= {d.line for d in known if d.name.rpartition(".")[2] == last}
        source = text.splitlines()
        for line in sorted(lines):
            around = [d.name for d in known if d.line <= line <= d.end and d.kind != "value"]
            inside = around[-1] if around else ""
            found.append(Use(path.as_posix(), line, inside, source[line - 1].strip()[:160]))
    return sorted(found, key=lambda u: (_is_test(u.path), u.path, u.line))


def similar(root: Path, name: str, limit: int = 5) -> list[str]:
    """Defined names that are spelled like this one."""
    last = _check(name).rpartition(".")[2]
    known: dict[str, str] = {}
    for path in repository_files(root):
        for d in definitions(root, path):
            known.setdefault(d.name.rpartition(".")[2].lower(), d.name)
    return [known[key] for key in get_close_matches(last.lower(), known, limit, 0.7)]


# ----- answers as text -----


def _within(lines: list[str], max_tokens: int, what: str) -> str:
    kept: list[str] = []
    left = max_tokens - 20
    for line in lines:
        left -= estimate_prompt_tokens(line + "\n")
        if left < 0:
            kept.append(f"({len(lines) - len(kept)} more {what} not shown)")
            break
        kept.append(line)
    return "\n".join(kept)


def _row(d: Definition) -> str:
    where = f"{d.path}:{d.line}" + (f"-{d.end}" if d.end > d.line else "")
    return f"{where} {d.kind} {d.name}: {d.signature[:160]}"


def _nothing(root: Path, name: str, what: str) -> str:
    message = f"No {what} of {name} found in code."
    if close := similar(root, name):
        message += f" Similar names: {', '.join(close)}."
    if len(repository_files(root)) >= MAX_FILES:
        message += f" Only the first {MAX_FILES} files were searched."
    return message


def find_text(root: Path, name: str, *, source: bool = False, max_tokens: int = 1500) -> str:
    found = find(root, name)
    if not found:
        return _nothing(root, name, "definition")
    if not source:
        return _within([_row(d) for d in found], max_tokens, "definitions")
    best = found[0]
    text = (_read(root / best.path) or "").splitlines()
    body = [f"{n}  {line}" for n, line in enumerate(text[best.line - 1 : best.end], best.line)]
    others = [_row(d) for d in found[1:6]]
    tail = "\nAlso defined at:\n" + "\n".join(others) if others else ""
    room = max(100, max_tokens - estimate_prompt_tokens(tail))
    return _within([_row(best), *body], room, "lines") + tail


def uses_text(root: Path, name: str, *, max_tokens: int = 1500) -> str:
    found = uses(root, name)
    if not found:
        return _nothing(root, name, "use")
    files = len({use.path for use in found})
    head = f"{len(found)} uses in {files} files, matched by name:"
    rows = [
        f"{use.path}:{use.line}{f' in {use.inside}' if use.inside else ''}: {use.text}"
        for use in found
    ]
    return _within([head, *rows], max_tokens, "uses")


def outline_text(root: Path, file: str, *, max_tokens: int = 1500) -> str:
    """The definitions of one file in the project, indented by nesting."""
    target = (root / file).resolve()
    if not target.is_relative_to(root.resolve()):
        raise SearchRefused("the file is outside this project")
    name = target.relative_to(root.resolve())
    # The same list as the map, so ignored and secret-like files stay out.
    if name not in repository_files(root):
        raise SearchRefused(f"{file} is not a listed file of this project")
    found = definitions(root, name)
    if not found:
        return f"No definitions found in {name.as_posix()}."
    rows = [
        f"{'  ' * d.name.count('.')}{d.line}"
        f"{f'-{d.end}' if d.end > d.line else ''} {d.kind} {d.name.rpartition('.')[2]}"
        for d in found
    ]
    return _within([name.as_posix(), *rows], max_tokens, "definitions")
