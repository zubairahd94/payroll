"""Tests for SQLite schema creation, idempotency, constraints, and settings."""

from __future__ import annotations

import sqlite3

import pytest

from payroll_pro.config import COMPANY_NAME, MAX_EMPLOYEES
from payroll_pro.database.repositories import SettingsRepository
from payroll_pro.database.schema import (
    PHASE2_TABLES,
    PHASE3_TABLES,
    PHASE4_TABLES,
    PHASE5_TABLES,
    PHASE6_TABLES,
    REQUIRED_TABLES,
    get_schema_version,
    initialize_database,
)
from payroll_pro.services.container import AppContext


def test_schema_tables_and_idempotency(ctx: AppContext) -> None:
    assert ctx.paths.db_path.name == "payroll_pro.db"
    assert ctx.paths.db_path.exists()
    assert get_schema_version(ctx.db) == 6

    with ctx.db.connection() as conn:
        rows = conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
        tables = {str(r[0]) for r in rows}
        assert REQUIRED_TABLES.issubset(tables)
        assert PHASE2_TABLES.issubset(tables)
        assert PHASE3_TABLES.issubset(tables)
        assert PHASE4_TABLES.issubset(tables)
        assert PHASE5_TABLES.issubset(tables)
        assert PHASE6_TABLES.issubset(tables)

        fk_on = conn.execute("PRAGMA foreign_keys;").fetchone()[0]
        assert fk_on == 1

    # Calling initialize_database again must be completely safe and idempotent
    initialize_database(ctx.db)
    assert get_schema_version(ctx.db) == 6


def test_seed_roles_and_settings(ctx: AppContext) -> None:
    with ctx.db.connection() as conn:
        role_codes = {
            str(r[0]) for r in conn.execute("SELECT code FROM roles").fetchall()
        }
        assert role_codes == {"ADMIN", "PAYROLL_MANAGER", "DATA_ENTRY", "VIEWER"}

        settings = SettingsRepository().get_all(conn)
        assert settings["company_name"] == COMPANY_NAME
        assert settings["max_employees"] == str(MAX_EMPLOYEES)
        assert settings["salary_period_type"] == "Calendar Month"


def test_username_case_insensitive_uniqueness(ctx: AppContext) -> None:
    ctx.auth.setup_initial_admin(
        username="AdminUser",
        full_name="Admin One",
        password="Password@1!",
        confirm_password="Password@1!",
    )
    with pytest.raises(sqlite3.IntegrityError):
        with ctx.db.transaction() as conn:
            role_id = conn.execute("SELECT id FROM roles WHERE code = 'VIEWER'").fetchone()[0]
            conn.execute(
                """
                INSERT INTO users (
                    username, full_name, password_hash, role_id,
                    is_active, must_change_password, created_at, updated_at
                ) VALUES ('adminuser', 'Dup', 'hash', ?, 1, 0, '2027-01-01', '2027-01-01')
                """,
                (role_id,),
            )


def test_integrity_check_reports_ok(ctx: AppContext) -> None:
    ok, msg = ctx.db.check_integrity()
    assert ok is True
    assert msg == "ok"
