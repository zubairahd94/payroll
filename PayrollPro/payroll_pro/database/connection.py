"""SQLite connection management for payroll_pro.db."""

from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from payroll_pro.exceptions import DatabaseError


class DatabaseManager:
    """Manages SQLite connections, PRAGMAs, and transactions."""

    def __init__(self, db_path: Path | str) -> None:
        self.db_path = Path(db_path)

    def ensure_parent_dir(self) -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)

    def connect(self) -> sqlite3.Connection:
        """Open a configured SQLite connection with foreign keys and WAL enabled."""
        try:
            self.ensure_parent_dir()
            conn = sqlite3.connect(str(self.db_path), timeout=10.0)
            if os.name != "nt" and self.db_path.exists():
                try:
                    os.chmod(self.db_path, 0o600)
                except OSError:
                    pass
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA foreign_keys = ON;")
            conn.execute("PRAGMA busy_timeout = 5000;")
            conn.execute("PRAGMA journal_mode = WAL;")
            conn.execute("PRAGMA synchronous = NORMAL;")
            return conn
        except sqlite3.Error as exc:
            raise DatabaseError(f"Failed to connect to database '{self.db_path}': {exc}") from exc

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        """Yield a connection and close it safely on exit."""
        conn = self.connect()
        try:
            yield conn
        finally:
            conn.close()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Yield a connection wrapped in an explicit atomic transaction."""
        conn = self.connect()
        try:
            conn.execute("BEGIN IMMEDIATE;")
            yield conn
            conn.commit()
        except Exception:
            if conn.in_transaction:
                conn.rollback()
            raise
        finally:
            conn.close()

    def check_integrity(self) -> tuple[bool, str]:
        """Run SQLite PRAGMA integrity_check on the live database."""
        if not self.db_path.exists():
            return False, "Database file does not exist."
        try:
            with self.connection() as conn:
                rows = conn.execute("PRAGMA integrity_check;").fetchall()
                messages = [str(row[0]) for row in rows]
                if messages == ["ok"]:
                    return True, "ok"
                return False, "; ".join(messages)
        except (sqlite3.Error, DatabaseError) as exc:
            return False, str(exc)

    def file_size_bytes(self) -> int:
        if not self.db_path.exists():
            return 0
        try:
            return self.db_path.stat().st_size
        except OSError:
            return 0
