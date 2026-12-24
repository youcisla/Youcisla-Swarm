"""Fifteen short looping scenes on the home page, one for each thing the project does.

A scene is a set of shapes on a canvas of 480 by 300 units. `data-k` lists the
moments of a shape, such as "0:o0 y12;1.2:o1 y0" (at 0 s invisible and 12 units
lower, at 1.2 s in place). web/clips.js turns them into animations that the
browser plays without a script for each frame. Without JavaScript, or with
reduced motion, every shape stands where it ends up, so the picture is complete.
The film in film/ uses the same scenes. tests/test_site_home.py compares what
they claim with the real commands.
"""

from __future__ import annotations

import html
import math
from typing import NamedTuple

INK, PAPER, YELLOW, RED, GREEN = "#2b1237", "#ffffff", "#ffc21a", "#ff4f38", "#0f7a4d"
BIRD = (
    "M14 0C11-2 7-2.4 5-2.6C3-9-4-15-13-18C-8-13-4-8-3.500-2.200C-7-2-11-1.500-17-4L-13 0L-17 4"
    "C-11 1.500-7 2-3.500 2.200C-4 8-8 13-13 18C-4 15 3 9 5 2.600C7 2.400 11 2 14 0Z"
)


def _in(at: float, how: str = "y14") -> str:
    """Appears at `at` seconds and stays until just before the loop starts again."""
    kind = how[0]
    rest = "1" if kind == "s" else "0"
    return f"0:o0 {how};{at:g}:o0 {how};{at + 0.35:g}:o1 {kind}{rest};5.7:o1 {kind}{rest};6:o0 {kind}{rest}"


def box(
    x: float,
    y: float,
    w: float,
    h: float,
    fill: str = PAPER,
    r: float = 14,
    k: str = "",
    inner: str = "",
) -> str:
    keys = f' data-k="{k}"' if k else ""
    if ":X" in k or ":Y" in k:  # grows from its left side, or from its foot
        keys += ' class="bar"' if ":X" in k else ' class="up"'
    return (
        f'<i style="left:{x:g}em;top:{y:g}em;width:{w:g}em;height:{h:g}em;background:{fill};'
        f'border-radius:{r:g}em"{keys}>{inner}</i>'
    )


def text(
    x: float,
    y: float,
    words: str,
    size: float = 20,
    k: str = "",
    *,
    mono: bool = False,
    color: str = INK,
) -> str:
    keys = f' data-k="{k}"' if k else ""
    kind = ' class="m"' if mono else ""
    return (
        f'<i style="left:{x:g}em;top:{y:g}em"{keys}>'
        f'<b{kind} style="font-size:{size:g}em;color:{color}">{html.escape(words)}</b></i>'
    )


def bird(x: float, y: float, size: float, k: str = "", color: str = PAPER) -> str:
    keys = f' data-k="{k}"' if k else ""
    if ":X" in k or ":Y" in k:  # grows from its left side, or from its foot
        keys += ' class="bar"' if ":X" in k else ' class="up"'
    return (
        f'<i style="left:{x:g}em;top:{y:g}em;width:{size:g}em;height:{size:g}em"{keys}>'
        f'<svg viewBox="-20 -20 40 40"><path fill="{color}" d="{BIRD}"/></svg></i>'
    )


def _memory() -> str:
    note = "Always run the tests with pytest -q"
    return (
        box(28, 28, 372, 62, k=_in(0.2))
        + text(48, 46, note, 19, k=_in(0.2))
        + box(80, 122, 372, 122, k=_in(1.1))
        + box(80, 122, 372, 122, YELLOW, k="0:o0;2.7:o0;2.9:o1;5.7:o1;6:o0")
        + text(100, 138, "Suggested note", 15, k=_in(1.1))
        + text(100, 160, note, 19, k=_in(1.1))
        + box(
            100,
            196,
            104,
            34,
            INK,
            17,
            k="0:o0 s1;1.1:o0 s1;1.45:o1 s1;2.4:o1 s1;2.55:o1 s0.88;2.7:o1 s1;5.7:o1 s1;6:o0 s1",
        )
        + text(120, 203, "Approve", 16, k=_in(1.1), color=PAPER)
        + text(222, 203, "Used from now on", 17, k=_in(3.1, "x-12"))
    )


