"""The home page makes claims about skills, the policy, the CLI and the installer.
These tests compare each claim with the real thing."""

from __future__ import annotations

import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest
from click.testing import CliRunner

from youcisla_swarm.catalog import parse_document
from youcisla_swarm.cli import cli

ROOT = Path(__file__).resolve().parent.parent


def _load(name: str, path: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


home = _load("site_home", "scripts/site_home.py")
site = _load("gen_site_data", "scripts/gen-site-data.py")
demo = _load("gen_map_demo", "scripts/gen-map-demo.py")
SKILLS = [
    {"id": path.parent.name, "body": parse_document(path.read_text(encoding="utf-8"))[1]}
    for path in sorted((ROOT / "skills").glob("*/*/SKILL.md"))
]


@pytest.mark.parametrize("verdict,kind,value,_reason", home.VERDICTS)
def test_shown_verdicts_are_what_the_gate_answers(verdict, kind, value, _reason, tmp_path):
    flag = "--text" if kind == "text" else "--value"
    args = ["gate", "--kind", kind, flag, value, "--workspace", str(tmp_path)]
    result = CliRunner().invoke(cli, args)
    assert result.output.startswith(verdict + ":"), result.output


def test_shown_commands_exist():
    assert {name for name, _ in home.RUNTIME} <= set(cli.commands)
    assert "eval" in cli.commands and "gate" in cli.commands


def test_every_skill_is_in_exactly_one_group():
    assert sum(len(members) for _, _, members in home.grouped(SKILLS)) == len(SKILLS)


def test_a_new_or_removed_skill_stops_the_build():
    with pytest.raises(SystemExit, match="new-skill"):
        home.grouped([*SKILLS, {"id": "new-skill", "body": ""}])
    with pytest.raises(SystemExit, match=SKILLS[0]["id"]):
        home.grouped(SKILLS[1:])


def _matches(request: str) -> list[str]:
    skills, _ = site.load_records()
    scores = home.find_skills(skills).scores(request)
    return sorted(scores, key=lambda sid: (-scores[sid], sid))


@pytest.mark.parametrize("request_text,skill", home.EXAMPLES)
def test_offered_requests_find_their_skill_first(request_text, skill):
    assert _matches(request_text)[0] == skill


def test_the_page_finds_the_same_skills_as_the_runtime():
    requests = [text for text, _ in home.EXAMPLES] + [
        "The tests pass but I don't believe it",
        "Stop my agent before it spends too much money",
        "Write a plan before touching the code",
        "What is the capital of France?",
        "constructor __proto__ toString",
        "",
    ]
    script = """
      global.window = {};
      require(process.argv[1]); require(process.argv[2]);
      const ask = JSON.parse(process.argv[3]);
      console.log(JSON.stringify(ask.map((text) => window.findSkills(text).map((s) => s.id))));
    """
    files = [str(ROOT / "web" / name) for name in ("finder-data.js", "finder.js")]
    result = subprocess.run(
        ["node", "-e", script, *files, json.dumps(requests)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    answers = json.loads(result.stdout)
    for request, found in zip(requests[:8], answers[:8], strict=True):
        assert found and found == _matches(request)[: len(found)], request
    assert answers[8:] == [[], [], []]


def test_the_finder_knows_every_skill():
    skills, _ = site.load_records()
    text = home.finder_data(skills, site.render_inline)
    data = json.loads(text[text.index("{") : text.rindex("}") + 1])
    assert [row["id"] for row in data["skills"]] == [skill["id"] for skill in skills]


def test_tool_choices_are_installer_targets():
    listing = subprocess.run(
        ["node", str(ROOT / "scripts/install.js"), "--list"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    ).stdout
    targets = set(re.findall(r"^  ([a-z-]+) +\u2713", listing, re.M))
    assert {key for key, _, _ in site.ADAPTERS} == targets


def test_shown_repo_map_answers_are_current():
    stored = json.loads(home.MAP_DEMO.read_text(encoding="utf-8"))
    assert stored == demo.record(), "run python scripts/gen-map-demo.py"


def test_the_shown_work_map_is_what_the_plugin_draws():
    script = str(ROOT / "scripts/gen-work-map-demo.mjs")
    result = subprocess.run(
        ["node", script, "--print"], capture_output=True, text=True, encoding="utf-8", check=True
    )
    stored = json.loads(home.WORK_MAP_DEMO.read_text(encoding="utf-8"))
    assert json.loads(result.stdout) == stored, "run node scripts/gen-work-map-demo.mjs"


def _sessions() -> list[dict]:
    script = (
        "import { SESSIONS, mapAt, place } from './web/session.js';"
        "console.log(JSON.stringify(SESSIONS.map((s) => ({ ...s, places: s.steps.map(place), "
        "done: mapAt(s, 999).turn }))))"
    )
    command = ["node", "--input-type=module", "-e", script]
    run = subprocess.run(
        command, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", check=True
    )
    return json.loads(run.stdout)


def test_the_sample_sessions_match_the_page_and_the_catalog():
    sessions = _sessions()
    assert tuple((s["id"], s["name"]) for s in sessions) == home.SESSIONS
    page = home._work_map("https://example.com", "")
    assert f">{sessions[0]['prompt']}</p>" in page
    areas = set(re.findall(r'data-area="(\w+)"', home._scene()))
    ids = {skill["id"] for skill in SKILLS}
    assert len(areas) == 12
    for session in sessions:
        used = {place["area"] for place in session["places"]}
        assert used <= areas
        assert {p["label"] for p in session["places"] if p["area"] == "skills"} <= ids
        assert max(step["at"] + step["takes"] for step in session["steps"]) <= session["ends"]


def test_the_site_runs_the_same_work_map_code_as_the_plugin():
    for name in ("state.js", "draw.js", "picture.js"):
        shown, real = ROOT / "web/workmap" / name, ROOT / "hooks/workmap" / name
        assert shown.read_text(encoding="utf-8") == real.read_text(encoding="utf-8")


def test_the_film_can_be_put_together(tmp_path):
    script = str(ROOT / "film/make.py")
    subprocess.run([sys.executable, script, str(tmp_path)], check=True, capture_output=True)
    page = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert page.count('class="spot"') == 12 and "<!-- " not in page


def test_first_sentence():
    assert home.first_sentence("Plan first. Then act.") == "Plan first."
    assert home.first_sentence("Use when caching: build a key. More.") == "Build a key."
    assert home.first_sentence("It didn''t run. More.") == "It didn't run."


def test_page_body_starts_at_the_second_heading_level():
    body = site.render_body("# Title\n\n## Part\n\n- [ ] Done\n")
    assert "Title" not in body
    assert "<h2" in body and "<h3" not in body
    assert '<li class="check">Done' in body
