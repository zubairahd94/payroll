"""Tests for Phase 5 (v5) -> Phase 6 (v6) database migration and generic template seeding."""

from __future__ import annotations

from pathlib import Path

from payroll_pro.database.connection import DatabaseManager
from payroll_pro.database.schema import (
    PHASE6_TABLES,
    _MIGRATION_V2_SQL,
    _MIGRATION_V3_SQL,
    _MIGRATION_V4_SQL,
    _MIGRATION_V5_SQL,
    _SCHEMA_SQL,
    _seed_default_settings,
    _seed_phase2_masters,
    _seed_phase3_defaults,
    _seed_phase4_defaults,
    _seed_phase5_defaults,
    _seed_roles_and_permissions,
    get_schema_version,
    initialize_database,
)


def test_migrate_v5_to_v6_preserves_records_and_seeds_generic_templates(tmp_path: Path) -> None:
    db_path = tmp_path / "payroll_pro.db"
    db = DatabaseManager(db_path)

    with db.connection() as conn:
        conn.executescript(_SCHEMA_SQL)
        conn.executescript(_MIGRATION_V2_SQL)
        conn.executescript(_MIGRATION_V3_SQL)
        conn.executescript(_MIGRATION_V4_SQL)
        conn.executescript(_MIGRATION_V5_SQL)
    with db.transaction() as conn:
        for v in (1, 2, 3, 4, 5):
            conn.execute(f"INSERT INTO schema_migrations VALUES ({v}, 'P{v}', '2027-01-01')")
        _seed_roles_and_permissions(conn, "2027-01-01")
        _seed_default_settings(conn, "2027-01-01")
        _seed_phase2_masters(conn, "2027-01-01")
        _seed_phase3_defaults(conn, "2027-01-01")
        _seed_phase4_defaults(conn, "2027-01-01")
        _seed_phase5_defaults(conn, "2027-01-01")
        conn.execute(
            "INSERT INTO departments (name, description, is_active, created_at, updated_at) "
            "VALUES ('Dispatch', 'Gate 2', 1, '2027-01-01', '2027-01-01')"
        )
        d_id = conn.execute("SELECT id FROM departments WHERE name='Dispatch'").fetchone()[0]
        c_id = conn.execute("SELECT id FROM employee_categories WHERE name='PF'").fetchone()[0]
        conn.execute(
            """
            INSERT INTO employees (
                emp_code, full_name, gender, date_of_birth, date_of_joining,
                department_id, designation, category_id, mobile_number, address,
                is_active, created_at, updated_at
            ) VALUES ('RPP-0001', 'Meera Nair', 'Female', '1991-06-15', '2024-02-01', ?, 'Executive', ?, '', '', 1, '2027-01-01', '2027-01-01')
            """,
            (d_id, c_id),
        )

    assert get_schema_version(db) == 5
    initialize_database(db)
    assert get_schema_version(db) == 6

    with db.connection() as conn:
        tables = {str(r[0]) for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        assert PHASE6_TABLES.issubset(tables)

        # Phase 5 employee data preserved verbatim
        emp = conn.execute("SELECT emp_code, full_name FROM employees").fetchone()
        assert emp["emp_code"] == "RPP-0001" and emp["full_name"] == "Meera Nair"

        # Default payslip settings seeded
        ps = conn.execute("SELECT company_name, paper_size FROM payslip_settings WHERE id = 1").fetchone()
        assert ps is not None and ps["company_name"] == "Reliance Poly Pack" and ps["paper_size"] == "A4"

        # Generic configurable bank export templates seeded (Excel + CSV)
        tpls = conn.execute("SELECT template_name, file_format FROM bank_export_templates ORDER BY id").fetchall()
        assert len(tpls) == 2
        formats = {str(t["file_format"]) for t in tpls}
        assert formats == {"EXCEL", "CSV"}

        phase_val = conn.execute("SELECT value FROM app_settings WHERE key = 'app_phase'").fetchone()[0]
        assert phase_val == "6"

    # Re-running migration stays idempotent
    initialize_database(db)
    with db.connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM bank_export_templates").fetchone()[0] == 2