#: Two tasks, and what `strategy show` answers for them.
STRATEGY = (
    ("Fix a typo in the README", "low", "Fast model"),
    (
        "Move the login table to a new database and drop the old one",
        "high",
        "Strong model, plan first",
    ),
)


def _strategy() -> str:
    rows = ""
    for n, (label, at, width, words) in enumerate(
        (
            ("Fix a typo", 0.3, 0.24, STRATEGY[0][2]),
            ("Move and drop a table", 2, 0.94, STRATEGY[1][2]),
        )
    ):
        y = 30 + n * 128
        grow = f"0:X0;{at + 0.5:g}:X0;{at + 1.3:g}:X1;5.7:X1;6:X0"
        rows += (
            box(28, y, 424, 110, k=_in(at))
            + text(48, y + 14, label, 21, k=_in(at))
            + box(48, y + 50, 384, 14, "#efe6fb", 7, k=_in(at))
            + box(48, y + 50, 384 * width, 14, YELLOW if n else INK, 7, k=grow)
            + text(48, y + 74, words, 17, k=_in(at + 1))
        )
    return rows


def _agents() -> str:
    names = (
        ("Planner", "Makes the plan"),
        ("Orchestrator", "Shares the work"),
        ("Critic", "Scores the result"),
    )
    parts = box(80, 116, 320, 6, INK, 3)
    for n, (name, job) in enumerate(names):
        x = 80 + n * 160
        on = 0.5 + n * 1.6
        parts += (
            box(x - 42, 77, 84, 84, INK, 42)
            + box(
                x - 42,
                77,
                84,
                84,
                YELLOW,
                42,
                k=f"0:o0;{on:g}:o0;{on + 0.2:g}:o1;{on + 1.2:g}:o1;{on + 1.4:g}:o0;6:o0",
            )
            + f'<i class="mid" style="left:{x - 80}em;top:178em;width:160em"><b style="font-size:20em">{name}</b></i>'
            + f'<i class="mid" style="left:{x - 80}em;top:206em;width:160em"><b class="r" style="font-size:16em">{job}</b></i>'
        )
    fly = "0:x-320 y0;1.7:x-320 y0;1.95:x-240 y-46;2.2:x-160 y0;3.3:x-160 y0;3.55:x-80 y-46;3.8:x0 y0;5.5:x0 y0;5.75:x-160 y-90;6:x-320 y0"
    return parts + bird(368, 87, 64, fly)


#: Tool names on the installer scene; each is a target of scripts/install.js.
TOOLS = (
    "Claude Code",
    "Codex CLI",
    "Cursor",
    "Gemini CLI",
    "OpenCode",
    "Zed",
    "Kimi CLI",
    "Qwen Code",
    "Hermes",
)


def _install() -> str:
    parts = box(28, 26, 424, 50, INK, 12) + text(
        46, 40, "youcisla-swarm-install", 18, mono=True, color=PAPER
    )
    for n, name in enumerate(TOOLS):
        x, y, at = 28 + n % 3 * 144, 94 + n // 3 * 62, 0.6 + n * 0.28
        parts += (
            box(x, y, 136, 52)
            + box(x, y, 136, 52, YELLOW, k=f"0:o0;{at:g}:o0;{at + 0.15:g}:o1;5.6:o1;6:o0")
            + text(x + 14, y + 15, name, 17)
        )
    return parts


#: Steps of `workflow draft --template implementation`, shortened.
STEPS = ("Plan", "Do", "Review", "Test gaps")


