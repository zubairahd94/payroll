"""Tests for user-requested enhancements: manual company name, employee rename, minimal dashboard & Excel attendance grid (P/A/H/O)."""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from payroll_pro.exceptions import ValidationError
from payroll_pro.services.master_service import MasterKind
from payroll_pro.ui.pages.dashboard_page import DashboardPage
from payroll_pro.ui.theme import build_stylesheet


def test_blank_default_company_name_and_manual_update_syncs_everywhere(ctx, admin_session) -> None:
    assert ctx.get_company_name() == ""
    assert ctx.dashboard.get_summary(admin_session).company_name == ""
    assert ctx.payslips.get_settings(admin_session).company_name == ""

    # User enters company name manually in Payslip Settings
    ctx.payslips.update_settings(
        admin_session,
        company_name="Acme Packaging Co",
        company_address="12 Industrial Estate",
        company_logo_path="",
        company_phone="9876543210",
        company_email="hr@acmepackaging.example",
        payslip_title="Salary Payslip",
        currency_symbol="₹",
        signatory_name="Owner",
        signatory_designation="Managing Partner",
        footer_text="Computer-generated",
        archive_dir="",
        paper_size="A4",
        show_employer_contrib=True,
    )
    assert ctx.get_company_name() == "Acme Packaging Co"
    assert ctx.dashboard.get_summary(admin_session).company_name == "Acme Packaging Co"

    # Reports dynamically reflect the user-entered company name
    rep = ctx.reports.build_report(admin_session, "employee_master")
    html_out = ctx.reports.render_printable_html(admin_session, rep)
    assert "Acme Packaging Co" in html_out

    # Minimal Dashboard renders live company name + date + time
    app = QApplication.instance() or QApplication([])
    app.setStyleSheet(build_stylesheet())
    dash = DashboardPage(ctx, lambda _k: None)
    dash.refresh()
    assert dash._company_lbl.text() == "Acme Packaging Co"
    assert dash._date_lbl.text() != ""
    assert dash._time_lbl.text() != ""
    dash.close()


def test_employee_name_edit_preserves_code_and_records_history(ctx, admin_session) -> None:
    dept = ctx.masters.create_item(admin_session, MasterKind.DEPARTMENT, name="Floor")
    cat = ctx.masters.list_categories(admin_session)[0]
    emp = ctx.employees.register_employee(
        admin_session, full_name="Rahul Verma", gender="Male",
        date_of_birth="1994-05-10", date_of_joining="2025-01-01",
        department_id=dept.id, designation="Operator", category_id=cat.id,
    )
    updated = ctx.employees.update_employee(
        admin_session,
        employee_id=emp.id,
        full_name="Rahul K. Verma",
        gender=emp.gender,
        date_of_birth=emp.date_of_birth,
        date_of_joining=emp.date_of_joining,
        department_id=emp.department_id,
        designation=emp.designation,
        category_id=emp.category_id,
    )
    assert updated.emp_code == emp.emp_code
    assert updated.full_name == "Rahul K. Verma"
    hist = ctx.employees.get_history(admin_session, emp.id)
    assert any("Full Name" in h.summary for h in hist)


def test_excel_attendance_overview_grid_p_a_h_o_codes(ctx, admin_session) -> None:
    dept = ctx.masters.create_item(admin_session, MasterKind.DEPARTMENT, name="Assembly")
    cat = ctx.masters.list_categories(admin_session)[0]
    emp = ctx.employees.register_employee(
        admin_session, full_name="Sonia Patel", gender="Female",
        date_of_birth="1993-02-01", date_of_joining="2025-01-01",
        department_id=dept.id, designation="Technician", category_id=cat.id,
    )
    ctx.attendance.create_shift(
        admin_session, name="Day Shift", start_time="09:00", end_time="18:00",
        break_minutes=60, grace_period_minutes=5,
    )

    assert ctx.attendance.apply_grid_code(admin_session, employee_id=emp.id, attendance_date="2027-01-01", code="p") == "P"
    assert ctx.attendance.apply_grid_code(admin_session, employee_id=emp.id, attendance_date="2027-01-02", code="A") == "A"
    assert ctx.attendance.apply_grid_code(admin_session, employee_id=emp.id, attendance_date="2027-01-03", code="h") == "H"
    assert ctx.attendance.apply_grid_code(
        admin_session, employee_id=emp.id, attendance_date="2027-01-04", code="o", ot_hours=2.5, auto_approve_ot=True
    ) == "O"
    # Repeating 'O' on the same day must NOT create duplicate OT entries
    assert ctx.attendance.apply_grid_code(
        admin_session, employee_id=emp.id, attendance_date="2027-01-04", code="O", ot_hours=2.5, auto_approve_ot=True
    ) == "O"

    with pytest.raises(ValidationError):
        ctx.attendance.apply_grid_code(admin_session, employee_id=emp.id, attendance_date="2027-01-05", code="XYZ")

    emps, att_map, ot_map = ctx.attendance.get_monthly_grid(admin_session, year=2027, month=1)
    assert len(emps) == 1
    assert att_map[(emp.id, 1)][0] == "Present"
    assert att_map[(emp.id, 2)][0] == "Absent"
    assert att_map[(emp.id, 3)][0] == "Half Day"
    assert att_map[(emp.id, 4)][0] == "Present"
    assert ot_map[(emp.id, 4)] == 150  # 2.5 hrs

    ot_rows = ctx.attendance.list_overtime(admin_session, employee_id=emp.id)
    assert len(ot_rows) == 1
    assert ot_rows[0].status == "Approved"
