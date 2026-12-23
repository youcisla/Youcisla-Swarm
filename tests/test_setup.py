"""The setup page, the mode switch and what is known about each coding tool."""

import dataclasses
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from click.testing import CliRunner

from youcisla_swarm import __version__, capabilities, config, setup_report
from youcisla_swarm.cli import cli
from youcisla_swarm.config import Config, ScopeConfig
from youcisla_swarm.indexer import build_index, invalidate_cache, write_index
from youcisla_swarm.scope import ExecutionScope, check

ROOT = Path(__file__).resolve().parent.parent
MARKER = ".youcisla-swarm-installed.json"


class SetupCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.addCleanup(invalidate_cache)
        self.home = Path(temp.name) / "home"
        self.project = Path(temp.name) / "project"
        self.home.mkdir()
        self.project.mkdir()
        no_command = patch.object(setup_report.shutil, "which", return_value=None)
        no_command.start()
        self.addCleanup(no_command.stop)

    def skill(self, root: Path, name: str, text: str = "ours") -> None:
        (root / name).mkdir(parents=True, exist_ok=True)
        (root / name / "SKILL.md").write_text(text, encoding="utf-8")

    def install(self, folder: str, *names: str, version: str = __version__) -> Path:
        root = self.home / folder
        for name in names:
            self.skill(root, name)
        (root / MARKER).write_text(
            json.dumps({"skills": list(names), "version": version}), encoding="utf-8"
        )
        return root


class ToolTests(SetupCase):
    def test_only_tools_that_were_set_up_or_found_are_listed(self):
        self.assertEqual(setup_report.tools(self.home), [])
        self.install(".claude/skills", "a", "b", version="0.1.0")
        (row,) = setup_report.tools(self.home)
        self.assertEqual((row["tool"], row["skills"], row["current"]), ("claude-code", 2, False))

    def test_the_shared_folder_counts_for_the_tool_that_was_set_up(self):
        root = self.install(".agents/skills", "a")
        self.assertEqual(len(setup_report.tools(self.home)), 2)
        state = self.home / ".config" / "youcisla-swarm" / "install-state.json"
        state.parent.mkdir(parents=True)
        state.write_text(json.dumps({"roots": {str(root): ["zed"]}}), encoding="utf-8")
        self.assertEqual([row["tool"] for row in setup_report.tools(self.home)], ["zed"])

    def test_a_damaged_record_is_not_an_error(self):
        root = self.install(".claude/skills", "a")
        for text in ("{", "[]", '{"skills": 3}'):
            (root / MARKER).write_text(text, encoding="utf-8")
            setup_report.tools(self.home)
            self.assertEqual(setup_report.clashes(self.home, self.project, ["claude-code"]), [])

    @unittest.skipUnless(shutil.which("node"), "needs Node")
    def test_the_folders_match_the_installer(self):
        environment = {**os.environ, "HOME": str(self.home), "USERPROFILE": str(self.home)}
        done = subprocess.run(
            ["node", str(ROOT / "scripts" / "install.js"), "--status", "--json"],
            env=environment,
            cwd=self.project,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=True,
        )
        roots = {
            tool["harness"]: Path(tool["roots"][0])
            for tool in json.loads(done.stdout)["tools"]
            if tool["harness"] != "claude-project"
        }
        ours = {name: self.home / places[0] for name, places in setup_report.SKILL_DIRS.items()}
        self.assertEqual(ours, roots)


class ClashTests(SetupCase):
    def found(self, *hosts):
        return setup_report.clashes(self.home, self.project, list(hosts))

    def test_another_text_under_the_same_name_is_reported(self):
        self.install(".cursor/skills", "a", "b", "c")
        shared = self.home / ".agents" / "skills"
        self.skill(shared, "a", "ours")
        self.skill(shared, "b", "theirs")
        self.skill(shared, "unrelated", "theirs")
        self.skill(self.project / ".cursor" / "skills", "c", "the project's")
        first, second = self.found("cursor")
        self.assertEqual((first["skills"], first["where"]), (["b"], str(shared)))
        self.assertEqual(second["skills"], ["c"])

    def test_a_plugin_with_the_same_skills_is_reported(self):
        self.install(".claude/skills", "a", "b")
        plugin = self.home / "plugin"
        self.skill(plugin / "skills" / "core", "a")
        (plugin / ".claude-plugin").mkdir()
        (plugin / ".claude-plugin" / "plugin.json").write_text('{"skills": ["./skills/core"]}')
        listed = self.home / ".claude" / "plugins" / "installed_plugins.json"
        listed.parent.mkdir(parents=True)
        listed.write_text(
            json.dumps({"plugins": {"x@y": [{"installPath": str(plugin)}], "z": [None]}})
        )
        (clash,) = self.found("claude-code")
        self.assertEqual((clash["kind"], clash["skills"]), ("twice", ["a"]))
        self.assertIn("x@y", clash["where"])

    def test_a_project_in_the_home_folder_is_not_a_clash(self):
        self.install(".claude/skills", "a")
        self.assertEqual(setup_report.clashes(self.home, self.home, ["claude-code"]), [])