def _workflow() -> str:
    parts = ""
    for n, name in enumerate(STEPS):
        x = 28 + n * 108
        start = (0.3, 1.1, 1.9, 4.5)[n]
        full = 0.75
        keys = f"0:X0;{start:g}:X0;{start + full:g}:X1;5.8:X1;6:X0"
        if n == 2:
            keys = "0:X0;1.9:X0;2.3:X0.5;3.7:X0.5;4.4:X1;5.8:X1;6:X0"
        parts += (
            box(x, 104, 100, 86)
            + box(x, 104, 100, 86, YELLOW, k=keys)
            + f'<i class="mid" style="left:{x}em;top:134em;width:100em"><b style="font-size:18em">{name}</b></i>'
        )
    return (
        parts
        + box(212, 34, 130, 44, INK, 22, k="0:o0;2.3:o0;2.45:o1;3.4:o1;3.6:o0;6:o0", inner="")
        + text(
            240, 45, "Stopped", 18, k="0:o0;2.3:o0;2.45:o1;3.4:o1;3.6:o0;6:o0", color=PAPER
        ).replace("<i ", '<i class="off" ', 1)
        + text(28, 222, "Continues where it stopped", 21, k=_in(3.7))
    ).replace('<i style="left:212em', '<i class="off" style="left:212em', 1)


def _restore() -> str:
    def page(x: float, title: str, k: str, lines: tuple[int, ...], extra: str = "") -> str:
        bars = "".join(
            f'<i style="left:20em;top:{58 + n * 22}em;width:{w}em;height:9em;border-radius:5em;background:#e3d3f3"></i>'
            for n, w in enumerate(lines)
        )
        head = f'<i style="left:20em;top:18em"><b style="font-size:19em">{title}</b></i>'
        return box(x, 34, 190, 170, k=k, inner=head + bars + extra)

    cross = '<i style="left:148em;top:10em" data-k="0:o0 s0.3;2.1:o0 s0.3;2.35:o1 s1;5.8:o1 s1;6:o0 s1"><b style="font-size:30em;color:#d92d18">\u00d7</b></i>'
    return (
        page(
            40,
            "Before",
            "0:x0 s0.92;2.9:x0 s0.92;3.4:x0 s1.06;3.7:x0 s1;5.7:x0 s1;6:x0 s0.92",
            (150, 120, 140, 90),
        )
        + page(
            250,
            "Updated",
            "0:o0 x60;0.5:o0 x60;0.9:o1 x0;2.9:o1 x0;3.4:o0.45 x20;5.7:o0.45 x20;6:o0 x60",
            (90, 150, 70, 130),
            cross,
        )
        + text(40, 228, "The old text is back", 21, k=_in(3.5))
    )


#: Shown answers of `gate`; the same rows as VERDICTS in site_home.py.
GATE = (
    ("allow", "npm test"),
    ("confirm", "git push --force origin main"),
    ("deny", "../../etc/passwd"),
)


def _gate() -> str:
    parts = ""
    fills = {"allow": GREEN, "confirm": YELLOW, "deny": "#d92d18"}
    for n, (verdict, command) in enumerate(GATE):
        y, at = 30 + n * 84, 0.3 + n * 1.3
        parts += (
            box(28, y, 424, 68, k=_in(at, "x-30"))
            + text(46, y + 24, command, 15.5, k=_in(at, "x-30"), mono=True)
            + box(342, y + 14, 98, 40, fills[verdict], 20, k=_in(at + 0.6, "s0.4"))
            + f'<i class="mid" style="left:342em;top:{y + 23}em;width:98em" data-k="{_in(at + 0.6, "s0.4")}">'
            f'<b style="font-size:18em;color:{INK if verdict == "confirm" else PAPER}">{verdict}</b></i>'
        )
    return parts


def _eval() -> str:
    with_skill, without = "110111011", "100101110"
    parts = text(28, 62, "With", 19) + text(28, 132, "Without", 19)
    for row, results in enumerate((with_skill, without)):
        for n, good in enumerate(results):
            at = 0.3 + n * 0.32 + row * 0.12
            parts += box(
                118 + n * 37,
                58 + row * 70,
                28,
                28,
                GREEN if good == "1" else RED,
                14,
                k=_in(at, "s0.2"),
            )
    return (
        parts
        + text(28, 196, "Same tasks, side by side.", 21, k=_in(3.4))
        + text(28, 226, "Losses are shown too.", 21, k=_in(3.8))
    )


