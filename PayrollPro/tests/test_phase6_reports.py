"""Tests for all 12 Phase 6 Management Reports and Excel/PDF/HTML exports."""

from __future__ import annotations

from pathlib import Path

from openpyxl import load_workbook
import pytest

from payroll_pro.exceptions import AuthorizationError
from payroll_pro.security.permissions import RoleCode
from payroll_pro.services.master_service import MasterKind
from payroll_pro.services.report_service_phase6 import PHASE6_REPORT_DEFINITIONS


def test_all_12_phase6_reports_and_exports(ctx, admin_session, make_user_session, tmp_path: Path) -> None:
    assert len(PHASE6_REPORT_DEFINITIONS) == 12

    dept = ctx.masters.create_item(admin_session, MasterKind.DEPARTMENT, name="Molding")
    cat = ctx.masters.list_categories(admin_session)[0]
    cm = {c.code: c.id for c in ctx.salary.list_components(admin_session)}
    bank = [m for m in ctx.masters.list_payment_modes(admin_session) if m.name == "Bank"][0]

    ctx.payroll.save_statutory_config(
        admin_session,
        rule_code="PF", name="PF", effective_from="2026-01-01", calc_basis="BASIC",
        eligible_categories=[cat.name], wage_ceiling_paise=0,
        employee_rate_percent="10.00", employer_rate_percent="10.00",
        fixed_employee_paise=0, fixed_employer_paise=0, is_enabled=True,
    )

    emp = ctx.employees.register_employee(
        admin_session, full_name="Kavita Rao", gender="Female", date_of_birth="1992-07-01",
        date_of_joining="2024-01-01", department_id=dept.id, designation="Supervisor", category_id=cat.id,
    )
    ctx.salary.assign_salary_structure(
        admin_session, employee_id=emp.id, effective_date="2026-01-01",
        amounts_paise={cm["BASIC"]: 2_000_000, cm["HRA"]: 800_000},
    )
    ot = ctx.attendance.record_overtime(
        admin_session, employee_id=emp.id, ot_date="2027-01-10", ot_type="Normal Day",
        regular_minutes=480, ot_minutes=120, reason="Batch", rate_paise_per_hr=20_000,
    )
    ctx.attendance.approve_overtime(admin_session, ot.id)

    adv = ctx.advances.request_advance(
        admin_session, employee_id=emp.id, advance_date="2027-01-02",
        amount_rupees="4000", reason="Personal", payment_mode_id=bank.id,
    )
    ctx.advances.approve_advance(admin_session, adv.id)
    ctx.advances.mark_advance_paid(admin_session, adv.id, paid_reference="ADV-RPT-1")
    sch = ctx.payroll.create_advance_schedule(
        admin_session, employee_id=emp.id, monthly_amount_rupees="1000", effective_from="2027-01-01",
    )
    ctx.payroll.approve_advance_schedule(admin_session, sch.id)

    run = ctx.payroll.generate_payroll_run(admin_session, year=2027, month=1)
    ctx.payroll.submit_for_approval(admin_session, run.id)
    ctx.payroll.approve_run(admin_session, run.id)
    ctx.payroll.finalize_run(admin_session, run.id)
    ctx.payments.sync_from_finalized_payroll(admin_session, year=2027, month=1)

    for key, _title, _grp in PHASE6_REPORT_DEFINITIONS:
        rep = ctx.phase6_reports.build_report(admin_session, key, year=2027, month=1, department_id=dept.id)
        assert rep.report_key == key
        assert len(rep.headers) >= 5
        html_out = ctx.phase6_reports.render_printable_html(admin_session, rep)
        assert "Reliance Poly Pack" in html_out

        xlsx = ctx.phase6_reports.export_excel(admin_session, rep, tmp_path / f"{key}.xlsx")
        assert xlsx.is_file()
        assert load_workbook(xlsx).active.max_row >= 4

        pdf = ctx.phase6_reports.export_pdf(admin_session, rep, tmp_path / f"{key}.pdf")
        assert pdf.is_file() and pdf.read_bytes().startswith(b"%PDF")

    # Viewer can view reports but cannot export Excel/PDF
    viewer = make_user_session("view_p6_rpt", RoleCode.VIEWER)
    rep_v = ctx.phase6_reports.build_report(viewer, PHASE6_REPORT_DEFINITIONS[0][0], year=2027, month=1)
    assert rep_v.rows
    with pytest.raises(AuthorizationError):
        ctx.phase6_reports.export_excel(viewer, rep_v, tmp_path / "nope.xlsx")
    with pytest.raises(AuthorizationError):
        ctx.phase6_reports.export_pdf(viewer, rep_v, tmp_path / "nope.pdf")
