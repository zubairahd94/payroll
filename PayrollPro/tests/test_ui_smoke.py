"""Headless PySide6 offscreen smoke tests for dialogs and MainWindow navigation."""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from payroll_pro.security.permissions import RoleCode
from payroll_pro.services.container import AppContext
from payroll_pro.ui.dialogs.login_dialog import LoginDialog
from payroll_pro.ui.dialogs.setup_admin_dialog import SetupAdminDialog
from payroll_pro.ui.main_window import MainWindow
from payroll_pro.ui.theme import build_stylesheet


def _get_qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    app.setStyleSheet(build_stylesheet())
    return app


def test_setup_and_login_dialogs_instantiate(ctx: AppContext) -> None:
    _get_qapp()
    setup = SetupAdminDialog(ctx.auth)
    assert "Administrator" in setup.windowTitle()
    setup.close()

    login = LoginDialog(ctx.auth, notice="Ready", notice_tone="info")
    assert "Sign In" in login.windowTitle()
    login.close()


def test_main_window_admin_navigates_all_pages(ctx: AppContext, admin_session) -> None:
    _get_qapp()
    win = MainWindow(ctx, admin_session)
    for key in (
        "dashboard",
        "masters",
        "employees",
        "emp_reports",
        "salary_structure",
        "salary_revision",
        "employee_advances",
        "advance_recovery",
        "financial_ledger",
        "phase3_reports",
        "attendance_overview",
        "attendance_daily",
        "shifts",
        "biometric_import",
        "overtime",
        "holidays_leaves",
        "attendance_settings",
        "phase4_reports",
        "payroll_processing",
        "payroll_register",
        "advance_schedules",
        "payroll_settings",
        "phase5_reports",
        "payslip_generation",
        "bulk_payslip",
        "payslip_history",
        "payment_register",
        "bank_export",
        "phase6_reports",
        "payslip_settings",
        "users",
        "roles",
        "audit",
        "backup",
        "password",
    ):
        win.navigate_to(key)
        assert win._header_title.text()
    win.close()


def test_main_window_viewer_gates_restricted_nav(ctx: AppContext, make_user_session) -> None:
    _get_qapp()
    viewer = make_user_session("view_ui", RoleCode.VIEWER, "Viewer UI")
    win = MainWindow(ctx, viewer)
    assert win._nav_buttons["dashboard"].isEnabled() is True
    assert win._nav_buttons["masters"].isEnabled() is True
    assert win._nav_buttons["employees"].isEnabled() is True
    assert win._nav_buttons["emp_reports"].isEnabled() is True
    assert win._nav_buttons["salary_structure"].isEnabled() is True
    assert win._nav_buttons["financial_ledger"].isEnabled() is True
    assert win._nav_buttons["attendance_daily"].isEnabled() is True
    assert win._nav_buttons["shifts"].isEnabled() is True
    assert win._nav_buttons["biometric_import"].isEnabled() is True
    assert win._nav_buttons["overtime"].isEnabled() is True
    assert win._nav_buttons["holidays_leaves"].isEnabled() is True
    assert win._nav_buttons["attendance_settings"].isEnabled() is True
    assert win._nav_buttons["phase4_reports"].isEnabled() is True
    assert win._nav_buttons["payroll_processing"].isEnabled() is True
    assert win._nav_buttons["payroll_register"].isEnabled() is True
    assert win._nav_buttons["advance_schedules"].isEnabled() is True
    assert win._nav_buttons["payroll_settings"].isEnabled() is True
    assert win._nav_buttons["phase5_reports"].isEnabled() is True
    assert win._nav_buttons["payslip_generation"].isEnabled() is True
    assert win._nav_buttons["bulk_payslip"].isEnabled() is True
    assert win._nav_buttons["payslip_history"].isEnabled() is True
    assert win._nav_buttons["payment_register"].isEnabled() is True
    assert win._nav_buttons["bank_export"].isEnabled() is True
    assert win._nav_buttons["phase6_reports"].isEnabled() is True
    assert win._nav_buttons["payslip_settings"].isEnabled() is True
    assert win._nav_buttons["employee_advances"].isEnabled() is False
    assert win._nav_buttons["advance_recovery"].isEnabled() is False
    assert win._nav_buttons["roles"].isEnabled() is True
    assert win._nav_buttons["password"].isEnabled() is True
    assert win._nav_buttons["users"].isEnabled() is False
    assert win._nav_buttons["audit"].isEnabled() is False
    assert win._nav_buttons["backup"].isEnabled() is False
    win.close()


def test_phase2_dialogs_instantiate(ctx: AppContext, admin_session) -> None:
    from payroll_pro.services.master_service import MasterKind
    from payroll_pro.ui.dialogs.employee_dialog import EmployeeDialog
    from payroll_pro.ui.dialogs.employee_profile_dialog import EmployeeProfileDialog
    from payroll_pro.ui.dialogs.master_dialog import MasterDialog

    _get_qapp()
    dept = ctx.masters.create_item(admin_session, MasterKind.DEPARTMENT, name="Production")
    cats = ctx.masters.list_categories(admin_session)
    emp = ctx.employees.register_employee(
        admin_session,
        full_name="UI Test Employee",
        gender="Male",
        date_of_birth="1992-01-01",
        date_of_joining="2025-01-01",
        department_id=dept.id,
        designation="Operator",
        category_id=cats[0].id,
    )

    m_dlg = MasterDialog(ctx.masters, admin_session, MasterKind.DEPARTMENT, "Department")
    e_dlg = EmployeeDialog(ctx.employees, admin_session, [dept], cats)
    p_dlg = EmployeeProfileDialog(ctx.employees, admin_session, emp)
    assert "Department" in m_dlg.windowTitle()
    assert "Employee" in e_dlg.windowTitle()
    assert emp.emp_code in p_dlg.windowTitle()
    m_dlg.close()
    e_dlg.close()
    p_dlg.close()
