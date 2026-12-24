"""What search engines, link previews and AI assistants read about the site.

Titles, short descriptions, structured data, the sitemap, llms.txt and the
install guides. The facts in a guide come from docs/harness-compatibility.md, so
a guide cannot claim more than that file does.
"""

from __future__ import annotations

import html
import json
import re
from collections.abc import Callable, Iterable
from pathlib import Path

SITE_NAME = "Youcisla Swarm"
#: Proves to Google Search Console who owns the site. Google checks it again later, so keep it.
GOOGLE_VERIFICATION = "PKTJUsIuD-8LB-XFJ5vHnDJuKQ6sIAqdGKIv0d8Tlhg"
TITLE_MAX = 65
DESCRIPTION_MAX = 160
#: The first release whose installer knows --uninstall and --rollback.
UNDO_SINCE = (0, 8, 1)
#: Installs and updates. `@latest`, because npx may run an older copy that it kept.
NPX = "npx --yes --package @youcisla/youcisla-swarm@latest youcisla-swarm-install"

#: Tools with a guide: installer target, name, address, name in the compatibility
#: tables, own check command, and what is particular about the tool (trusted HTML).
GUIDES: tuple[dict[str, str], ...] = (
    {
        "target": "claude-code",
        "name": "Claude Code",
        "row": "Claude Code",
        "loaded": "Claude Code (user and project)",
        "check": "",
        "note": (
            "<h2>Only the skills</h2>"
            "<p>This copies the skills without the plugin, so there are no agents and no work "
            "map.</p>{skills}"
            "<p>To get the plugin later, run the first command again. It replaces the copies.</p>"
            "<h2>Only for one project</h2>"
            "<p>Run this in the project folder. The skills go into <code>.claude/skills/</code>, "
            "so you can commit them for your team.</p>{project}"
        ),
    },
    {
        "target": "codex",
        "name": "Codex CLI",
        "row": "Codex CLI",
        "loaded": "Codex CLI",
        "check": "codex debug prompt-input hello",
        "note": (
            "<h2>A folder that other tools share</h2>"
            "<p>Codex reads <code>~/.agents/skills/</code>. Cursor, Gemini CLI, OpenCode, Kimi, "
            "OpenClaw and Zed read that folder too, so this one install can be enough for "
            "all of them.</p>"
        ),
    },
    {
        "target": "cursor",
        "name": "Cursor",
        "row": "Cursor",
        "loaded": "",
        "check": "",
        "note": (
            "<h2>Skills and rules are different things</h2>"
            "<p>Cursor rules are <code>.mdc</code> files in <code>.cursor/rules/</code>. Skills "
            "are folders with a <code>SKILL.md</code> file. The installer adds skills and leaves "
            "your own rules as they are.</p>"
        ),
    },
    {
        "target": "gemini-cli",
        "name": "Gemini CLI",
        "row": "Gemini CLI",
        "loaded": "Gemini CLI",
        "check": "gemini skills list --all",
        "note": (
            "<h2>You do not need an extension</h2>"
            "<p>The skills load without an extension. If you add one of your own, use "
            "<code>gemini extensions install</code>: Gemini CLI ignores extension folders that "
            "were only copied into place.</p>"
        ),
    },
    {
        "target": "opencode",
        "name": "OpenCode",
        "row": "OpenCode",
        "loaded": "OpenCode",
        "check": "opencode debug skill",
        "note": (
            "<h2>Already installed for another tool?</h2>"
            "<p>OpenCode also reads <code>~/.agents/skills/</code> and "
            "<code>~/.claude/skills/</code>. If you installed the skills for Codex or Claude "
            "Code, look at the list first. They may already be there.</p>"
        ),
    },
)

_AGENTS = (
    "<h2>The agents{map}</h2><p>The same command adds three agents: <code>af-planner</code>, "
    "<code>af-orchestrator</code> and <code>af-critic</code>.</p>"
)
_MAP = (
    _AGENTS.format(map=" and the work map")
    + "<p>It also adds the hooks of the work map to <code>{file}</code>, next to your own. {trust}Open a "
    f"second terminal to watch the map:</p><pre><code>{NPX.rsplit('-', 1)[0]}-map</code></pre>"
    "<p>It keeps the names, times and results of steps from the last 10 sessions on your "
    "computer. Add <code>--skills-only</code> to the install command to leave all of this out.</p>"
)
#: What each tool gets besides the skills.
EXTRAS = {
    "codex": _MAP.format(
        file="~/.codex/hooks.json", trust="Codex asks you to trust them: type <code>/hooks</code>. "
    ),
    "cursor": _MAP.format(file="~/.cursor/hooks.json", trust=""),
    "gemini-cli": _MAP.format(file="~/.gemini/settings.json", trust="Restart Gemini CLI. "),
    "opencode": _AGENTS.format(map=""),
}

