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


def test_jobs_name_real_skills_and_match_the_stylesheet():
    known = {skill["id"] for skill in SKILLS}
    css = (ROOT / "web/styles.css").read_text(encoding="utf-8")
    for number, (_, ids) in enumerate(home.JOBS, 1):
        assert set(ids) <= known
        assert f'[value="{number}"]:checked) [data-job="{number}"]' in css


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
    css = (ROOT / "web/styles.css").read_text(encoding="utf-8")
    for number in range(1, len(stored["answers"]) + 1):
        assert f'[value="{number}"]:checked) [data-query="{number}"]' in css
        assert f'[value="{number}"]:checked) .hit{number} ' in css


def test_the_map_shows_every_skill_and_every_link():
    skills, _ = site.load_records()
    stage = home.map_stage(skills)
    data = json.loads(re.search(r'id="map-data">(.*?)</script>', stage, re.S)[1])
    assert {row["id"]: row["links"] for row in data} == {s["id"]: s["deps"] for s in skills}
    assert home.MAP_START in {row["id"] for row in data}
    text = home.map_list(skills)
    for skill in skills:
        assert text.count(f'"/skills/{skill["id"]}"') == 1 + sum(
            skill["id"] in other["deps"] for other in skills
        )
    islands = re.search(r"var ISLANDS = \[(.*)\];", (ROOT / "web/scene.js").read_text("utf-8"))[1]
    assert len(re.findall(r"\[[^\[\]]+\]", islands)) == len(home.GROUPS)


def test_first_sentence():
    assert home.first_sentence("Plan first. Then act.") == "Plan first."
    assert home.first_sentence("Use when caching: build a key. More.") == "Build a key."
    assert home.first_sentence("It didn''t run. More.") == "It didn't run."


def test_page_body_starts_at_the_second_heading_level():
    body = site.render_body("# Title\n\n## Part\n\n- [ ] Done\n")
    assert "Title" not in body
    assert "<h2" in body and "<h3" not in body
    assert '<li class="check">Done' in body
