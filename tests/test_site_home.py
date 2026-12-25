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


sys.path.insert(0, str(ROOT / "scripts"))
home = _load("site_home", "scripts/site_home.py")
features = home.site_features
site = _load("gen_site_data", "scripts/gen-site-data.py")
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


def test_shown_verdicts_in_the_gate_scene_are_the_listed_ones():
    listed = {(verdict, value) for verdict, _, value, _ in home.VERDICTS}
    assert set(features.GATE) <= listed


def test_shown_code_search_answer_is_real():
    shop = str(ROOT / "data/demo-shop")
    result = CliRunner().invoke(cli, ["code", "find", "login", "--path", shop])
    assert features.FOUND in result.output, result.output


def test_shown_strategy_is_what_the_command_answers(tmp_path):
    config = tmp_path / "config.toml"
    models = 'fast_model = "claude-haiku-5-5"\ndeep_model = "claude-opus-5-5"\n'
    config.write_text("[adaptive]\nenabled = true\n" + models, encoding="utf-8")
    for prompt, effort, words in features.STRATEGY:
        args = ["--config", str(config), "strategy", "show", prompt]
        output = CliRunner().invoke(cli, args).output
        assert f"effort {effort}" in output, output
        assert ("haiku" in output) == (words == "Fast model")
        assert ("Asks for a plan" in output) == ("plan first" in words)


def test_the_features_name_real_commands_tools_and_pages():
    rows = (*features.GROUPS, features.SESSIONS)
    listed = [feature for group in rows for feature in group.features]
    for feature in listed:
        if feature.command and not feature.command.startswith("/"):
            assert feature.command in cli.commands
        if feature.page:
            assert (ROOT / "docs" / feature.page).is_file()
    assert set(features.TOOLS) <= {name.split(" (")[0] for _, name, _ in site.ADAPTERS}
    mcp = (ROOT / "docs/mcp.md").read_text(encoding="utf-8")
    for _, tool in features.ASKS:
        assert f"| `{tool}` |" in mcp


def _work_map(*words: str) -> str:
    done = subprocess.run(
        ["node", str(ROOT / "hooks/workmap/cli.js"), *words, "demo"],
        capture_output=True,
        check=True,
        encoding="utf-8",
    )
    return done.stdout


def test_the_recap_scene_says_what_the_recap_says():
    told = _work_map("recap")
    for title, lines in features.RECAP:
        part = told.split(f"\n{title}\n")[1].split("\n\n")[0]
        for line in lines:
            assert line in part


def test_the_agents_scene_shows_the_agents_of_the_demo():
    told = re.findall(
        r"^\S Agents +\d+\. (.+?)  [ ▬]*\d+s\n(.+)$", _work_map("agents"), re.MULTILINE
    )
    assert [(task, "failed" in work) for task, work in told] == [
        (task, failed) for task, _, _, failed in features.CREW
    ]


def test_the_gif_scene_names_the_real_button_and_file():
    page = (ROOT / "hooks/workmap/replay-gif.js").read_text(encoding="utf-8")
    button, name = features.GIF
    assert f">{button}</button>" in page and f"download: '{name}'" in page


def test_the_work_map_row_names_real_subcommands():
    docs = (ROOT / "docs/work-map.md").read_text(encoding="utf-8")
    for feature in features.SESSIONS.features:
        assert f"| `{feature.command}` |" in docs


def test_the_features_use_the_groups_and_colors_of_the_work_map():
    colors = [color for color, _ in home._map_look()[0]]
    shown = [group.color for group in features.GROUPS]
    assert [group.name for group in features.GROUPS] == list(home._RIM)
    assert shown == colors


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


def _poses(*times: float) -> list[dict]:
    script = (
        "import { poseAt } from './web/machine.js';"
        f"console.log(JSON.stringify({list(times)}.map(poseAt)))"
    )
    command = ["node", "--input-type=module", "-e", script]
    return json.loads(subprocess.run(command, cwd=ROOT, capture_output=True, check=True).stdout)


def test_the_machine_shows_the_skill_the_work_and_the_check_in_order():
    script = (ROOT / "web/machine.js").read_text(encoding="utf-8")
    stops = json.loads(re.search(r"STOPS = (\[.*?\])", script).group(1))
    assert [pose["step"] for pose in _poses(*stops)] == [0, 1, 2, 3]
    for pose in _poses(*(tenth / 10 for tenth in range(120))):
        # The request leaves the skills only with a skill, and passes the door only when it is open.
        assert pose["along"] <= 79 or pose["isTaken"]
        assert not 181 < pose["along"] < 217 or (pose["hasPassed"] and pose["door"] > 10)


def test_the_machine_script_and_the_picture_have_the_same_parts_and_scale():
    machine = home.machine_section.__globals__
    script = (ROOT / "web/machine.js").read_text(encoding="utf-8")
    drawn = set(re.findall(r'data-part="([\w-]+)"', machine["machine_svg"]()))
    quoted = set(re.findall(r'parts\["([\w-]+)"\]|parts\.(\w+)|data-part="(\w+)"', script))
    used = {name for names in quoted for name in names if name}
    assert used | {"card", "card-out"} <= drawn
    assert f"ACROSS = {machine['ACROSS']}, DOWN = {machine['DOWN']}, UP = {machine['UP']}" in script
    assert home.machine_section().count("<li>") == 4


def test_the_film_can_be_put_together(tmp_path):
    script = str(ROOT / "film/make.py")
    subprocess.run([sys.executable, script, str(tmp_path)], check=True, capture_output=True)
    page = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert page.count('class="spot"') == 12 and "<!-- " not in page
    page = (tmp_path / "features.html").read_text(encoding="utf-8")
    assert page.count("feature-row") == 5 and "<!-- " not in page


def test_first_sentence():
    assert home.first_sentence("Plan first. Then act.") == "Plan first."
    assert home.first_sentence("Use when caching: build a key. More.") == "Build a key."
    assert home.first_sentence("It didn''t run. More.") == "It didn't run."


def test_page_body_starts_at_the_second_heading_level():
    body = site.render_body("# Title\n\n## Part\n\n- [ ] Done\n")
    assert "Title" not in body
    assert "<h2" in body and "<h3" not in body
    assert '<li class="check">Done' in body
