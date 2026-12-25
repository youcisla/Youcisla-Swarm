"""Draws the "How it works" machine of the home page as an SVG picture.

A request rides a belt, a skill drops onto it, a press does the work, and a gate
opens when the check passes. The picture is complete without scripts.
web/machine.js moves the elements that have a `data-part`.

World units: x runs along the belt, y comes toward the reader, z goes up.
"""

from __future__ import annotations

import math

#: One world unit on screen: x and y go sideways and down, z goes up. web/machine.js uses the same.
ACROSS, DOWN, UP = 2.04, 1.02, 2.5
LEFT, TOP = 196, 214
INK, PAPER = "#2b1237", "#fffdf8"
SUN, LILAC, PINK, MINT, BLUE, CORAL = (
    "#ffc21a",
    "#c8a8ff",
    "#ff9fd0",
    "#7be0b2",
    "#8ecbff",
    "#ff6f59",
)
STEEL, DARK, DECK = "#b9a9c9", "#5b4270", "#efe6f7"
#: The four stops: the plate on the machine, and the words beside it on the page.
STOPS = (
    ("Request", LILAC, "Your request", "You type it as usual."),
    ("Skill", SUN, "A skill", "Up to three may fit. Claude picks one, or none."),
    ("Work", PINK, "The work", "Claude follows the skill's steps."),
    ("Check", MINT, "The check", "The skill asks for proof before it counts as done."),
)
ALT = (
    "A machine with a belt. A request rides in, three skills hang above it and one drops onto it, "
    "a press does the work, and a gate opens when the check passes."
)

Point = tuple[float, float]


def _n(value: float) -> str:
    return f"{round(value, 1) + 0:g}"


def _at(x: float, y: float, z: float) -> Point:
    return LEFT + (x - y) * ACROSS, TOP + (x + y) * DOWN - z * UP


def _path(points: list[Point], close: bool = True) -> str:
    return "M" + "L".join(f"{_n(x)} {_n(y)}" for x, y in points) + ("Z" if close else "")


def _mix(color: str, other: str, share: float) -> str:
    pairs = ((int(color[i : i + 2], 16), int(other[i : i + 2], 16)) for i in (1, 3, 5))
    return "#" + "".join(f"{round(a + (b - a) * share):02x}" for a, b in pairs)


def _hull(points: list[Point]) -> list[Point]:
    """The outline around all points (monotone chain)."""

    def half(ordered: list[Point]) -> list[Point]:
        chain: list[Point] = []
        for p in ordered:
            while len(chain) > 1:
                (ax, ay), (bx, by) = chain[-2:]
                if (bx - ax) * (p[1] - ay) - (by - ay) * (p[0] - ax) > 0:
                    break
                chain.pop()
            chain.append(p)
        return chain[:-1]

    ordered = sorted(set(points))
    return half(ordered) + half(ordered[::-1])


def _solid(ring: list[Point], z: float, height: float, color: str, more: str = "") -> str:
    """A prism on `ring`, which runs from +x to +y. Sides that face the reader get a shade."""
    top = [_at(x, y, z + height) for x, y in ring]
    low = [_at(x, y, z) for x, y in ring]
    sides, crease = [], []
    for i, (ax, ay) in enumerate(ring):
        j = (i + 1) % len(ring)
        nx, ny = ring[j][1] - ay, ax - ring[j][0]
        length = math.hypot(nx, ny)
        if nx + ny <= 1e-6 * length:
            continue
        shade = 0.33 - 0.16 * (ny - nx) / length
        sides.append(
            f'<path d="{_path([top[i], top[j], low[j], low[i]])}" fill="{_mix(color, INK, shade)}"/>'
        )
        crease.append((top[i], top[j]))
    edge = "".join(_path(list(pair), close=False) for pair in crease)
    outline = _path(_hull(top + low))
    return (
        f'<g><path d="{outline}" fill="{_mix(color, INK, 0.33)}"/>{"".join(sides)}<path d="{_path(top)}" fill="{color}"/>'
        f'<path class="mc" d="{edge}" stroke="{_mix(color, "#ffffff", 0.5)}"/>{more}<path class="me" d="{outline}"/></g>'
    )