def _cost() -> str:
    parts = ""
    for n, (tall, is_good) in enumerate(((70, 1), (110, 1), (92, 0), (60, 1), (128, 1), (84, 1))):
        at = 0.3 + n * 0.3
        parts += box(
            40 + n * 68,
            176 - tall,
            52,
            tall,
            PAPER if is_good else RED,
            10,
            k=f"0:Y0;{at:g}:Y0;{at + 0.5:g}:Y1;5.7:Y1;6:Y0",
        )
    return (
        parts
        + box(28, 180, 424, 5, INK, 2)
        + text(28, 200, "Cost for each run that worked,", 21, k=_in(2.6))
        + text(28, 230, "with the failed ones counted in", 21, k=_in(2.9))
    )


#: What `code find login` answers in data/demo-shop.
FOUND = "app/accounts/login.py:11-13"


def _search() -> str:
    parts = ""
    for n in range(18):
        x, y = 28 + n % 6 * 72, 28 + n // 6 * 58
        parts += box(x, y, 60, 46, PAPER, 8)
        if n == 9:
            parts += box(
                x,
                y,
                60,
                46,
                YELLOW,
                8,
                k="0:o0 s1;2.5:o0 s1;2.7:o1 s1.25;3:o1 s1.12;5.7:o1 s1.12;6:o0 s1",
            )
    look = "0:x-216 y-58;0.3:x-216 y-58;0.9:x100 y-58;1.4:x100 y0;2.4:x0 y0;5.6:x0 y0;6:x-216 y-58"
    glass = (
        f'<i style="left:254em;top:92em;width:62em;height:62em" data-k="{look}"><svg viewBox="0 0 40 40" fill="none" '
        f'stroke="{INK}" stroke-width="4.500" stroke-linecap="round"><circle cx="15" cy="15" r="11.500"/><path d="M24 24L36 36"/></svg></i>'
    )
    return (
        parts
        + glass
        + box(28, 218, 424, 54, INK, 12, k=_in(2.9))
        + text(46, 235, FOUND, 18, k=_in(2.9), mono=True, color=PAPER)
    )


def _replay() -> str:
    lilac, pink, mint, blue = "#c8a8ff", "#ff9fd0", "#7be0b2", "#ffffff"
    runs = (
        ("Monday", ((lilac, 46), (blue, 60), (pink, 70), (mint, 54), (mint, 60))),
        ("Today", ((lilac, 46), (blue, 60), (pink, 70), (RED, 54), (pink, 60))),
    )
    parts = ""
    for row, (name, steps) in enumerate(runs):
        x, y = 112, 52 + row * 76
        parts += box(104, y - 8, 348, 66, INK, 14) + text(28, y + 13, name, 19)
        for n, (fill, width) in enumerate(steps):
            at = 0.4 + n * 0.55
            parts += box(
                x,
                y + 2,
                width,
                46,
                fill,
                8,
                k=f"0:o0.15;{at:g}:o0.15;{at + 0.25:g}:o1;5.8:o1;6:o0.15",
            )
            x += width + 6
    return (
        parts
        + f'<i style="left:304em;top:36em;width:62em;height:150em;border:5em solid {YELLOW};border-radius:16em" data-k="{_in(3.2, "s1.2")}"></i>'
        + text(28, 222, "Here the two sessions part ways", 21, k=_in(3.4))
    )


#: What a client can ask over MCP, with the tool that answers.
ASKS = (
    ("Plan a task", "plan"),
    ("Find a skill", "search_skills"),
    ("Check an action", "check_action"),
    ("Search the code", "code_search"),
)


def _mcp() -> str:
    parts = box(330, 86, 112, 112, INK, 56) + bird(352, 108, 68)
    for n, (label, _) in enumerate(ASKS):
        y, at = 24 + n * 66, 0.3 + n * 1.2
        dy = 142 - (y + 25)
        parts += (
            box(28, y, 190, 50)
            + box(
                28,
                y,
                190,
                50,
                YELLOW,
                k=f"0:o0;{at:g}:o0;{at + 0.15:g}:o1;{at + 1.1:g}:o1;{at + 1.3:g}:o0;6:o0",
            ).replace("<i ", '<i class="off" ', 1)
            + text(46, y + 14, label, 19)
            + box(
                218,
                y + 16,
                18,
                18,
                YELLOW,
                9,
                k=f"0:o0 x0 y0;{at:g}:o0 x0 y0;{at + 0.1:g}:o1 x0 y0;{at + 0.5:g}:o1 x118 y{dy:g};{at + 0.65:g}:o1 x118 y{dy:g};{at + 1.05:g}:o1 x0 y0;{at + 1.15:g}:o0 x0 y0;6:o0 x0 y0",
            ).replace("<i ", '<i class="off" ', 1)
        )
    return parts