STARTERS = (
    "plan-before-code",
    "verify-first",
    "read-before-build",
    "api-design",
    "session-closeout",
)


# ---------------------------------------------------------------------------
# Titles and descriptions
# ---------------------------------------------------------------------------
def meta_description(text: str) -> str:
    """Whole sentences up to the length a result page shows, else a cut at a word."""
    text = " ".join(text.replace("''", "'").split())
    if len(text) <= DESCRIPTION_MAX:
        return text
    kept = ""
    for sentence in re.split(r"(?<=[.!?])\s", text):
        longer = (kept + " " + sentence).strip()
        if len(longer) > DESCRIPTION_MAX:
            break
        kept = longer
    if len(kept) >= 70:
        return kept
    return text[: DESCRIPTION_MAX - 1].rsplit(" ", 1)[0].rstrip(",;:—- ") + "…"


def skill_title(name: str) -> str:
    title = f"{name} skill for Claude Code, Codex and Cursor"
    return title if len(title) <= TITLE_MAX else f"{name} skill for AI coding assistants"


def guide_path(target: str) -> str:
    return "/guides/" + target


# ---------------------------------------------------------------------------
# Structured data
# ---------------------------------------------------------------------------
def json_ld(nodes: list[dict]) -> str:
    """One script block. `<` is escaped, so no text can close the script."""
    if not nodes:
        return ""
    text = json.dumps(
        {"@context": "https://schema.org", "@graph": nodes},
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return '<script type="application/ld+json">' + text.replace("<", "\\u003c") + "</script>\n"


def breadcrumbs(base: str, trail: Iterable[tuple[str, str]]) -> dict:
    return {
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": i, "name": name, "item": base + path}
            for i, (name, path) in enumerate(trail, 1)
        ],
    }


def home_nodes(
    base: str, *, description: str, repo_url: str, npm_url: str, version: str | None
) -> list[dict]:
    """No rating or review: we have none, and an invented one breaks Google's rules."""
    publisher = {
        "@type": "Organization",
        "@id": base + "/#publisher",
        "name": "youcisla",
        "url": "https://github.com/youcisla",
        "logo": base + "/apple-touch-icon.png",
    }
    software = {
        "@type": "SoftwareApplication",
        "@id": base + "/#software",
        "name": SITE_NAME,
        "url": base + "/",
        "description": description,
        "applicationCategory": "DeveloperApplication",
        "operatingSystem": "Windows, macOS, Linux",
        "offers": {"@type": "Offer", "price": "0", "priceCurrency": "USD"},
        "license": "https://opensource.org/license/mit",
        "downloadUrl": npm_url,
        "image": base + "/social-preview.png",
        "sameAs": [repo_url, npm_url],
        "publisher": {"@id": base + "/#publisher"},
    }
    if version:
        software["softwareVersion"] = version
    site = {
        "@type": "WebSite",
        "@id": base + "/#website",
        "name": SITE_NAME,
        "alternateName": "youcisla-swarm",
        "url": base + "/",
        "inLanguage": "en",
        "publisher": {"@id": base + "/#publisher"},
    }
    film = {
        "@type": "VideoObject",
        "name": "Youcisla Swarm: from request to proof",
        "description": "One request, the skills that fit it, three agents at work, and a map that "
        "shows what failed.",
        "url": base + "/#film",
        "contentUrl": base + "/film.mp4",
        "thumbnailUrl": base + "/film.jpg",
        "uploadDate": "2026-12-23T00:00:00Z",
        "duration": "PT28S",
        "publisher": {"@id": base + "/#publisher"},
    }
    return [site, publisher, software, film]