def _box(
    x: float,
    y: float,
    w: float,
    d: float,
    z: float,
    h: float,
    color: str,
    more: str = "",
    r: float = 1.5,
) -> str:
    corners = (
        (x + w - r, y + d - r, 0),
        (x + r, y + d - r, 90),
        (x + r, y + r, 180),
        (x + w - r, y + r, 270),
    )
    ring = [
        (
            cx + r * math.cos(math.radians(start + turn)),
            cy + r * math.sin(math.radians(start + turn)),
        )
        for cx, cy, start in corners
        for turn in (0, 45, 90)
    ]
    return _solid(ring, z, h, color, more)


def _tube(x: float, y: float, r: float, z: float, h: float, color: str) -> str:
    turns = [math.tau * i / 20 for i in range(20)]
    return _solid([(x + r * math.cos(a), y + r * math.sin(a)) for a in turns], z, h, color)


def _face(kind: str, x: float, y: float, z: float, inner: str) -> str:
    """Draws flat on a face: the top, the left side (along x) or the right side (back along y)."""
    axes = {
        "top": (ACROSS, DOWN, -ACROSS, DOWN),
        "left": (ACROSS, DOWN, 0, UP),
        "right": (ACROSS, -DOWN, 0, UP),
    }[kind]
    ox, oy = _at(x, y, z)
    return f'<g transform="matrix({" ".join(map(str, axes))} {_n(ox)} {_n(oy)})">{inner}</g>'


def _word(text: str, x: float, y: float, size: float) -> str:
    return f'<text x="{x}" y="{y}" font-size="{size}">{text}</text>'


def _marks(d: str, color: str = INK, width: float = 1, opacity: float = 1) -> str:
    return f'<path class="mm" d="{d}" stroke="{color}" stroke-width="{width}" opacity="{opacity}"/>'


def _bolts(*places: Point) -> str:
    return "".join(
        f'<circle cx="{x}" cy="{y}" r="1" fill="#8f7aa3" stroke="{INK}" stroke-width=".35"/>'
        for x, y in places
    )


def _part(name: str, inner: str, move: Point | None = None, shown: bool = True) -> str:
    where = f' transform="translate({_n(move[0])} {_n(move[1])})"' if move else ""
    hidden = "" if shown else ' display="none"'
    return f'<g data-part="{name}"{where}{hidden}>{inner}</g>'


def _cable(start: tuple[float, float, float], end: tuple[float, float, float]) -> str:
    (ax, ay), (bx, by) = _at(*start), _at(*end)
    d = f"M{_n(ax)} {_n(ay)}Q{_n((ax + bx) / 2)} {_n(max(ay, by) + 25)} {_n(bx)} {_n(by)}"
    return _marks(d, INK, 4.4) + _marks(d, SUN, 2.2)


def _card() -> str:
    paper = _face(
        "top",
        17,
        41,
        27.2,
        _marks("M-14-8.500h9", LILAC, 2.4)
        + _word("fix the login bug", 0, -1.5, 4.1)
        + f'<g data-part="done" opacity="0">{_marks("M-13 3h18M-13 6h24M-13 9h13", opacity=0.55)}</g>',
    )
    tick = _face("left", 10, 48, 36.2, _marks("M3 4.600l3 2.8 5-5", width=1.5))
    chip = _part("chip", _box(10, 34, 14, 14, 27.2, 9, SUN, tick), shown=False)
    return _box(0, 29, 34, 24, 25.6, 1.6, PAPER, paper, 2) + chip


def _skill(name: str, x: float, color: str, text: str, move: Point | None = None) -> str:
    label = (
        f'<rect x="1.6" y="2" width="10.8" height="5" rx="1" fill="{PAPER}" stroke="{INK}" stroke-width=".4"/>'
        + _word(text, 7, 5.7, 3.4)
        + _marks("M4 10h6", opacity=0.6)
    )
    return _part(
        name,
        _tube(x + 7, 41, 1.2, 57, 9, STEEL)
        + _box(x, 34, 14, 14, 44, 13, color, _face("left", x, 48, 57, label)),
        move,
    )