#: What `/work-map recap demo` says about the made-up session, in its own words.
RECAP = (
    ("Changed", ("3 files",)),
    ("Checked", ("✓ pytest passed", "✓ ruff passed")),
    ("Not proven", ("README.md",)),
)


def _recap() -> str:
    parts = box(28, 24, 424, 252, r=18, k=_in(0.1))
    y, at = 46.0, 0.5
    for title, lines in RECAP:
        color = RED if title == "Not proven" else INK
        parts += text(52, y, title, 21, k=_in(at), color=color)
        for line in lines:
            at += 0.55
            passed = line.startswith("✓")
            parts += text(
                204, y, line, 21, k=_in(at, "x-12"), mono=True, color=GREEN if passed else color
            )
            y += 36
        y += 30
        at += 0.55
    return parts


#: The agents of `/work-map agents demo`: the task, when it starts and ends, and
#: whether a step of it failed.
CREW = (
    ("Review the security", 0.0, 0.8, False),
    ("Measure the speed", 0.12, 1.0, False),
    ("Look for edge cases", 0.24, 0.9, True),
)


def _crew() -> str:
    left, wide = 124, 316
    parts = (
        box(12, 24, 456, 252, INK, 18)
        + bird(28, 38, 40)
        + box(left, 54, wide, 8, "#6d5a78", 4, k="0:X0;0.3:X0;4.6:X1;5.7:X1;6:X0")
    )
    for n, (task, start, end, failed) in enumerate(CREW):
        y, x, w = 88 + n * 60, left + start * wide, (end - start) * wide
        at, stop = 0.4 + start * 4, 0.4 + end * 4
        parts += (
            text(30, y + 11, f"Agent {n + 1}", 18, color=PAPER)
            + box(x, y, w, 44, YELLOW, 10, k=f"0:X0;{at:g}:X0;{stop:g}:X1;5.7:X1;6:X0")
            + text(x + 12, y + 12, task, 17, k=_in(at + 2.2, "x-8"))
        )
        if failed:  # the step that failed, at the end of the bar
            parts += box(x + w - 30, y, 30, 44, RED, 10, k=_in(stop, "s0.6"))
    return parts


#: The button of the saved page, and the file it makes.
GIF = ("Save GIF", "work-map.gif")


