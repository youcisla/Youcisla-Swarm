"""Copies before an upgrade, restore, damage and interrupted work."""

import os
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from youcisla_swarm import approvals, audit_log
from youcisla_swarm.logging_db import (
    SCHEMA_VERSION,
    backup,
    init_db,
    log_execution,
    migrations,
    restore,
)
from youcisla_swarm.logging_db.connections import connect
from youcisla_swarm.policy import PolicyAction, evaluate

ROOT = Path(__file__).resolve().parent.parent


class BackupTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.db = self.root / "executions.db"
        self.add("first")

    def add(self, prompt):
        log_execution(
            self.db,
            skill_id="s",
            prompt=prompt,
            output="",
            tokens_used=1,
            duration_seconds=0.1,
            success=True,
        )

    def prompts(self, path=None):
        with closing(connect(path or self.db)) as conn:
            return [row[0] for row in conn.execute("SELECT prompt FROM executions ORDER BY id")]

    def set_version(self, version):
        with closing(connect(self.db)) as conn:
            conn.execute(
                "UPDATE schema_meta SET value = ? WHERE key = 'schema_version'", (str(version),)
            )

    def labels(self):
        return [row["label"] for row in backup.list_backups(self.db)]

    def damage(self):
        for suffix in ("-wal", "-shm"):
            self.db.with_name(self.db.name + suffix).unlink(missing_ok=True)
        size = self.db.stat().st_size
        with open(self.db, "r+b") as handle:
            handle.seek(100)
            handle.write(b"\xff" * (size - 100))

    def test_copy_and_restore(self):
        copy = backup.create(self.db)
        self.add("second")
        report = restore.restore(self.db, copy)
        self.assertEqual(self.prompts(), ["first"])
        self.assertEqual(self.prompts(Path(report["previous"])), ["first", "second"])
        self.assertFalse(report["previous_was_damaged"])

    @unittest.skipIf(os.name == "nt", "POSIX permissions")
    def test_a_copy_is_private(self):
        copy = backup.create(self.db)
        self.assertEqual(copy.stat().st_mode & 0o077, 0)
        self.assertEqual(copy.parent.stat().st_mode & 0o077, 0)

    def test_old_copies_are_removed_per_label(self):
        backup.create(self.db, "other")
        for _ in range(4):
            backup.create(self.db, keep=2)
        self.assertEqual(sorted(self.labels()), ["manual", "manual", "other"])

    def test_a_copy_while_another_process_writes(self):
        stop = threading.Event()

        def write():
            while not stop.is_set():
                self.add("more")

        thread = threading.Thread(target=write)
        thread.start()
        try:
            copies = [backup.create(self.db) for _ in range(3)]
        finally:
            stop.set()
            thread.join()
        for copy in copies:
            self.assertTrue(backup.check(copy)["ok"])

    def test_an_upgrade_keeps_the_old_database(self):
        self.set_version(SCHEMA_VERSION - 1)
        init_db(self.db)
        self.assertEqual(self.labels(), ["before-upgrade"])
        kept = backup.check(Path(backup.list_backups(self.db)[0]["path"]))
        self.assertEqual((kept["ok"], kept["schema_version"]), (True, SCHEMA_VERSION - 1))
        init_db(self.db)
        self.assertEqual(self.labels(), ["before-upgrade"])

    def test_no_copy_means_no_upgrade(self):
        self.set_version(SCHEMA_VERSION - 1)
        with (
            patch.object(backup.os, "replace", side_effect=OSError("disk full")),
            self.assertRaisesRegex(backup.BackupError, "not upgraded"),
        ):
            init_db(self.db)
        self.assertEqual(backup.check(self.db)["schema_version"], SCHEMA_VERSION - 1)
        self.assertEqual(list((self.root / "backups").iterdir()), [])

    def test_a_failed_upgrade_changes_no_data(self):
        self.set_version(SCHEMA_VERSION - 1)
        broken = [(SCHEMA_VERSION, "DELETE FROM executions"), (SCHEMA_VERSION, "NOT SQL")]
        with (
            patch.object(migrations, "MIGRATIONS", broken),
            self.assertRaises(sqlite3.OperationalError),
        ):
            init_db(self.db)
        self.assertEqual(self.prompts(), ["first"])
        self.assertEqual(backup.check(self.db)["schema_version"], SCHEMA_VERSION - 1)

    def test_two_upgrades_at_once(self):
        self.set_version(SCHEMA_VERSION - 1)
        errors = []

        def upgrade():
            try:
                init_db(self.db)
            except Exception as exc:
                errors.append(exc)

        threads = [threading.Thread(target=upgrade) for _ in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(errors, [])
        for row in backup.list_backups(self.db):
            self.assertEqual(backup.check(Path(row["path"]))["schema_version"], SCHEMA_VERSION - 1)

    def test_a_damaged_database_is_named_and_replaced(self):
        copy = backup.create(self.db)
        self.damage()
        self.assertFalse(backup.check(self.db)["ok"])
        with self.assertRaisesRegex(sqlite3.DatabaseError, "backup restore"):
            init_db(self.db)
        with self.assertRaises(backup.BackupError):
            backup.create(self.db)
        report = restore.restore(self.db, copy)
        self.assertEqual(self.prompts(), ["first"])
        self.assertTrue(report["previous_was_damaged"])
        self.assertTrue(Path(report["previous"]).exists())

    def test_a_bad_copy_is_refused_and_changes_nothing(self):
        bad = self.root / "bad.db"
        for content in (b"", b"text", self.db.read_bytes()[:5000]):
            bad.write_bytes(content)
            with self.subTest(len(content)), self.assertRaises(backup.BackupError):
                restore.restore(self.db, bad)
        self.assertEqual(self.prompts(), ["first"])

    def test_a_copy_from_a_newer_version_is_refused(self):
        self.set_version(SCHEMA_VERSION + 1)
        copy = backup.folder(self.db)
        copy.mkdir()
        with closing(connect(self.db)) as source, closing(connect(copy / "n.db")) as target:
            source.backup(target)
        self.set_version(SCHEMA_VERSION)
        with self.assertRaisesRegex(backup.BackupError, "newer"):
            restore.restore(self.db, copy / "n.db")

    def test_an_older_copy_is_upgraded(self):
        self.set_version(SCHEMA_VERSION - 1)
        copy = backup.create(self.db)
        self.set_version(SCHEMA_VERSION)
        self.assertEqual(restore.restore(self.db, copy)["schema_version"], SCHEMA_VERSION)
        self.assertEqual(backup.check(copy)["schema_version"], SCHEMA_VERSION - 1)

    def test_a_restore_keeps_the_audit_log_and_withdraws_approvals(self):
        action = PolicyAction("shell", "git push --force", {"workspace": str(self.root)})
        audit_log.append(self.db, "test", {"n": 1})
        approvals.record(self.db, action, evaluate(action), verdict="allow", source="me")
        copy = backup.create(self.db)
        audit_log.rotate(self.db)
        audit_log.append(self.db, "test", {"n": 2})
        self.assertTrue(restore.restore(self.db, copy)["audit_log_kept"])
        report = audit_log.verify(self.db)
        self.assertEqual((report["ok"], report["entries"]), (True, 4), report)
        self.assertEqual(approvals.list_answers(self.db)[0]["status"], "revoked")

    def test_a_locked_database_is_not_replaced(self):
        copy = backup.create(self.db)
        self.add("second")
        with closing(connect(self.db)) as other, patch.object(backup, "LOCK_SECONDS", 0.0):
            other.execute("BEGIN IMMEDIATE")
            with self.assertRaisesRegex(backup.BackupError, "in use"):
                restore.restore(self.db, copy)
            other.execute("ROLLBACK")
        self.assertEqual(self.prompts(), ["first", "second"])

    def test_a_process_killed_during_a_restore(self):
        copy = backup.create(self.db)
        self.add("second")
        for step in (1, 2, 3):  # safety copy, prepared file, live database
            code = (
                "import os, sys\nfrom pathlib import Path\n"
                "from youcisla_swarm.logging_db import restore\n"
                "real, calls = restore.copy_into, []\n"
                "def copy(source, target):\n"
                "    calls.append(1)\n"
                f"    if len(calls) == {step}: os._exit(9)\n"
                "    real(source, target)\n"
                "restore.copy_into = restore.create.__globals__['copy_into'] = copy\n"
                "restore.restore(Path(sys.argv[1]), Path(sys.argv[2]))\n"
            )
            result = subprocess.run(
                [sys.executable, "-c", code, str(self.db), str(copy)],
                cwd=ROOT,
                check=False,
                timeout=60,
            )
            with self.subTest(step):
                self.assertEqual(result.returncode, 9)
                self.assertEqual(self.prompts(), ["first", "second"])
                self.assertTrue(
                    all(
                        backup.check(Path(row["path"]))["ok"]
                        for row in backup.list_backups(self.db)
                    )
                )
        restore.restore(self.db, copy)
        self.assertEqual(self.prompts(), ["first"])


if __name__ == "__main__":
    unittest.main()
