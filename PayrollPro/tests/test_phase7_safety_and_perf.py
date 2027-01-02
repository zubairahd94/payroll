"""Phase 7 tests: external config, auto-backup & retention, update compatibility, setup wizard, security & 500-emp perf."""

from __future__ import annotations

import json
import os
from pathlib import Path
import stat
import time

import pytest

from payroll_pro.config import APP_VERSION, AppPaths, load_external_config
from payroll_pro.exceptions import ConflictError, ValidationError
from payroll_pro.models import EmployeeFilter
from payroll_pro.services.master_service import MasterKind
from payroll_pro.services.report_service_phase6 import Phase6ReportKey


def test_external_config_and_env_overrides(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    home = tmp_path / "custom_home"
    home.mkdir()
    data_override = tmp_path / "ext_data"
    bak_override = tmp_path / "ext_backups"
    arch_override = tmp_path / "ext_archive"
    cfg_path = home / "config.json"
    cfg_path.write_text(
        json.dumps({
            "data_dir": str(data_override),
            "backup_dir": str(bak_override),
            "archive_dir": str(arch_override),
        }),
        encoding="utf-8",
    )
    monkeypatch.setenv("PAYROLL_PRO_HOME", str(home))
    monkeypatch.delenv("PAYROLL_PRO_DATA_DIR", raising=False)
    monkeypatch.delenv("PAYROLL_PRO_BACKUP_DIR", raising=False)
    monkeypatch.delenv("PAYROLL_PRO_ARCHIVE_DIR", raising=False)

    assert load_external_config()["data_dir"] == str(data_override)
    paths = AppPaths.default()
    assert paths.data_dir == data_override
    assert paths.db_path == data_override / "payroll_pro.db"
    assert paths.backup_dir == bak_override
    assert paths.resolved_archive_dir == arch_override


def test_auto_backup_retention_and_pre_update_backup(ctx, admin_session) -> None:
    # Create a manual backup — must NEVER be pruned by auto-backup retention!
    manual = ctx.backups.create_backup(admin_session, notes="Keep forever")
    assert Path(manual.file_path).is_file()

    # Enable auto-backup with keep_count=2
    enabled, keep = ctx.backups.update_auto_backup_settings(admin_session, enabled=True, keep_count=2)
    assert (enabled, keep) == (True, 2)

    # First daily auto-backup runs; second call same day skips
    auto1 = ctx.backups.run_auto_backup_if_due(admin_session)
    assert auto1 is not None and auto1.backup_type == "AUTO"
    assert ctx.backups.run_auto_backup_if_due(admin_session) is None

    # Force 2 more auto backups -> only latest 2 AUTO files remain, MANUAL stays untouched!
    time.sleep(0.05)
    ctx.backups.run_auto_backup_if_due(admin_session, force=True)
    time.sleep(0.05)
    ctx.backups.run_auto_backup_if_due(admin_session, force=True)

    auto_files = list(ctx.paths.backup_dir.glob("payroll_pro_auto_backup_*.db"))
    assert len(auto_files) == 2
    assert Path(manual.file_path).is_file()

    # Pre-update backup works and preserves integrity
    pre_upd = ctx.updates.prepare_for_update(admin_session, target_version="7.1.0")
    assert pre_upd.backup_type == "PRE_UPDATE"
    assert ctx.backups.verify_sqlite_file(pre_upd.file_path) == (True, "ok")

    # On POSIX, DB and backup files should be owner-only (0600)
    if os.name != "nt":
        assert stat.S_IMODE(ctx.paths.db_path.stat().st_mode) == 0o600
        assert stat.S_IMODE(Path(pre_upd.file_path).stat().st_mode) == 0o600


def test_update_compatibility_checks(ctx, tmp_path: Path) -> None:
    info = ctx.updates.get_version_info()
    assert info["version"] == APP_VERSION
    assert info["auto_download_enabled"] is False

    # Same version -> UP_TO_DATE
    r_same = ctx.updates.check_compatibility({"version": APP_VERSION, "min_schema_version": 1})
    assert r_same.status == "UP_TO_DATE" and r_same.is_compatible is True

    # Newer compatible version -> UPDATE_AVAILABLE
    r_new = ctx.updates.check_compatibility({"version": "7.2.0", "min_schema_version": 6, "notes": "Fixes"})
    assert r_new.status == "UPDATE_AVAILABLE" and r_new.is_compatible is True

    # Older version -> DOWNGRADE_BLOCKED
    r_old = ctx.updates.check_compatibility({"version": "6.0.0", "min_schema_version": 1})
    assert r_old.status == "DOWNGRADE_BLOCKED" and r_old.is_compatible is False

    # Incompatible future schema -> INCOMPATIBLE_SCHEMA
    r_schema = ctx.updates.check_compatibility({"version": "8.0.0", "min_schema_version": 99})
    assert r_schema.status == "INCOMPATIBLE_SCHEMA" and r_schema.is_compatible is False

    # Invalid manifest JSON file raises ValidationError
    bad_json = tmp_path / "bad.json"
    bad_json.write_text("{not-json", encoding="utf-8")
    with pytest.raises(ValidationError):
        ctx.updates.check_compatibility(bad_json)


def test_setup_wizard_persists_company_and_blocks_reset(ctx) -> None:
    assert ctx.auth.is_first_run() is True
    session = ctx.auth.setup_initial_admin(
        username="owner",
        full_name="Factory Owner",
        password="OwnerPassword@1!",
        confirm_password="OwnerPassword@1!",
        company_setup={
            "company_name": "Reliance Poly Pack Pvt Ltd",
            "company_address": "Plot 10, GIDC",
            "company_phone": "+91 98000 00000",
            "company_email": "hr@reliancepolypack.local",
            "financial_year": "FY2026-27",
            "auto_backup_enabled": True,
        },
    )
    assert ctx.auth.is_first_run() is False
    ps = ctx.payslips.get_settings(session)
    assert ps.company_name == "Reliance Poly Pack Pvt Ltd"
    assert ps.company_address == "Plot 10, GIDC"
    assert ps.company_email == "hr@reliancepolypack.local"

    # Audit logs must NEVER contain raw password!
    with ctx.db.connection() as conn:
        pw_hash = conn.execute("SELECT password_hash FROM users WHERE username = 'owner'").fetchone()[0]
        assert pw_hash.startswith("scrypt$")
        blobs = "\n".join(str(r[0]) for r in conn.execute("SELECT details_json FROM audit_logs").fetchall())
        assert "OwnerPassword@1!" not in blobs

    # Must strictly refuse re-running initial admin setup on an existing database
    with pytest.raises(ConflictError):
        ctx.auth.setup_initial_admin(
            username="hacker",
            full_name="Reset Attempt",
            password="AnotherPassword@1!",
            confirm_password="AnotherPassword@1!",
        )


def test_performance_benchmark_500_employees(ctx, admin_session, tmp_path: Path) -> None:
    """Measure key real-world workflows at 500-employee scale."""
    dept = ctx.masters.create_item(admin_session, MasterKind.DEPARTMENT, name="Main Plant")
    cat = ctx.masters.list_categories(admin_session)[0]
    cm = {c.code: c.id for c in ctx.salary.list_components(admin_session)}
    shift = ctx.attendance.create_shift(
        admin_session, name="General", start_time="09:00", end_time="18:00", break_minutes=60, grace_period_minutes=5
    )

    emp_ids = []
    for i in range(500):
        e = ctx.employees.register_employee(
            admin_session,
            full_name=f"Operator {i + 1:03d}",
            gender="Male" if i % 2 == 0 else "Female",
            date_of_birth="1992-01-01",
            date_of_joining="2025-01-01",
            department_id=dept.id,
            designation="Operator",
            category_id=cat.id,
        )
        emp_ids.append(e.id)
        ctx.salary.assign_salary_structure(
            admin_session,
            employee_id=e.id,
            effective_date="2026-01-01",
            amounts_paise={cm["BASIC"]: 1_500_000, cm["HRA"]: 500_000},
        )

    t0 = time.perf_counter()
    found, total = ctx.employees.query_employees(admin_session, EmployeeFilter(search="Operator 250", limit=50))
    t_search = time.perf_counter() - t0
    assert total == 1 and found[0].full_name == "Operator 250"

    t0 = time.perf_counter()
    ctx.attendance.record_bulk_attendance(
        admin_session,
        employee_ids=emp_ids,
        attendance_date="2027-01-05",
        shift_id=shift.id,
        status="Present",
    )
    t_bulk_att = time.perf_counter() - t0

    t0 = time.perf_counter()
    run = ctx.payroll.generate_payroll_run(admin_session, year=2027, month=1)
    t_payroll = time.perf_counter() - t0
    assert run.employee_count == 500

    ctx.payroll.submit_for_approval(admin_session, run.id)
    ctx.payroll.approve_run(admin_session, run.id)
    ctx.payroll.finalize_run(admin_session, run.id)
    recs = ctx.payroll.list_records(admin_session, run_id=run.id)

    t0 = time.perf_counter()
    rep = ctx.phase6_reports.build_report(admin_session, Phase6ReportKey.EMP_STATEMENT, year=2027, month=1)
    xlsx = ctx.phase6_reports.export_excel(admin_session, rep, tmp_path / "stmt_500.xlsx")
    pdf = ctx.phase6_reports.export_pdf(admin_session, rep, tmp_path / "stmt_500.pdf")
    t_reports = time.perf_counter() - t0
    assert xlsx.is_file() and pdf.is_file() and len(rep.rows) == 500

    # Bulk PDF generation (500 individual + combined)
    t0 = time.perf_counter()
    ok_list, fail_list, combined = ctx.payslips.generate_bulk(
        admin_session,
        payroll_record_ids=[r.id for r in recs],
        output_dir=tmp_path / "bench_archive",
        combine_pdf_path=tmp_path / "bench_combined.pdf",
    )
    t_bulk_pdf = time.perf_counter() - t0
    assert len(ok_list) == 500 and not fail_list and combined is not None and combined.is_file()

    print(
        f"\n[BENCHMARK 500 EMP] search={t_search:.3f}s | bulk_att={t_bulk_att:.3f}s | "
        f"payroll={t_payroll:.3f}s | excel+pdf_reports={t_reports:.3f}s | bulk_500_pdfs={t_bulk_pdf:.3f}s"
    )
