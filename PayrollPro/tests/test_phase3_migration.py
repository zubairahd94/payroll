"""Tests for Phase 2 (v2) -> Phase 3 (v3) migration and Phase 3 defaults."""

from __future__ import annotations

from pathlib import Path

from payroll_pro.database.connection import DatabaseManager
from payroll_pro.database.schema import (
    PHASE3_TABLES,
    _MIGRATION_V2_SQL,
    _SCHEMA_SQL,
    _seed_default_settings,
    _seed_phase2_masters,
    _seed_roles_and_permissions,
    get_schema_version,
    initialize_database,
)


def test_migrate_v2_to_v3_preserves_phase2_records_and_seeds_defaults(tmp_path: Path) -> None:
    db_path = tmp_path / "payroll_pro.db"
    db = DatabaseManager(db_path)

    with db.connection() as conn:
        conn.executescript(_SCHEMA_SQL)
        conn.executescript(_MIGRATION_V2_SQL)
    with db.transaction() as conn:
        conn.execute("INSERT INTO schema_migrations VALUES (1, 'P1', '2027-01-01')")
        conn.execute("INSERT INTO schema_migrations VALUES (2, 'P2', '2027-01-01')")
        _seed_roles_and_permissions(conn, "2027-01-01")
        _seed_default_settings(conn, "2027-01-01")
        _seed_phase2_masters(conn, "2027-01-01")
        conn.execute(
            "INSERT INTO departments (name, description, is_active, created_at, updated_at) VALUES ('Production', 'Main', 1, '2027-01-01', '2027-01-01')"
        )
        dept_id = conn.execute("SELECT id FROM departments WHERE name='Production'").fetchone()[0]
        cat_id = conn.execute("SELECT id FROM employee_categories WHERE name='PF'").fetchone()[0]
        conn.execute(
            """
            INSERT INTO employees (
                emp_code, full_name, gender, date_of_birth, date_of_joining,
                department_id, designation, category_id, mobile_number, address,
                is_active, created_at, updated_at
            ) VALUES ('RPP-0001', 'Existing Emp', 'Male', '1990-01-01', '2024-01-01', ?, 'Op', ?, '', '', 1, '2027-01-01', '2027-01-01')
            """,
            (dept_id, cat_id),
        )

    assert get_schema_version(db) == 2

    initialize_database(db)
    assert get_schema_version(db) == 5

    with db.connection() as conn:
        tables = {str(r[0]) for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        assert PHASE3_TABLES.issubset(tables)

        # Excluded Phase 6+ tables must NOT exist
        for forbidden in ("payslips", "salary_disbursements", "bank_transfer_files", "form16_records"):
            assert forbidden not in tables

        # Existing employee preserved
        emp = conn.execute("SELECT emp_code, full_name FROM employees").fetchone()
        assert emp["emp_code"] == "RPP-0001" and emp["full_name"] == "Existing Emp"

        # Default salary components seeded (5 earnings + 4 deductions = 9)
        comps = conn.execute("SELECT code, component_type, is_statutory FROM salary_components").fetchall()
        assert len(comps) == 9
        codes = {str(r["code"]) for r in comps}
        assert {"BASIC", "HRA", "CONVEYANCE", "OTHER_ALLOW", "SPECIAL_ALLOW", "PF", "ESI", "PT", "OTHER_DED"}.issubset(codes)

        # Statutory rules seeded DISABLED at 0.00% (no hardcoded statutory percentages!)
        rules = conn.execute("SELECT code, rate_percent, is_enabled FROM statutory_rules").fetchall()
        assert len(rules) == 3
        for rule in rules:
            assert rule["is_enabled"] == 0
            assert rule["rate_percent"] == "0.00"
