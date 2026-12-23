"""Everything that worked under the old product name still works."""

import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from youcisla_swarm import paths

ROOT = Path(__file__).resolve().parent.parent


class OldNameTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name)
        self.old = self.home / ".config" / "agent-foundry"
        self.new = self.home / ".config" / "youcisla-swarm"

    def _old_install(self):
        self.old.mkdir(parents=True)
        (self.old / "config.toml").write_text(
            '[core]\nindex_path = "~/.config/agent-foundry/skills-index.json"\n', encoding="utf-8"
        )
        (self.old / "skills-index.json").write_text("{}", encoding="utf-8")
        with closing(sqlite3.connect(self.old / "executions.db")) as conn, conn:
            conn.execute("CREATE TABLE executions (id INTEGER, output_ref TEXT)")
            conn.execute("INSERT INTO executions VALUES (1, ?)", (str(self.old / "spill" / "a"),))
            conn.execute("INSERT INTO executions VALUES (2, '/elsewhere/b')")

    def test_new_variable_wins_over_the_old_one(self):
        with patch.dict(os.environ, {"AGENT_FOUNDRY_PROBE": "old"}):
            self.assertEqual(paths.env("PROBE"), "old")
            with patch.dict(os.environ, {"YOUCISLA_SWARM_PROBE": "new"}):
                self.assertEqual(paths.env("PROBE"), "new")
        self.assertEqual(paths.env("PROBE", "default"), "default")

    def test_old_folder_is_used_until_it_is_moved(self):
        self.assertEqual(paths.config_dir(self.home), self.new)
        self._old_install()
        self.assertEqual(paths.config_dir(self.home), self.old)
        paths.migrate(self.home)
        self.assertEqual(paths.config_dir(self.home), self.new)

    def test_migrate_moves_everything_and_updates_paths(self):
        self._old_install()
        planned = paths.migrate(self.home, dry_run=True)
        self.assertTrue(self.old.is_dir())
        self.assertEqual(paths.migrate(self.home), planned)
        self.assertFalse(self.old.exists())
        text = (self.new / "config.toml").read_text(encoding="utf-8")
        self.assertIn("~/.config/youcisla-swarm/skills-index.json", text)
        with closing(sqlite3.connect(self.new / "executions.db")) as conn:
            refs = [row[0] for row in conn.execute("SELECT output_ref FROM executions")]
        self.assertEqual(refs, [str(self.new / "spill" / "a"), "/elsewhere/b"])
        self.assertEqual(paths.migrate(self.home), [])

    def test_migrate_refuses_when_unsafe_and_changes_nothing(self):
        self._old_install()
        (self.old / "daemon.pid").write_text(str(os.getpid()), encoding="utf-8")
        with self.assertRaisesRegex(paths.MigrationError, "daemon"):
            paths.migrate(self.home)
        (self.old / "daemon.pid").unlink()
        self.new.mkdir()
        with self.assertRaisesRegex(paths.MigrationError, "already exists"):
            paths.migrate(self.home)
        self.assertTrue((self.old / "config.toml").is_file())

    def test_migrate_command_rebuilds_the_index(self):
        self._old_install()
        config = self.old / "config.toml"
        config.write_text(
            config.read_text(encoding="utf-8") + f"skills_dir = '{ROOT / 'skills' / 'core'}'\n",
            encoding="utf-8",
        )
        env = {**os.environ, "HOME": str(self.home), "USERPROFILE": str(self.home)}
        env.pop("XDG_CONFIG_HOME", None)
        run = subprocess.run(
            [sys.executable, "-m", "youcisla_swarm", "migrate"],
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("verify-first", (self.new / "skills-index.json").read_text(encoding="utf-8"))

    def test_old_import_returns_the_same_modules(self):
        code = (
            "import agent_foundry, agent_foundry.config as old, youcisla_swarm.config as new;"
            "from agent_foundry.logging_db import init_db;"
            "import youcisla_swarm.logging_db as db;"
            "assert old is new and init_db is db.init_db and agent_foundry.__version__;"
            "assert new.__spec__.name == 'youcisla_swarm.config'"
        )
        for command in (["-c", code], ["-m", "agent_foundry.cli", "--help"]):
            run = subprocess.run(
                [sys.executable, *command],
                cwd=ROOT / "compat" / "agent-foundry-runtime",
                env={**os.environ, "PYTHONPATH": str(ROOT)},
                capture_output=True,
                text=True,
                timeout=120,
                check=False,
            )
            self.assertEqual(run.returncode, 0, run.stderr)

    def test_installer_record_is_found_under_both_names(self):
        old = self.home / ".agent-foundry-installed.json"
        new = self.home / ".youcisla-swarm-installed.json"
        self.assertEqual(paths.marker_path(self.home), new)
        old.write_text("{}", encoding="utf-8")
        self.assertEqual(paths.marker_path(self.home), old)
        new.write_text("{}", encoding="utf-8")
        self.assertEqual(paths.marker_path(self.home), new)


if __name__ == "__main__":
    unittest.main()
