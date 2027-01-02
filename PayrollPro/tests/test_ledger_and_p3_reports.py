"""Tests for Employee Financial Ledger, all 9 Phase 3 reports, Excel/PDF exports, RBAC, and UI smoke."""

from __future__ import annotations

from pathlib import Path

import pytest
from openpyxl import load_workbook

from payroll_pro.exceptions import AuthorizationError
from payroll_pro.money import to_paise
from payroll_pro.security.permissions import RoleCode
from payroll_pro.services.container import AppContext
from payroll_pro.services.master_service import MasterKind
from payroll_pro.services.report_service_phase3 import (
    PHASE3_REPORT_DEFINITIONS,
    Phase3ReportKey,
)


def _seed_financials(ctx: AppContext, admin_session):
    dept = ctx.masters.create_item(admin_session, MasterKind.DEPARTMENT, name="Production")
    cats = {c.name: c for c in ctx.masters.list_categories(admin_session)}
    modes = {m.name: m for m in ctx.masters.list_payment_modes(admin_session)}
    comps = {c.code: c for c in ctx.salary.list_components(admin_session)}

    emp = ctx.employees.register_employee(
        admin_session,
        full_name="Nikhil Kulkarni",
        gender="Male",
        date_of_birth="1990-08-10",
        date_of_joining="2024-01-01",
        department_id=dept.id,
        designation="Operator",
        category_id=cats["ESI + PF"].id,
    )
    base = {
        comps["BASIC"].id: to_paise("18000"),
        comps["HRA"].id: to_paise("6000"),
        comps["PF"].id: to_paise("1800"),
        comps["PT"].id: to_paise("200"),
    }
    ctx.salary.assign_salary_structure(admin_session, employee_id=emp.id, effective_date="2026-01-01", amounts_paise=base)

    # Approved increment revision
    rev_amt = dict(base)
    rev_amt[comps["BASIC"].id] = to_paise("20000")
    rev = ctx.salary.create_revision(
        admin_session, employee_id=emp.id, effective_date="2027-01-01",
        proposed_amounts_paise=rev_amt, reason="Annual raise",
    )
    ctx.salary.approve_revision(admin_session, rev.id)

    # Pending revision
    rev_p = dict(rev_amt)
    rev_p[comps["HRA"].id] = to_paise("7000")
    ctx.salary.create_revision(
        admin_session, employee_id=emp.id, effective_date="2027-04-01",
        proposed_amounts_paise=rev_p, reason="Pending HRA adjustment",
    )

    # Paid advance + partial recovery
    a1 = ctx.advances.request_advance(
        admin_session, employee_id=emp.id, advance_date="2027-01-05",
        amount_rupees="4000", reason="Festival", payment_mode_id=modes["Cash"].id,
    )
    ctx.advances.approve_advance(admin_session, a1.id)
    ctx.advances.mark_advance_paid(admin_session, a1.id)
    ctx.advances.record_recovery(
        admin_session, employee_id=emp.id, recovery_date="2027-01-25",
        amount_rupees="1500", recovery_reference="REC-LED-1",
    )

    # Pending advance
    ctx.advances.request_advance(
        admin_session, employee_id=emp.id, advance_date="2027-01-28",
        amount_rupees="2000", reason="Pending advance", payment_mode_id=modes["Bank"].id,
    )
    return emp


def test_employee_financial_ledger_running_balance(ctx: AppContext, admin_session) -> None:
    emp = _seed_financials(ctx, admin_session)
    led = ctx.ledger.get_employee_ledger(admin_session, emp.id)

    assert led.current_salary is not None and led.current_salary.gross_paise == 2600000
    assert len(led.salary_history) == 2
    assert len(led.revisions) == 2
    assert led.total_paid_advances_paise == 400000
    assert led.total_recovered_paise == 150000
    assert led.outstanding_balance_paise == 250000
    assert led.transactions[-1].running_balance_paise == 250000


def test_all_nine_phase3_reports_excel_pdf_and_rbac(
    ctx: AppContext, admin_session, make_user_session, tmp_path: Path
) -> None:
    _seed_financials(ctx, admin_session)
    viewer = make_user_session("viewer_p3", RoleCode.VIEWER)

    for key, _title, _grp in PHASE3_REPORT_DEFINITIONS:
        rep = ctx.phase3_reports.build_report(admin_session, key)
        assert len(rep.rows) >= 1, f"Expected rows for report {key}"
        html_out = ctx.phase3_reports.render_printable_html(viewer, rep)
        assert "Reliance Poly Pack" in html_out

        xlsx_path = ctx.phase3_reports.export_excel(admin_session, rep, tmp_path / f"{key}.xlsx")
        assert xlsx_path.exists()
        wb = load_workbook(str(xlsx_path))
        assert wb["Report"].max_row >= 5

        pdf_path = ctx.phase3_reports.export_pdf(admin_session, rep, tmp_path / f"{key}.pdf")
        assert pdf_path.exists() and pdf_path.read_bytes()[:5] == b"%PDF-"

        # Viewer cannot export Excel or PDF
        with pytest.raises(AuthorizationError):
            ctx.phase3_reports.export_excel(viewer, rep, tmp_path / f"blocked_{key}.xlsx")
        with pytest.raises(AuthorizationError):
            ctx.phase3_reports.export_pdf(viewer, rep, tmp_path / f"blocked_{key}.pdf")

    # Dashboard Phase 3 KPIs reflect live data
    summary = ctx.dashboard.get_summary(admin_session)
    assert summary.employees_with_salary == 1
    assert summary.pending_revisions == 1
    assert summary.pending_advances == 1
    assert summary.outstanding_advance_paise == 250000