def _deck() -> str:
    rollers = "".join(
        f'<circle cx="{8 + i * 13.6:.1f}" cy="4.4" r="3" fill="{DARK}" stroke="{INK}" stroke-width=".5"/>'
        f'<circle cx="{8 + i * 13.6:.1f}" cy="4.4" r="1" fill="{STEEL}"/>'
        for i in range(19)
    )
    plates = "".join(
        f'<rect x="{x}" y="11" width="{w}" height="8.5" rx="1.6" fill="{color}" stroke="{INK}" stroke-width=".5"/>'
        + _bolts((x + 2.4, 15.2), (x + w - 2.4, 15.2))
        + _word(f"{n} {name}", x + w / 2, 17, 4.6)
        for n, ((name, color, _, _), (x, w)) in enumerate(
            zip(STOPS, ((12, 42), (74, 46), (140, 44), (204, 42)), strict=True), 1
        )
    )
    end = (
        _marks("M14 7v9M19 7v9M24 7v9M29 7v9M34 7v9", width=1.2, opacity=0.55)
        + _bolts((5, 4), (5, 17), (74, 4), (74, 17))
        + f'<circle cx="56" cy="11.5" r="4.6" fill="{SUN}" stroke="{INK}" stroke-width=".6"/>'
        + _marks("M56 8.400v3.4")
    )
    faces = _face("left", 0, 80, 24, rollers + plates) + _face("right", 264, 80, 24, end)
    slats = "".join(
        _path([_at(x, 25, 25.6), _at(x, 57, 25.6)], close=False) for x in range(5, 250, 10)
    )
    return (
        _box(4, 4, 256, 74, 0, 3, DARK)
        + _box(0, 0, 264, 80, 3, 21, DECK, faces, 4)
        + _box(3, 24, 258, 34, 24, 1.6, DARK)
        + _part("belt", _marks(slats, "#7d6494", 0.9, 0.7))
        + _box(2, 20, 260, 2.2, 24, 4.4, STEEL)
    )


def _stations() -> str:
    """The desk, the tower of the skills, the press and the back post of the gate."""
    screen = (
        f'<rect x="4" y="4" width="32" height="13" rx="1.5" fill="{INK}"/>'
        + _marks("M7 8h15M7 11h21M7 14h10", MINT, 1.1)
        + f'<circle cx="8" cy="22" r="1.7" fill="{CORAL}"/><circle cx="14" cy="22" r="1.7" fill="{SUN}"/>'
    )
    vents = _marks("M8 8h36M8 14h36M8 20h36M8 26h36", width=0.8, opacity=0.35) + _bolts(
        (4, 4), (48, 4), (4, 36), (48, 36)
    )
    dial = (
        f'<circle cx="14" cy="14" r="8" fill="{PAPER}" stroke="{INK}" stroke-width=".7"/>'
        + _marks("M8 14h1M19 14h1M14 8v1M9.8 9.800l.7.7M18.2 9.800l-.7.7", width=0.6)
        + _part("dial", _marks("M14 14V8.8", CORAL, 1.2))
        + _marks("M8 29h12M8 33h12M8 37h12", width=0.9, opacity=0.45)
    )
    return (
        _cable((48, 11, 40), (70, 10, 42))
        + _cable((122, 10, 44), (148, 10, 42))
        + _cable((176, 10, 44), (212, 14, 42))
        + _box(8, 4, 40, 14, 24, 27, LILAC, _face("left", 8, 18, 51, screen))
        + _tube(16, 10, 1.3, 51, 13, STEEL)
        + _tube(16, 10, 2.6, 64, 3, SUN)
        + _box(70, 3, 52, 14, 24, 40, DECK, _face("left", 70, 17, 64, vents))
        + _box(148, 3, 28, 15, 24, 44, PINK, _face("left", 148, 18, 68, dial))
        + _box(212, 10, 8, 8, 24, 46, MINT)
    )


