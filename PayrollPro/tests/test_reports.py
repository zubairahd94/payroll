"""Tests for Phase 2 employee reports, Excel (.xlsx), PDF (.pdf), print HTML, and RBAC."""

from __future__ import annotations

from pathlib import Path

import pytest
from openpyxl import load_workbook

from payroll_pro.exceptions import AuthorizationError
from payroll_pro.security.permissions import RoleCode
from payroll_pro.services.container import AppContext
from payroll_pro.services.master_service import MasterKind
from payroll_pro.services.report_service import ReportKey


def _seed_sample_employees(ctx: AppContext, admin_session):
    prod = ctx.masters.create_item(admin_session, MasterKind.DEPARTMENT, name="Production")
    pack = ctx.masters.create_item(admin_session, MasterKind.DEPARTMENT, name="Packing")
    cats = {c.name: c for c in ctx.masters.list_categories(admin_session)}

    ctx.employees.register_employee(
        admin_session,
        full_name="Amit Patel",
        gender="Male",
        date_of_birth="1991-01-01",
        date_of_joining="2024-01-01",
        department_id=prod.id,
        designation="Operator",
        category_id=cats["ESI + PF"].id,
    )
    e2 = ctx.employees.register_employee(
        admin_session,
        full_name="Kavita Shah",
        gender="Female",
        date_of_birth="1994-03-12",
        date_of_joining="2024-05-01",
        department_id=pack.id,
        designation="Supervisor",
        category_id=cats["PF"].id,
    )
    ctx.employees.set_employee_active(admin_session, e2.id, False, reason="Left company")
    return prod, pack, cats


def test_all_five_reports_excel_pdf_and_html(ctx: AppContext, admin_session, tmp_path: Path) -> None:
    _seed_sample_employees(ctx, admin_session)

    master = ctx.reports.build_report(admin_session, ReportKey.MASTER)
    assert master.total_count == 2
    assert master.active_count == 1 and master.inactive_count == 1

    by_dept = ctx.reports.build_report(admin_session, ReportKey.BY_DEPARTMENT)
    assert len(by_dept.group_counts) == 2

    by_cat = ctx.reports.build_report(admin_session, ReportKey.BY_CATEGORY)
    assert len(by_cat.group_counts) == 2

    active = ctx.reports.build_report(admin_session, ReportKey.ACTIVE)
    assert active.total_count == 1 and active.employees[0].full_name == "Amit Patel"

    inactive = ctx.reports.build_report(admin_session, ReportKey.INACTIVE)
    assert inactive.total_count == 1 and inactive.employees[0].full_name == "Kavita Shah"

    # Excel export (.xlsx)
    xlsx_path = ctx.reports.export_excel(admin_session, by_dept, tmp_path / "dept_report.xlsx")
    assert xlsx_path.exists() and xlsx_path.stat().st_size > 0
    wb = load_workbook(str(xlsx_path))
    assert "Report" in wb.sheetnames
    assert "Summary" in wb.sheetnames
    ws = wb["Report"]
    assert ws["A4"].value == "Emp ID"
    assert ws.max_row == 6  # 4 header/banner rows + 2 employee rows

    # PDF export (.pdf)
    pdf_path = ctx.reports.export_pdf(admin_session, by_dept, tmp_path / "dept_report.pdf")
    assert pdf_path.exists() and pdf_path.stat().st_size > 500
    assert pdf_path.read_bytes()[:5] == b"%PDF-"

    # Printable HTML
    html_out = ctx.reports.render_printable_html(admin_session, master)
    assert "Reliance Poly Pack" in html_out
    assert "Amit Patel" in html_out
    assert "Kavita Shah" in html_out


def test_export_permissions_enforced(ctx: AppContext, admin_session, make_user_session, tmp_path: Path) -> None:
    _seed_sample_employees(ctx, admin_session)
    viewer = make_user_session("viewer_r", RoleCode.VIEWER)
    entry = make_user_session("entry_r", RoleCode.DATA_ENTRY)

    for sess in (viewer, entry):
        rep = ctx.reports.build_report(sess, ReportKey.MASTER)
        assert rep.total_count == 2
        with pytest.raises(AuthorizationError):
            ctx.reports.export_excel(sess, rep, tmp_path / "blocked.xlsx")
        with pytest.raises(AuthorizationError):
            ctx.reports.export_pdf(sess, rep, tmp_path / "blocked.pdf")
