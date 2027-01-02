"""Tests for Phase 1 (v1) -> Phase 2 (v2) database migration & seed integrity."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from payroll_pro.database.connection import DatabaseManager
from payroll_pro.database.schema import (
    PHASE2_TABLES,
    _SCHEMA_SQL,
    _seed_default_settings,
    _seed_roles_and_permissions,
    get_schema_version,
    initialize_database,
)


def test_migrate_v1_database_preserves_existing_records(tmp_path: Path) -> None:
    db_path = tmp_path / "payroll_pro.db"
    db = DatabaseManager(db_path)

    # Simulate an existing Phase 1 (v1) database with a user and audit entry
    with db.connection() as conn:
        conn.executescript(_SCHEMA_SQL)
    with db.transaction() as conn:
        conn.execute(
            "INSERT INTO schema_migrations (version, description, applied_at) VALUES (1, 'Phase 1', '2027-01-01T00:00:00+00:00')"
        )
        _seed_roles_and_permissions(conn, "2027-01-01T00:00:00+00:00")
        _seed_default_settings(conn, "2027-01-01T00:00:00+00:00")
        role_id = conn.execute("SELECT id FROM roles WHERE code = 'ADMIN'").fetchone()[0]
        conn.execute(
            """
            INSERT INTO users (
                username, full_name, password_hash, role_id,
                is_active, must_change_password, created_at, updated_at
            ) VALUES ('legacy_admin', 'Legacy Admin', 'scrypt$dummy', ?, 1, 0, '2027-01-01', '2027-01-01')
            """,
            (role_id,),
        )
        conn.execute(
            """
            INSERT INTO audit_logs (
                timestamp, actor_user_id, actor_username, action, status, details_json
            ) VALUES ('2027-01-01T00:00:00+00:00', 1, 'legacy_admin', 'INITIAL_ADMIN_CREATED', 'SUCCESS', '{}')
            """
        )

    assert get_schema_version(db) == 1

    # Run migrations (v1 -> v2 -> v3 -> v4 -> v5 -> v6)
    initialize_database(db)
    assert get_schema_version(db) == 6

    with db.connection() as conn:
        tables = {str(r[0]) for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        assert PHASE2_TABLES.issubset(tables)

        # Phase 1 data preserved verbatim
        user = conn.execute("SELECT username, full_name FROM users WHERE username = 'legacy_admin'").fetchone()
        assert user is not None and user["full_name"] == "Legacy Admin"
        audit_cnt = conn.execute("SELECT COUNT(*) FROM audit_logs").fetchone()[0]
        assert audit_cnt == 1

        # Predefined categories & payment modes seeded
        cats = {str(r[0]) for r in conn.execute("SELECT name FROM employee_categories").fetchall()}
        assert cats == {"ESI", "PF", "ESI + PF", "Non"}

        modes = {str(r[0]) for r in conn.execute("SELECT name FROM payment_modes").fetchall()}
        assert modes == {"Cash", "Bank"}

        # Excluded Phase 3+ / restricted columns must NOT exist on employees table
        emp_cols = {str(r[1]) for r in conn.execute("PRAGMA table_info(employees)").fetchall()}
        for forbidden in ("bank_account", "account_number", "ifsc", "salary", "photo_path", "document_path"):
            assert forbidden not in emp_cols

        phase_setting = conn.execute("SELECT value FROM app_settings WHERE key = 'app_phase'").fetchone()[0]
        assert phase_setting == "7"

    # Re-running migration stays idempotent (no duplicates)
    initialize_database(db)
    with db.connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM employee_categories").fetchone()[0] == 4
        assert conn.execute("SELECT COUNT(*) FROM payment_modes").fetchone()[0] == 2


def test_restore_v1_backup_auto_migrates_to_v2(ctx, admin_session, tmp_path: Path) -> None:
    # Build a minimal Phase 1 backup DB
    v1_file = tmp_path / "phase1_backup.db"
    v1_db = DatabaseManager(v1_file)
    with v1_db.connection() as conn:
        conn.executescript(_SCHEMA_SQL)
    with v1_db.transaction() as conn:
        conn.execute(
            "INSERT INTO schema_migrations (version, description, applied_at) VALUES (1, 'Phase 1', '2027-01-01')"
        )
        _seed_roles_and_permissions(conn, "2027-01-01")
        _seed_default_settings(conn, "2027-01-01")

    ctx.backups.restore_backup(admin_session, v1_file)
    assert get_schema_version(ctx.db) == 6
    assert ctx.db.check_integrity() == (True, "ok")
    with ctx.db.connection() as conn:
        cats = {str(r[0]) for r in conn.execute("SELECT name FROM employee_categories").fetchall()}
        assert cats == {"ESI", "PF", "ESI + PF", "Non"}