class ModeTests(SetupCase):
    def config(self, text: str) -> Config:
        path = self.home / "config.toml"
        path.write_text(text, encoding="utf-8")
        return Config.load(path)

    def test_one_line_changes_and_the_rest_stays(self):
        for before in (
            "# mine\n[scope] # limits\naudit = true\n\n[memory]\nenabled = true\n",
            "[core]\ntoken_budget = 5\n",
            "[scope]\nmodel_calls = true # why\n[memory]\nmax_tokens = 7\n",
            "",
            "[scope]",
        ):
            with self.subTest(before):
                cfg = self.config(before)
                path = setup_report.set_model_calls(cfg, False)
                changed = Config.load(path)
                self.assertFalse(changed.scope.model_calls)
                self.assertEqual(
                    dataclasses.replace(changed, scope=ScopeConfig()),
                    dataclasses.replace(cfg, scope=ScopeConfig()),
                )
                self.assertEqual(changed.scope.audit, cfg.scope.audit)
                setup_report.set_model_calls(changed, True)
                self.assertEqual(Config.load(path).scope, cfg.scope)

    def test_a_file_that_cannot_be_changed_safely_is_left_alone(self):
        text = "scope = { audit = true }\n"
        cfg = self.config(text)
        with self.assertRaises(setup_report.ModeError):
            setup_report.set_model_calls(cfg, False)
        self.assertEqual(cfg.config_path.read_text(encoding="utf-8"), text)

    def test_assisted_refuses_every_model_call(self):
        cfg = self.config("[scope]\nmodel_calls = false\n[planner]\nrerank_enabled = true\n")
        scope = ExecutionScope.from_config(cfg.scope)
        self.assertIn("model calls are off", check(scope, "a", ["m"], None) or "")
        self.assertIn("model calls are off", check(scope.narrow(), "a", ["m"], None) or "")
        self.assertFalse(cfg.planner.rerank_enabled)
        self.assertIsNone(check(ExecutionScope.from_config(ScopeConfig()), "a", ["m"], None))


class CommandTests(SetupCase):
    def run_cli(self, *args, code=0):
        with (
            patch.object(Path, "home", return_value=self.home),
            patch.object(config, "CONFIG_PATH", self.home / "config.toml"),
        ):
            result = CliRunner().invoke(
                cli, ["--config", str(self.home / "config.toml"), *args], obj={}
            )
        self.assertEqual(result.exit_code, code, result.output)
        return result.output

    def test_the_page_leads_to_a_working_setup(self):
        self.assertIn("Install the skills", self.run_cli("setup"))
        self.install(".claude/skills", "api-design", version="0.1.0")
        self.assertIn("Update the skills", self.run_cli("setup"))
        self.install(".claude/skills", "api-design")
        self.assertIn("youcisla-swarm init", self.run_cli("setup"))
        index = self.home / "index.json"
        write_index(build_index(ROOT / "skills"), index)
        (self.home / "config.toml").write_text(
            f"[core]\nindex_path = {json.dumps(str(index))}\ntoken_budget = 7\n", encoding="utf-8"
        )
        page = self.run_cli("setup")
        self.assertIn("Next: nothing", page)
        self.assertIn("Changed: core.token_budget = 7", page)
        self.assertIn("Mode: managed", page)
        self.assertIn("Mode: assisted", self.run_cli("setup", "--mode", "assisted"))
        found = json.loads(self.run_cli("setup", "--json"))
        self.assertEqual((found["mode"], found["first_task"]["ok"]), ("assisted", True))
        self.assertIn("scope.model_calls", found["switches"]["off"])


class VersionTests(unittest.TestCase):
    def test_the_versions_match_the_page(self):
        page = (ROOT / "docs" / "harness-compatibility.md").read_text(encoding="utf-8")
        listed = set(re.findall(r"^\| [^|]+ \| (\d[\d.]+) \| 41 \|$", page, re.MULTILINE))
        self.assertEqual({version for _, version in capabilities.COMMANDS.values()}, listed)
        self.assertLessEqual(set(capabilities.COMMANDS), set(capabilities.HOSTS))
        self.assertEqual(capabilities.host("claude-code")["verified"], "loaded")
        self.assertEqual(capabilities.host("zed")["verified"], "files")

    def test_a_tool_is_asked_for_its_version(self):
        def ask(code):
            real = subprocess.run
            with (
                patch.object(capabilities.shutil, "which", return_value="tool"),
                patch.object(
                    capabilities.subprocess,
                    "run",
                    lambda command, **options: real([sys.executable, "-c", code], **options),
                ),
            ):
                return capabilities.installed_version("codex", timeout=5)

        self.assertEqual(ask("print('codex-cli 0.180.0')"), "0.180.0")
        self.assertIsNone(ask("print('no number')"))
        self.assertIsNone(ask("print('1.2.3'); raise SystemExit(1)"))
        self.assertIsNone(capabilities.installed_version("zed"))


if __name__ == "__main__":
    unittest.main()
