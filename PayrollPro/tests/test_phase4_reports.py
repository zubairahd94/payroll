"""Tests for all 12 Phase 4 attendance, overtime, and leave reports + Excel/PDF/HTML export."""

from __future__ import annotations

from pathlib import Path

import pytest

from payroll_pro.exceptions import AuthorizationError
from payroll_pro.security.permissions import RoleCode
from payroll_pro.services.master_service import MasterKind
from payroll_pro.services.report_service_phase4 import PHASE4_REPORT_DEFINITIONS


def test_all_12_phase4_reports_and_exports(ctx, admin_session, make_user_session, tmp_path: Path) -> None:
    dept = ctx.masters.create_item(admin_session, MasterKind.DEPARTMENT, name="Quality")
    cat = ctx.masters.list_categories(admin_session)[0]
    emp = ctx.employees.register_employee(
        admin_session, full_name="Priya Nair", gender="Female", date_of_birth="1994-03-20",
        date_of_joining="2024-06-01", department_id=dept.id, designation="Inspector", category_id=cat.id,
    )
    sh = ctx.attendance.create_shift(
        admin_session, name="General", start_time="09:00", end_time="18:00", break_minutes=60, grace_period_minutes=5
    )
    ctx.attendance.record_attendance(
        admin_session, employee_id=emp.id, attendance_date="2027-01-04", shift_id=sh.id, in_time="09:20", out_time="17:30"
    )
    ctx.attendance.record_attendance(
        admin_session, employee_id=emp.id, attendance_date="2027-01-05", shift_id=sh.id, in_time="09:00", out_time=""
    )
    ctx.attendance.record_overtime(
        admin_session, employee_id=emp.id, ot_date="2027-01-04", ot_type="Normal Day",
        regular_minutes=480, ot_minutes=90, reason="Batch check", rate_paise_per_hr=15000,
    )
    ctx.attendance.record_leave(
        admin_session, employee_id=emp.id, leave_date="2027-01-06", leave_type="Sick Leave", num_days="1", reason="Fever"
    )

    assert len(PHASE4_REPORT_DEFINITIONS) == 12
    viewer = make_user_session("vw_rep4", RoleCode.VIEWER)

    for key, _title, _grp in PHASE4_REPORT_DEFINITIONS:
        rep = ctx.phase4_reports.build_report(
            viewer, key, date_from="2027-01-01", date_to="2027-01-31", department_id=dept.id
        )
        assert rep.report_key == key
        assert len(rep.headers) > 0
        html_out = ctx.phase4_reports.render_printable_html(viewer, rep)
        assert "<table" in html_out

    # Viewer cannot export Excel/PDF
    sample = ctx.phase4_reports.build_report(viewer, PHASE4_REPORT_DEFINITIONS[0][0])
    with pytest.raises(AuthorizationError):
        ctx.phase4_reports.export_excel(viewer, sample, tmp_path / "denied.xlsx")
    with pytest.raises(AuthorizationError):
        ctx.phase4_reports.export_pdf(viewer, sample, tmp_path / "denied.pdf")

    # Admin can export Excel and PDF
    xlsx_path = ctx.phase4_reports.export_excel(admin_session, sample, tmp_path / "daily.xlsx")
    pdf_path = ctx.phase4_reports.export_pdf(admin_session, sample, tmp_path / "daily.pdf")
    assert xlsx_path.exists() and xlsx_path.stat().st_size > 0
    assert pdf_path.exists() and pdf_path.stat().st_size > 0