def _gif() -> str:
    middle_x, middle_y, far, size = 140, 150, 88, 28
    parts = box(24, 34, 232, 232, INK, 116) + bird(middle_x - 32, middle_y - 32, 64)
    for n in range(12):
        turn = math.radians(-75 + n * 30)
        x = round(middle_x + far * math.cos(turn) - size / 2, 1)
        y = round(middle_y + far * math.sin(turn) - size / 2, 1)
        at = 0.15 + n * 0.45
        parts += box(
            x,
            y,
            size,
            size,
            GROUPS[n // 3].color,
            size / 2,
            k=f"0:s0.6;{at:g}:s0.6;{at + 0.15:g}:s1.2;{at + 0.5:g}:s0.6;6:s0.6",
        )
    button, name = GIF
    return (
        parts
        + box(284, 62, 132, 48, INK, 24, k="0:s1;1.6:s1;1.75:s0.9;1.95:s1;6:s1")
        + text(308, 75, button, 19, color=PAPER)
        + box(284, 146, 176, 92, k=_in(2.1))
        + text(302, 163, name, 18, k=_in(2.1), mono=True)
        + text(302, 196, "Plays forever", 18, k=_in(2.5))
    )


class Feature(NamedTuple):
    title: str
    text: str
    command: str  # a command of the program or the plugin, or a link target under /
    page: str
    scene: str


class Group(NamedTuple):
    name: str
    color: str
    text: str
    features: tuple[Feature, Feature, Feature]


#: The four groups and colors of the work map.
GROUPS: tuple[Group, ...] = (
    Group(
        "Guidance",
        "#c8a8ff",
        "Decide how to work before the work starts.",
        (
            Feature(
                "Keep what you decided",
                "It suggests notes from your sessions. A note is used only after you approve it.",
                "memory",
                "memory.md",
                _memory(),
            ),
            Feature(
                "Match the model to the task",
                "Small tasks get a fast model. Risky ones get a stronger one and a plan first. Off until you turn it on.",
                "strategy",
                "workflows.md",
                _strategy(),
            ),
            Feature(
                "Split work between agents",
                "One agent plans, one shares out the work, and one scores the result.",
                "",
                "",
                _agents(),
            ),
        ),
    ),
    Group(
        "Changes",
        "#ff9fd0",
        "Do the work, and be able to go back.",
        (
            Feature(
                "Set up every tool at once",
                "One command finds your coding tools and gives each one the skills. Your own files stay as they are.",
                "",
                "",
                _install(),
            ),
            Feature(
                "Stop a long job and go on later",
                "A workflow remembers each finished step, so it never starts from zero.",
                "workflow",
                "workflows.md",
                _workflow(),
            ),
            Feature(
                "Undo a bad update",
                "Put back the text a skill had before, or restore the whole database from a copy.",
                "backup",
                "safety.md",
                _restore(),
            ),
        ),
    ),
    Group(
        "Proof",
        "#7be0b2",
        "Check it before you call it done.",
        (
            Feature(
                "Stop a risky action",
                "The gate answers allow, confirm or deny. Your script or hook acts on the answer.",
                "gate",
                "safety.md",
                _gate(),
            ),
            Feature(
                "Test if a skill helps",
                "Run the same tasks with and without it. The results in this picture are made up.",
                "eval",
                "measurement.md",
                _eval(),
            ),
            Feature(
                "Know what a result cost",
                "Time and money for each run that worked, from your own log.",
                "measure",
                "measurement.md",
                _cost(),
            ),
        ),
    ),
    Group(
        "Finding out",
        "#8ecbff",
        "Look first, and look in the right place.",
        (
            Feature(
                "Find code by name",
                "See where something is defined and used, without reading every file.",
                "code",
                "code-search.md",
                _search(),
            ),
            Feature(
                "Replay and compare sessions",
                "Record what Claude did, play it again, and find the first step that went another way.",
                "/work-map",
                "work-map.md",
                _replay(),
            ),
            Feature(
                "Use it from any MCP client",
                "Plan, search, check and look up past runs from the tool you already use.",
                "mcp",
                "mcp.md",
                _mcp(),
            ),
        ),
    ),
)


#: A row of its own after the four groups: what the work map does with a session.
SESSIONS = Group(
    "The work map",
    YELLOW,
    "See what a session did, and show it to others.",
    (
        Feature(
            "Sum up a session",
            "What changed, what was checked, and what is not proven yet. Save it for your pull request.",
            "/work-map recap",
            "work-map.md",
            _recap(),
        ),
        Feature(
            "See who is working on what",
            "Claude and its agents on one time line, with the task and the result of each one.",
            "/work-map agents",
            "work-map.md",
            _crew(),
        ),
        Feature(
            "Share it as a GIF",
            "The session plays forever in chats and slides. It shows counts and times, never a file name.",
            "/work-map gif",
            "work-map.md",
            _gif(),
        ),
    ),
)


def row(group: Group, repo_url: str) -> str:
    cards = ""
    for feature in group.features:
        if feature.command:
            name = (
                feature.command
                if feature.command.startswith("/")
                else f"youcisla-swarm {feature.command}"
            )
            more = f'<a href="{repo_url}/blob/main/docs/{feature.page}"><code>{name}</code></a>'
        elif "agent" in feature.title.lower() or "agents" in feature.text:
            more = '<a href="/agents/af-planner">Meet the agents</a>'
        else:
            more = '<a href="#install">Install</a>'
        cards += (
            f'<li><div class="clip"><div class="clip-in" aria-hidden="true">{feature.scene}</div></div>'
            f"<h4>{feature.title}</h4><p>{feature.text}</p><p>{more}</p></li>"
        )
    return (
        f'<section class="feature-row" style="--c:{group.color}"><div class="feature-head">'
        f"<h3>{group.name}</h3><p>{group.text}</p></div><ul>{cards}</ul></section>"
    )