def list_nodes(base: str, title: str, items: list[tuple[str, str]]) -> list[dict]:
    return [
        {
            "@type": "CollectionPage",
            "name": title,
            "url": base + "/catalog",
            "isPartOf": {"@id": base + "/#website"},
            "mainEntity": {
                "@type": "ItemList",
                "numberOfItems": len(items),
                "itemListElement": [
                    {"@type": "ListItem", "position": i, "name": name, "url": base + path}
                    for i, (name, path) in enumerate(items, 1)
                ],
            },
        }
    ]


def article_nodes(
    base: str,
    *,
    title: str,
    description: str,
    path: str,
    trail: list[tuple[str, str]],
    license_id: str = "",
) -> list[dict]:
    article = {
        "@type": "TechArticle",
        "headline": title,
        "description": description,
        "url": base + path,
        "image": base + "/social-preview.png",
        "inLanguage": "en",
        "isPartOf": {"@id": base + "/#website"},
        "author": {
            "@type": "Organization",
            "name": "youcisla",
            "url": "https://github.com/youcisla",
        },
    }
    if license_id:
        article["license"] = "https://spdx.org/licenses/" + license_id + ".html"
    return [article, breadcrumbs(base, [*trail, (title, path)])]


# ---------------------------------------------------------------------------
# Install guides
# ---------------------------------------------------------------------------
def _table(text: str, heading: str) -> dict[str, list[str]]:
    """The first table under a heading, by its first cell."""
    part = re.split(rf"^#+ {re.escape(heading)}$", text, maxsplit=1, flags=re.M)
    if len(part) != 2:
        raise SystemExit(f"publication aborted: no section {heading!r} in harness-compatibility.md")
    rows: dict[str, list[str]] = {}
    for line in part[1].splitlines():
        if line.startswith("|"):
            cells = [cell.strip() for cell in line.strip("|").split("|")]
            rows[cells[0]] = cells[1:]
        elif rows:
            break
    return rows


def guide_facts(document: Path) -> dict[str, dict[str, str]]:
    text = document.read_text(encoding="utf-8")
    roots = _table(text, "Discovery matrix")
    loaded = _table(text, "Loading in the real tools")
    checked = re.search(r"Checked by hand on (\w+) on (\d{4}-\d\d-\d\d)", text)
    facts = {}
    for guide in GUIDES:
        if guide["row"] not in roots or (guide["loaded"] and guide["loaded"] not in loaded):
            raise SystemExit(f"publication aborted: no compatibility row for {guide['name']}")
        row = roots[guide["row"]]
        fact = {"global": row[0], "project": row[1], "instructions": row[2], "proof": ""}
        if guide["loaded"] and checked:
            version, count = loaded[guide["loaded"]]
            fact["proof"] = (
                f"On {checked[2]} we installed the skills on {checked[1]} and {guide['name']} "
                f"{version} listed all {count}. We have not checked Windows or macOS."
            )
        facts[guide["target"]] = fact
    return facts


def guide_title(name: str) -> str:
    return f"{name} skills: how to install and check them"


def guide_description(name: str) -> str:
    return (
        f"Add free, open source agent skills to {name} with one command. See which folder they "
        "go in, how to check that they loaded and how to remove them."
    )


