"""Create-or-migrate entry point and schema version bookkeeping."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from .connections import connect
from .schema import MIGRATIONS, SCHEMA, SCHEMA_VERSION


def _stored_version(conn: sqlite3.Connection) -> int:
    row = conn.execute("SELECT value FROM schema_meta WHERE key = 'schema_version'").fetchone()
    return int(row[0]) if row else 0


def _set_version(conn: sqlite3.Connection, version: int) -> None:
    conn.execute(
        "INSERT INTO schema_meta(key, value) VALUES ('schema_version', ?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (str(version),),
    )


class DatabaseDamaged(sqlite3.DatabaseError):
    """The file is not a readable database."""


def init_db(db_path: Path) -> None:
    """Create or migrate the database, and say what to do when it is damaged."""
    try:
        _init_db(db_path)
    except sqlite3.OperationalError:
        raise  # locked, read-only or full: the file itself is fine
    except sqlite3.DatabaseError as exc:
        raise DatabaseDamaged(
            f"{db_path} is damaged ({exc}). Put a copy back with `youcisla-swarm backup restore`"
        ) from exc


def _copy_before_upgrade(conn: sqlite3.Connection, db_path: Path) -> bool:
    """Keep a copy of the old database. False when another process upgraded it.

    The write lock stops another upgrade from starting while the copy is made.
    """
    from .backup import before_upgrade

    conn.execute("BEGIN IMMEDIATE")
    try:
        has_meta = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='schema_meta'"
        ).fetchone()
        if has_meta and _stored_version(conn) >= SCHEMA_VERSION:
            return False
        before_upgrade(db_path, SCHEMA_VERSION)
        return True
    finally:
        conn.execute("ROLLBACK")


def upgrade_copy(db_path: Path) -> None:
    """Migrate a file that is itself a copy, without copying it once more."""
    _init_db(db_path, copy_first=False)


def _init_db(db_path: Path, *, copy_first: bool = True) -> None:
    """Additive only; refuses future versions.

    A current database is accepted after one SELECT: ordinary reads never
    rewrite schema metadata. WAL is enabled when this call creates the file;
    existing databases keep their journal mode.
    """
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = connect(db_path, isolation_level=None)
    try:
        has_meta = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='schema_meta'"
        ).fetchone()
        stored = _stored_version(conn) if has_meta else 0
        if stored > SCHEMA_VERSION:
            raise RuntimeError(
                f"database schema version {stored} is newer than supported "
                f"{SCHEMA_VERSION}; upgrade youcisla-swarm"
            )
        if stored == SCHEMA_VERSION:
            return
        fresh = (
            conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='executions'"
            ).fetchone()
            is None
        )
        if copy_first and not fresh and not _copy_before_upgrade(conn, db_path):
            return

        conn.executescript(SCHEMA)
        try:
            conn.execute("BEGIN IMMEDIATE")
            if fresh:
                _set_version(conn, SCHEMA_VERSION)
            else:
                for version, sql in MIGRATIONS:
                    if version <= stored:
                        continue
                    try:
                        conn.execute(sql)
                    except sqlite3.OperationalError as exc:
                        message = str(exc).lower()
                        if (
                            "duplicate column name" not in message
                            and "already exists" not in message
                        ):
                            raise
                _set_version(conn, SCHEMA_VERSION)
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
        if fresh:
            try:  # Local files benefit; network filesystems may not support WAL.
                conn.execute("PRAGMA journal_mode=WAL")
            except sqlite3.DatabaseError:
                pass
    finally:
        conn.close()
