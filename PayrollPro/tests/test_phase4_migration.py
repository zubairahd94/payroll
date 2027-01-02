"""Tests for Phase 3 (v3) -> Phase 4 (v4) database migration & default settings."""

from __future__ import annotations

from pathlib import Path

from payroll_pro.database.connection import DatabaseManager
from payroll_pro.database.schema import (
    PHASE4_TABLES,
    _MIGRATION_V2_SQL,
    _MIGRATION_V3_SQL,
    _SCHEMA_SQL,
    _seed_default_settings,
    _seed_phase2_masters,
    _seed_phase3_defaults,
    _seed_roles_and_permissions,
    get_schema_version,
    initialize_database,
)


def test_migrate_v3_to_v4_preserves_data_and_has_no_hardcoded_hours_or_rates(tmp_path: Path) -> None:
    db_path = tmp_path / "payroll_pro.db"
    db = DatabaseManager(db_path)

    with db.connection() as conn:
        conn.executescript(_SCHEMA_SQL)
        conn.executescript(_MIGRATION_V2_SQL)
        conn.executescript(_MIGRATION_V3_SQL)
    with db.transaction() as conn:
        conn.execute("INSERT INTO schema_migrations VALUES (1, 'P1', '2027-01-01')")
        conn.execute("INSERT INTO schema_migrations VALUES (2, 'P2', '2027-01-01')")
        conn.execute("INSERT INTO schema_migrations VALUES (3, 'P3', '2027-01-01')")
        _seed_roles_and_permissions(conn, "2027-01-01")
        _seed_default_settings(conn, "2027-01-01")
        _seed_phase2_masters(conn, "2027-01-01")
        _seed_phase3_defaults(conn, "2027-01-01")
        conn.execute(
            "INSERT INTO departments (name, description, is_active, created_at, updated_at) "
            "VALUES ('Extrusion', 'Line 1', 1, '2027-01-01', '2027-01-01')"
        )
        d_id = conn.execute("SELECT id FROM departments WHERE name='Extrusion'").fetchone()[0]
        c_id = conn.execute("SELECT id FROM employee_categories WHERE name='ESI + PF'").fetchone()[0]
        conn.execute(
            """
            INSERT INTO employees (
                emp_code, full_name, gender, date_of_birth, date_of_joining,
                department_id, designation, category_id, mobile_number, address,
                is_active, created_at, updated_at
            ) VALUES ('RPP-0001', 'Suresh Kumar', 'Male', '1991-05-12', '2024-03-01', ?, 'Operator', ?, '', '', 1, '2027-01-01', '2027-01-01')
            """,
            (d_id, c_id),
        )

    assert get_schema_version(db) == 3

    initialize_database(db)
    assert get_schema_version(db) == 5

    with db.connection() as conn:
        tables = {str(r[0]) for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        assert PHASE4_TABLES.issubset(tables)

        # Excluded Phase 6+ tables must NOT exist
        for forbidden in ("payslips", "salary_disbursements", "leave_balances", "bank_transfer_files"):
            assert forbidden not in tables

        # Existing employee preserved
        emp = conn.execute("SELECT emp_code, full_name FROM employees").fetchone()
        assert emp["emp_code"] == "RPP-0001" and emp["full_name"] == "Suresh Kumar"

        # Attendance settings seeded with ZERO hardcoded working hours or OT rates
        row = conn.execute("SELECT * FROM attendance_settings WHERE id = 1").fetchone()
        assert row is not None
        assert row["full_day_minutes"] == 0
        assert row["half_day_minutes"] == 0
        assert row["ot_enabled"] == 0
        assert row["ot_rate_normal_paise"] == 0
        assert row["ot_rate_weekly_off_paise"] == 0
        assert row["ot_rate_holiday_paise"] == 0

        phase_val = conn.execute("SELECT value FROM app_settings WHERE key = 'app_phase'").fetchone()[0]
        assert phase_val == "5"
