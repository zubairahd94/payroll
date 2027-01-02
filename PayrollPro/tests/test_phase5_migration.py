"""Tests for Phase 4 (v4) -> Phase 5 (v5) migration and disabled/zero statutory defaults."""

from __future__ import annotations

from pathlib import Path

from payroll_pro.database.connection import DatabaseManager
from payroll_pro.database.schema import (
    PHASE5_TABLES,
    _MIGRATION_V2_SQL,
    _MIGRATION_V3_SQL,
    _MIGRATION_V4_SQL,
    _SCHEMA_SQL,
    _seed_default_settings,
    _seed_phase2_masters,
    _seed_phase3_defaults,
    _seed_phase4_defaults,
    _seed_roles_and_permissions,
    get_schema_version,
    initialize_database,
)


def test_migrate_v4_to_v5_preserves_records_and_seeds_zero_statutory_rates(tmp_path: Path) -> None:
    db_path = tmp_path / "payroll_pro.db"
    db = DatabaseManager(db_path)

    with db.connection() as conn:
        conn.executescript(_SCHEMA_SQL)
        conn.executescript(_MIGRATION_V2_SQL)
        conn.executescript(_MIGRATION_V3_SQL)
        conn.executescript(_MIGRATION_V4_SQL)
    with db.transaction() as conn:
        for v in (1, 2, 3, 4):
            conn.execute(f"INSERT INTO schema_migrations VALUES ({v}, 'P{v}', '2027-01-01')")
        _seed_roles_and_permissions(conn, "2027-01-01")
        _seed_default_settings(conn, "2027-01-01")
        _seed_phase2_masters(conn, "2027-01-01")
        _seed_phase3_defaults(conn, "2027-01-01")
        _seed_phase4_defaults(conn, "2027-01-01")
        conn.execute(
            "INSERT INTO departments (name, description, is_active, created_at, updated_at) "
            "VALUES ('Production', 'Main', 1, '2027-01-01', '2027-01-01')"
        )
        d_id = conn.execute("SELECT id FROM departments WHERE name='Production'").fetchone()[0]
        c_id = conn.execute("SELECT id FROM employee_categories WHERE name='PF'").fetchone()[0]
        conn.execute(
            """
            INSERT INTO employees (
                emp_code, full_name, gender, date_of_birth, date_of_joining,
                department_id, designation, category_id, mobile_number, address,
                is_active, created_at, updated_at
            ) VALUES ('RPP-0001', 'Vikram Rao', 'Male', '1990-01-01', '2024-01-01', ?, 'Operator', ?, '', '', 1, '2027-01-01', '2027-01-01')
            """,
            (d_id, c_id),
        )

    assert get_schema_version(db) == 4
    initialize_database(db)
    assert get_schema_version(db) == 5

    with db.connection() as conn:
        tables = {str(r[0]) for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        assert PHASE5_TABLES.issubset(tables)

        # Excluded Phase 6+ tables must NOT exist
        for forbidden in ("payslips", "bank_transfer_files", "tds_calculations", "form16_records"):
            assert forbidden not in tables

        emp = conn.execute("SELECT emp_code, full_name FROM employees").fetchone()
        assert emp["emp_code"] == "RPP-0001" and emp["full_name"] == "Vikram Rao"

        # Statutory configs seeded DISABLED at 0.00% / ₹0.00 (no hardcoded rates/ceilings)
        cfgs = conn.execute("SELECT rule_code, is_enabled, employee_rate_percent, employer_rate_percent, wage_ceiling_paise FROM payroll_statutory_configs").fetchall()
        assert len(cfgs) == 3
        for c in cfgs:
            assert c["is_enabled"] == 0
            assert c["employee_rate_percent"] == "0.00"
            assert c["employer_rate_percent"] == "0.00"
            assert c["wage_ceiling_paise"] == 0
