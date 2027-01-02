"""Tests for all 11 Phase 5 Monthly Payroll reports and Excel/PDF/HTML export."""

from __future__ import annotations

from pathlib import Path

import pytest

from payroll_pro.exceptions import AuthorizationError
from payroll_pro.security.permissions import RoleCode
from payroll_pro.services.master_service import MasterKind
from payroll_pro.services.report_service_phase5 import PHASE5_REPORT_DEFINITIONS


def test_all_11_phase5_reports_and_exports(ctx, admin_session, make_user_session, tmp_path: Path) -> None:
    dept = ctx.masters.create_item(admin_session, MasterKind.DEPARTMENT, name="Quality")
    cat = ctx.masters.list_categories(admin_session)[0]
    emp = ctx.employees.register_employee(
        admin_session, full_name="Neha Joshi", gender="Female", date_of_birth="1993-01-01",
        date_of_joining="2024-01-01", department_id=dept.id, designation="QC", category_id=cat.id,
    )
    cm = {c.code: c.id for c in ctx.salary.list_components(admin_session)}
    ctx.salary.assign_salary_structure(
        admin_session, employee_id=emp.id, effective_date="2026-01-01",
        amounts_paise={cm["BASIC"]: 1_500_000, cm["HRA"]: 500_000},
    )
    ctx.payroll.generate_payroll_run(admin_session, year=2027, month=1)

    assert len(PHASE5_REPORT_DEFINITIONS) == 11
    viewer = make_user_session("vw_rep5", RoleCode.VIEWER)

    for key, _title, _grp in PHASE5_REPORT_DEFINITIONS:
        rep = ctx.phase5_reports.build_report(viewer, key, year=2027, month=1, department_id=dept.id)
        assert rep.report_key == key
        assert len(rep.headers) > 0
        html_out = ctx.phase5_reports.render_printable_html(viewer, rep)
        assert "<table" in html_out

    sample = ctx.phase5_reports.build_report(viewer, PHASE5_REPORT_DEFINITIONS[0][0], year=2027, month=1)
    with pytest.raises(AuthorizationError):
        ctx.phase5_reports.export_excel(viewer, sample, tmp_path / "denied.xlsx")
    with pytest.raises(AuthorizationError):
        ctx.phase5_reports.export_pdf(viewer, sample, tmp_path / "denied.pdf")

    xlsx_path = ctx.phase5_reports.export_excel(admin_session, sample, tmp_path / "register.xlsx")
    pdf_path = ctx.phase5_reports.export_pdf(admin_session, sample, tmp_path / "register.pdf")
    assert xlsx_path.exists() and xlsx_path.stat().st_size > 0
    assert pdf_path.exists() and pdf_path.stat().st_size > 0
