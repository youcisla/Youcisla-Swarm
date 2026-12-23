"""The guided tour shows real output, calls no model and changes nothing."""

from __future__ import annotations

from pathlib import Path

import pytest
from click.testing import CliRunner

from youcisla_swarm import tour
from youcisla_swarm.cli import cli

EXPECTED = {
    2: ("allow:", "confirm: force-push"),
    3: ("risk high",),
    4: ("Wrote job.json", "waves"),
    5: ("app/cart.py:1-2", "app/checkout.py:5"),
    6: ("active", "Error: refused"),
    7: ("ignore-instructions",),
    8: ("tasks",),
}


@pytest.fixture
def run(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    config = tmp_path / "config.toml"
    config.write_text(f'[core]\nindex_path = "{(tmp_path / "none.json").as_posix()}"\n', "utf-8")
    return lambda *args: CliRunner().invoke(cli, ["--config", str(config), "tour", *args])


def test_every_stop_shows_its_feature_and_changes_nothing(run, tmp_path):
    before = sorted(tmp_path.rglob("*"))
    result = run("--no-pause")
    assert result.exit_code == 0, result.output
    parts = result.output.split(f" of {len(tour.STOPS)}  ")[1:]
    assert len(parts) == len(tour.STOPS)
    for number, words in EXPECTED.items():
        for word in words:
            assert word in parts[number - 1], parts[number - 1]
    # The key is shown as refused, never in full.
    assert tour.FAKE_KEY not in result.output
    unexpected = [line for line in result.output.splitlines() if "Error" in line]
    assert unexpected == ["  Error: refused by the github-token rule"]
    assert "Usage:" not in result.output
    assert sorted(tmp_path.rglob("*")) == before


def test_the_router_says_what_to_install_when_there_is_no_skill(run):
    assert "youcisla-swarm-install" in run("--stop", "1").output


def test_one_stop_and_the_list(run):
    assert run("--stop", "5").output.count("$ youcisla-swarm") == 2
    listed = run("--list").output.splitlines()
    assert len(listed) == len(tour.STOPS)
    assert run("--stop", "99").exit_code == 2


def test_no_stop_can_spend_money(tmp_path: Path):
    stage = tour.Stage(tmp_path)
    config = (stage.home / ".config" / "youcisla-swarm" / "config.toml").read_text("utf-8")
    assert "model_calls = false" in config
    used = {command[0] for stop in tour.STOPS for command in stop.commands}
    assert not used & {"run", "execute", "eval", "compare", "optimize", "consult", "rejudge"}
