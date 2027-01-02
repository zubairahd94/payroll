"""Tests for Phase 4 CSV and Excel biometric attendance import, validation, and error export."""

from __future__ import annotations

import csv
from pathlib import Path

from openpyxl import Workbook

from payroll_pro.services.master_service import MasterKind


def _seed(ctx, admin_session):
    dept = ctx.masters.create_item(admin_session, MasterKind.DEPARTMENT, name="Packaging")
    cat = ctx.masters.list_categories(admin_session)[0]
    e1 = ctx.employees.register_employee(
        admin_session, full_name="Amit Patel", gender="Male", date_of_birth="1990-01-01",
        date_of_joining="2024-01-01", department_id=dept.id, designation="Operator", category_id=cat.id,
    )
    e2 = ctx.employees.register_employee(
        admin_session, full_name="Meena Devi", gender="Female", date_of_birth="1992-01-01",
        date_of_joining="2024-01-01", department_id=dept.id, designation="Packer", category_id=cat.id,
    )
    sh = ctx.attendance.create_shift(
        admin_session, name="General", start_time="09:00", end_time="18:00", break_minutes=60, grace_period_minutes=10
    )
    return e1, e2, sh


def test_csv_import_detects_duplicates_missing_punch_and_errors(ctx, admin_session, tmp_path: Path) -> None:
    e1, e2, sh = _seed(ctx, admin_session)
    csv_file = tmp_path / "essl_logs.csv"
    with csv_file.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["EmpCode", "DateTime", "DeviceID"])
        w.writerow([e1.emp_code, "2027-01-04 09:02:00", "ESSL-1"])
        w.writerow([e1.emp_code, "2027-01-04 09:02:30", "ESSL-1"])  # duplicate within 60s
        w.writerow([e1.emp_code, "2027-01-04 18:10:00", "ESSL-1"])
        w.writerow([e2.emp_code, "2027-01-04 09:15:00", "ESSL-1"])  # missing out punch
        w.writerow(["RPP-9999", "2027-01-04 09:00:00", "ESSL-1"])  # unknown emp

    headers = ctx.biometric_import.read_headers(admin_session, csv_file)
    assert headers == ["EmpCode", "DateTime", "DeviceID"]

    preview = ctx.biometric_import.preview_import(
        admin_session,
        csv_file,
        emp_col="EmpCode",
        datetime_col="DateTime",
        device_col="DeviceID",
        default_shift_id=sh.id,
    )
    assert preview.total_rows == 5
    assert len(preview.valid_punches) == 3
    assert preview.duplicate_count == 1
    assert preview.missing_punch_days == 1
    assert sum(1 for i in preview.issues if i.issue_type == "ERROR") == 1

    err_xlsx = ctx.biometric_import.export_error_report(admin_session, preview, tmp_path / "errors.xlsx")
    assert err_xlsx.exists() and err_xlsx.stat().st_size > 0

    batch, created, updated = ctx.biometric_import.commit_import(admin_session, preview, default_shift_id=sh.id)
    assert batch.batch_code == "IMP-0001"
    assert (created, updated) == (2, 0)

    recs, total = ctx.attendance.query_attendance(admin_session, date_from="2027-01-04", date_to="2027-01-04")
    assert total == 2
    by_code = {r.emp_code: r for r in recs}
    assert by_code[e1.emp_code].net_minutes == 488
    assert by_code[e2.emp_code].is_missing_punch is True


def test_excel_import_with_split_date_time_columns(ctx, admin_session, tmp_path: Path) -> None:
    e1, _e2, sh = _seed(ctx, admin_session)
    xlsx = tmp_path / "punches.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.append(["EmpID", "Date", "Time"])
    ws.append([e1.emp_code, "2027-01-05", "09:00"])
    ws.append([e1.emp_code, "2027-01-05", "18:00"])
    wb.save(str(xlsx))

    preview = ctx.biometric_import.preview_import(
        admin_session, xlsx, emp_col="EmpID", date_col="Date", time_col="Time", default_shift_id=sh.id
    )
    assert preview.file_type == "EXCEL"
    assert len(preview.valid_punches) == 2
    assert preview.missing_punch_days == 0
    _batch, created, _updated = ctx.biometric_import.commit_import(admin_session, preview, default_shift_id=sh.id)
    assert created == 1
