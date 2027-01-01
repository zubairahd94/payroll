"""Database schema creation, migrations, and initial seed data."""

from __future__ import annotations

import sqlite3

from payroll_pro.config import (
    COMPANY_NAME,
    CURRENT_PHASE,
    DEPLOYMENT_MODE,
    MAX_EMPLOYEES,
    SALARY_PERIOD_TYPE,
)
from payroll_pro.database.connection import DatabaseManager
from payroll_pro.exceptions import DatabaseError
from payroll_pro.security.permissions import (
    PERMISSION_DEFINITIONS,
    ROLE_DEFINITIONS,
    ROLE_PERMISSION_MATRIX,
)
from payroll_pro.time_utils import utc_now_iso

LATEST_SCHEMA_VERSION = 1

REQUIRED_TABLES: frozenset[str] = frozenset(
    {
        "schema_migrations",
        "roles",
        "permissions",
        "role_permissions",
        "users",
        "audit_logs",
        "app_settings",
        "backup_history",
    }
)

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version      INTEGER PRIMARY KEY,
    description  TEXT NOT NULL,
    applied_at   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS roles (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    code         TEXT NOT NULL UNIQUE,
    name         TEXT NOT NULL,
    description  TEXT NOT NULL,
    is_system    INTEGER NOT NULL DEFAULT 1 CHECK (is_system IN (0, 1)),
    created_at   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS permissions (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    code         TEXT NOT NULL UNIQUE,
    name         TEXT NOT NULL,
    module       TEXT NOT NULL,
    description  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS role_permissions (
    role_id        INTEGER NOT NULL,
    permission_id  INTEGER NOT NULL,
    PRIMARY KEY (role_id, permission_id),
    FOREIGN KEY (role_id) REFERENCES roles(id) ON DELETE CASCADE,
    FOREIGN KEY (permission_id) REFERENCES permissions(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS users (
    id                     INTEGER PRIMARY KEY AUTOINCREMENT,
    username               TEXT NOT NULL UNIQUE COLLATE NOCASE,
    full_name              TEXT NOT NULL,
    password_hash          TEXT NOT NULL,
    role_id                INTEGER NOT NULL,
    is_active              INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    must_change_password   INTEGER NOT NULL DEFAULT 0 CHECK (must_change_password IN (0, 1)),
    failed_login_attempts  INTEGER NOT NULL DEFAULT 0,
    locked_until           TEXT,
    last_login_at          TEXT,
    password_changed_at    TEXT,
    created_by             INTEGER,
    created_at             TEXT NOT NULL,
    updated_at             TEXT NOT NULL,
    FOREIGN KEY (role_id) REFERENCES roles(id),
    FOREIGN KEY (created_by) REFERENCES users(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS audit_logs (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp       TEXT NOT NULL,
    actor_user_id   INTEGER,
    actor_username  TEXT NOT NULL,
    action          TEXT NOT NULL,
    entity_type     TEXT,
    entity_id       TEXT,
    status          TEXT NOT NULL,
    details_json    TEXT,
    FOREIGN KEY (actor_user_id) REFERENCES users(id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_audit_logs_timestamp ON audit_logs(timestamp DESC);
CREATE INDEX IF NOT EXISTS idx_audit_logs_action ON audit_logs(action);
CREATE INDEX IF NOT EXISTS idx_audit_logs_actor ON audit_logs(actor_username);
CREATE INDEX IF NOT EXISTS idx_users_role_active ON users(role_id, is_active);

CREATE TABLE IF NOT EXISTS app_settings (
    key         TEXT PRIMARY KEY,
    value       TEXT NOT NULL,
    updated_at  TEXT NOT NULL,
    updated_by  INTEGER,
    FOREIGN KEY (updated_by) REFERENCES users(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS backup_history (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    file_name         TEXT NOT NULL,
    file_path         TEXT NOT NULL,
    backup_type       TEXT NOT NULL,
    size_bytes        INTEGER NOT NULL,
    sha256            TEXT NOT NULL,
    integrity_status  TEXT NOT NULL,
    created_by        INTEGER,
    created_at        TEXT NOT NULL,
    notes             TEXT,
    FOREIGN KEY (created_by) REFERENCES users(id) ON DELETE SET NULL
);
"""


def _seed_roles_and_permissions(conn: sqlite3.Connection, now: str) -> None:
    for code, name, description in ROLE_DEFINITIONS:
        conn.execute(
            """
            INSERT INTO roles (code, name, description, is_system, created_at)
            VALUES (?, ?, ?, 1, ?)
            ON CONFLICT(code) DO UPDATE SET
                name = excluded.name,
                description = excluded.description
            """,
            (code, name, description, now),
        )

    for perm in PERMISSION_DEFINITIONS:
        conn.execute(
            """
            INSERT INTO permissions (code, name, module, description)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(code) DO UPDATE SET
                name = excluded.name,
                module = excluded.module,
                description = excluded.description
            """,
            (perm.code, perm.name, perm.module, perm.description),
        )

    role_rows = conn.execute("SELECT id, code FROM roles").fetchall()
    role_ids = {str(r["code"]): int(r["id"]) for r in role_rows}

    perm_rows = conn.execute("SELECT id, code FROM permissions").fetchall()
    perm_ids = {str(p["code"]): int(p["id"]) for p in perm_rows}

    for role_code, granted_codes in ROLE_PERMISSION_MATRIX.items():
        role_id = role_ids[role_code]
        for perm_code in granted_codes:
            perm_id = perm_ids[perm_code]
            conn.execute(
                """
                INSERT OR IGNORE INTO role_permissions (role_id, permission_id)
                VALUES (?, ?)
                """,
                (role_id, perm_id),
            )


def _seed_default_settings(conn: sqlite3.Connection, now: str) -> None:
    defaults = {
        "company_name": COMPANY_NAME,
        "salary_period_type": SALARY_PERIOD_TYPE,
        "deployment_mode": DEPLOYMENT_MODE,
        "max_employees": str(MAX_EMPLOYEES),
        "app_phase": str(CURRENT_PHASE),
        "last_backup_at": "",
        "last_backup_file": "",
    }
    for key, value in defaults.items():
        conn.execute(
            """
            INSERT OR IGNORE INTO app_settings (key, value, updated_at, updated_by)
            VALUES (?, ?, ?, NULL)
            """,
            (key, value, now),
        )


def initialize_database(db: DatabaseManager) -> None:
    """Create schema tables idempotently and seed baseline RBAC & company settings."""
    now = utc_now_iso()
    try:
        with db.connection() as conn:
            conn.executescript(_SCHEMA_SQL)
        with db.transaction() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO schema_migrations (version, description, applied_at)
                VALUES (?, ?, ?)
                """,
                (1, "Phase 1 foundation: roles, permissions, users, audit_logs, settings, backup_history", now),
            )
            _seed_roles_and_permissions(conn, now)
            _seed_default_settings(conn, now)
    except sqlite3.Error as exc:
        raise DatabaseError(f"Failed to initialize database schema: {exc}") from exc


def get_schema_version(db: DatabaseManager) -> int:
    try:
        with db.connection() as conn:
            row = conn.execute("SELECT COALESCE(MAX(version), 0) AS v FROM schema_migrations").fetchone()
            return int(row["v"]) if row else 0
    except sqlite3.Error as exc:
        raise DatabaseError(f"Failed to read schema version: {exc}") from exc
