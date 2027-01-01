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
        "users",
        "roles",
        "audit",
        "backup",
        "password",
        "masters",
        "employees",
        "salary",
        "attendance",
        "payroll",
        "reports",
    ):
        win.navigate_to(key)
        assert win._header_title.text()
    win.close()


def test_main_window_viewer_gates_restricted_nav(ctx: AppContext, make_user_session) -> None:
    _get_qapp()
    viewer = make_user_session("view_ui", RoleCode.VIEWER, "Viewer UI")
    win = MainWindow(ctx, viewer)
    assert win._nav_buttons["dashboard"].isEnabled() is True
    assert win._nav_buttons["roles"].isEnabled() is True
    assert win._nav_buttons["password"].isEnabled() is True
    assert win._nav_buttons["users"].isEnabled() is False
    assert win._nav_buttons["audit"].isEnabled() is False
    assert win._nav_buttons["backup"].isEnabled() is False
    win.close()