def guide_main(
    guide: dict[str, str],
    fact: dict[str, str],
    *,
    skills: list[dict],
    plugin: str,
    code: Callable[[str, str], str],
    inline: Callable[[str], str],
    first_sentence: Callable[[str], str],
    version: str,
) -> str:
    """The body under the page title. `code` renders a command with a copy button."""
    name, target = guide["name"], guide["target"]
    by_id = {skill["id"]: skill for skill in skills}
    install = f"{NPX} --harness={target}"
    note = guide["note"]
    is_plugin = "{skills}" in note
    if is_plugin:
        note = note.replace("{skills}", code(f"{install} --skills-only", "guide-skills")).replace(
            "{project}", code(f"{NPX} --harness=claude-project", "guide-project")
        )
    check = (
        f"<p>Ask {name} for its list of skills:</p>" + code(guide["check"], "guide-check")
        if guide["check"]
        else f"<p>Restart {name}. The folder must hold one folder for each skill:</p>"
        + code("ls " + fact["global"].split(",")[0].strip("` "), "guide-check")
    )
    proof = fact["proof"] or (
        f"We test that the files land in the right folder. We have not yet checked inside {name} "
        "that it lists them, because that needs an account."
    )
    starters = "".join(
        f'<li><a href="/skills/{i}">{i}</a>: '
        f"{html.escape(first_sentence(by_id[i]['description']))}</li>"
        for i in STARTERS
    )
    if tuple(int(part) for part in version.split("-")[0].split(".")) >= UNDO_SINCE:
        undo = (
            "<p>Run the install command again to update. <code>--rollback</code> puts the "
            "previous version back.</p>"
            + code(f"{install} --uninstall", "guide-remove")
            + "<p>This removes what the installer wrote. Files that you made or edited stay.</p>"
        )
    else:
        undo = (
            "<p>Run the install command again to update. To remove everything the installer "
            "added:</p>"
            + code(f"{install} --uninstall", "guide-remove")
            + "<p>Files that you made or edited stay.</p>"
        )
    note += EXTRAS.get(guide["target"], "")
    others = ", ".join(
        f'<a href="{guide_path(other["target"])}">{other["name"]}</a>'
        for other in GUIDES
        if other is not guide
    )
    folders = (
        "<h2>Where the skills go</h2><p>Each skill is a folder with a <code>SKILL.md</code> file."
        f'</p><table class="data-table"><tbody><tr><th scope="row">All projects</th><td>'
        f'{inline(fact["global"])}</td></tr><tr><th scope="row">One project</th><td>'
        f'{inline(fact["project"])}</td></tr><tr><th scope="row">Instruction files</th><td>'
        f"{inline(fact['instructions'])}</td></tr></tbody></table>"
    )
    loaded = f"<h2>Check that they loaded</h2>{check}<p>{html.escape(proof)}</p>"
    if is_plugin:
        steps = (
            "<h2>Install or update</h2><p>This installs the plugin with everything: the skills, the "
            "agents and the live work map. It also updates an older version, replaces the plugin "
            "under its old name, and removes copied skills. You need Node.js 22.14 or newer. Run "
            "it in a terminal:</p>"
            + code(install, "guide-install")
            + "<p>Without a terminal, type these in Claude Code, one at a time:</p>"
            + code(plugin, "guide-plugin")
            + f"<p>Restart {name} and start a new session. The map opens by itself when there is "
            "room, and <code>/work-map</code> opens or closes it.</p>"
            "<h2>Check that it loaded</h2><p>The list must show <code>youcisla-swarm</code> as "
            "enabled:</p>"
            + code("claude plugin list", "guide-check")
            + f"<p>{html.escape(proof)}</p>"
            + note
            + folders
        )
        undo = (
            "<p>To update, run the install command again and restart Claude Code. To remove it:</p>"
            + code("claude plugin uninstall youcisla-swarm", "guide-remove")
        )
    else:
        steps = (
            "<h2>Install</h2><p>You need Node.js 22.14 or newer. Run this in a terminal:</p>"
            + code(install, "guide-install")
            + "<p>To see what it would write without changing anything, add <code>--dry-run</code>. "
            f"Restart {name} afterwards.</p>" + folders + loaded + note
        )
    return (
        steps + "<h2>Skills to try first</h2>"
        f'<ul>{starters}</ul><p><a href="/catalog">See all skills</a>.</p>'
        "<h2>Update or remove</h2>"
        + undo
        + f"<h2>Other tools</h2><p>Guides for {others}. The installer supports more tools: "
        '<a href="/architecture#roots">see all folders</a>.</p>'
    )


# ---------------------------------------------------------------------------
# Sitemap and llms.txt
# ---------------------------------------------------------------------------
def sitemap(base: str, routes: Iterable[str]) -> str:
    """Without dates: search engines ignore dates that change on every build."""
    entries = "".join(f"  <url>\n    <loc>{base}{route}</loc>\n  </url>\n" for route in routes)
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + entries + "</urlset>\n"
    )


def llms_txt(
    intro: str, base: str, skills: list[dict], first_sentence: Callable[[str], str]
) -> str:
    """The hand-written scripts/llms-intro.md, then links to every guide and skill."""
    guides = "\n".join(
        f"- [Install in {g['name']}]({base}{guide_path(g['target'])}): folders, command, check, removal"
        for g in GUIDES
    )
    listed = "\n".join(
        f"- [{s['name']}]({base}/skills/{s['id']}): {first_sentence(s['description'])}"
        for s in skills
    )
    return f"{intro.rstrip()}\n\n## Install guides\n\n{guides}\n\n## Skills\n\n{listed}\n"