def _heads() -> str:
    """What hangs over the belt: the arm of the skills and the press."""
    arm = (
        f'<rect x="-24" y="-15" width="48" height="26" rx="2" fill="none" stroke="{INK}" stroke-width=".7" opacity=".5"/>'
        + _word("three may fit", 0, 1, 6.2)
        + _bolts((-28, -19), (28, -19), (-28, 22), (28, 22))
    )
    head = _word("steps", 0, -4, 6.4) + _bolts((-13, -21), (13, -21), (-13, 21), (13, 21))
    ram = (
        _tube(162, 41, 4, 44, 24, STEEL)
        + _box(149, 29, 26, 24, 40, 4, DARK)
        + _box(151, 31, 22, 20, 37.5, 2.5, STEEL)
    )
    return (
        _box(64, 3, 64, 50, 66, 7, SUN, _face("top", 96, 26, 73, arm))
        + _part("ram", ram)
        + _box(146, 3, 32, 50, 68, 8, PINK, _face("top", 162, 28, 76, head))
        + _tube(162, 41, 6, 76, 5, STEEL)
    )


def _gate_front() -> str:
    """What stands before the belt, and the lamp."""
    sign = _word("check", 33.5, 6, 5.6) + _bolts((4, 4), (63, 4))
    post = _bolts((4, 5), (4, 41)) + _marks("M4 11v24", width=0.8, opacity=0.4)
    return (
        _box(2, 59.5, 260, 2.2, 24, 4.4, STEEL)
        + _box(212, 63, 8, 8, 24, 46, MINT, _face("left", 212, 71, 70, post))
        + _box(209, 7, 14, 67, 70, 8, MINT, _face("right", 223, 74, 78, sign))
        + _tube(216, 22, 3.6, 78, 2, DARK)
        + _part("wait", _tube(216, 22, 2.8, 80, 5, CORAL))
        + _part("pass", _tube(216, 22, 2.8, 80, 5, "#35d08a"), shown=False)
    )


def machine_svg() -> str:
    """The machine at rest: the request waits under the arm and a skill is on its way down."""
    along: Point = (79 * ACROSS, 79 * DOWN)
    stripes = _face(
        "right",
        217.5,
        62,
        56,
        _marks("M3 26l6-22M12 26l6-22M20 26l6-22M29 26l6-22M37 26l6-22", width=2.6, opacity=0.8),
    )
    shadow = _path(
        [_at(-4, 86, 0), _at(-4, 60, 0), _at(268, 4, 0), _at(276, 10, 0), _at(270, 92, 0)]
    )
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="10 44 770 512" font-family="Instrument Sans,Segoe UI,system-ui,sans-serif" '
        f'font-weight="650" fill="{INK}" text-anchor="middle"><style>.me{{fill:none;stroke:{INK};stroke-width:1.5;stroke-linejoin:round}}'
        ".mc,.mm{fill:none;stroke-linecap:round;stroke-linejoin:round}.mc{stroke-width:1.1}</style>"
        f'<path d="{shadow}" fill="#000" opacity=".25"/>'
        + _deck()
        + _stations()
        + _part("card", _card(), along)
        + _skill("skill-1", 68, LILAC, "plan")
        + _skill("skill-2", 89, SUN, "cause", (0, 20))
        + _skill("skill-3", 110, BLUE, "test")
        + _heads()
        + _part("door", _box(214.5, 19, 3, 43, 26, 30, "#fff3c9", stripes, 0.8))
        + _part("card-out", _card(), along, shown=False)
        + _gate_front()
        + "</svg>\n"
    )


def machine_section() -> str:
    """The band of the home page that shows the machine."""
    steps = "".join(
        f'<li><button type="button" disabled><b>{title}</b><span>{text}</span></button></li>'
        for _, _, title, text in STOPS
    )
    return (
        '<section class="band" id="how-it-works"><div class="wrap"><div class="top"><h2>How it works</h2>'
        "<p>From your request to a checked result.</p></div>"
        f'<div class="machine"><div class="machine-picture" role="img" aria-label="{ALT}">'
        '<img src="/machine.svg" width="770" height="512" loading="lazy" alt=""></div>'
        f'<button type="button" class="play" hidden>Play</button><ol>{steps}</ol></div></div></section>'
    )
