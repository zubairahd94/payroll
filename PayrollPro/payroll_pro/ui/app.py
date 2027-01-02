"""PySide6 application lifecycle controller (Setup -> Login -> MainWindow)."""

from __future__ import annotations

import sys

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

from payroll_pro.config import APP_NAME, COMPANY_NAME, resource_root
from payroll_pro.exceptions import PayrollProError
from payroll_pro.services.container import AppContext
from payroll_pro.ui.dialogs.change_password_dialog import ChangePasswordDialog
from payroll_pro.ui.dialogs.login_dialog import LoginDialog
from payroll_pro.ui.dialogs.setup_admin_dialog import SetupAdminDialog
from payroll_pro.ui.main_window import MainWindow
from payroll_pro.ui.theme import build_stylesheet


def run_app() -> int:
    """Initialize Payroll Pro desktop UI and manage authentication transitions."""
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName(COMPANY_NAME or APP_NAME)
    icon_file = resource_root() / "assets" / "payroll_pro.png"
    if icon_file.is_file():
        app.setWindowIcon(QIcon(str(icon_file)))
    app.setStyleSheet(build_stylesheet())

    try:
        ctx = AppContext()
    except PayrollProError as exc:
        QMessageBox.critical(None, f"{APP_NAME} — Startup Error", str(exc))
        return 1
    except Exception as exc:
        QMessageBox.critical(None, f"{APP_NAME} — Unexpected Error", str(exc))
        return 1

    notice = ""
    notice_tone = "info"

    while True:
        # Step 1: First-time 2-step Setup Wizard if no users exist
        if ctx.auth.is_first_run():
            setup_dlg = SetupAdminDialog(ctx.auth)
            if setup_dlg.exec() != QDialog.DialogCode.Accepted or setup_dlg.created_session is None:
                return 0
            session = setup_dlg.created_session
        else:
            # Step 2: Login dialog
            login_dlg = LoginDialog(ctx.auth, notice=notice, notice_tone=notice_tone)
            notice = ""
            notice_tone = "info"
            if login_dlg.exec() != QDialog.DialogCode.Accepted or login_dlg.session is None:
                return 0
            session = login_dlg.session

        # Step 3: Enforce forced password change if flagged by admin reset
        if session.user.must_change_password:
            pwd_dlg = ChangePasswordDialog(ctx.auth, session, forced=True)
            if pwd_dlg.exec() != QDialog.DialogCode.Accepted or pwd_dlg.updated_session is None:
                ctx.auth.logout(session)
                notice = "Password change is required before signing in."
                notice_tone = "warning"
                continue
            session = pwd_dlg.updated_session

        # Step 3.5: Automatic daily safety backup (non-fatal if disk is read-only/full)
        try:
            ctx.backups.run_auto_backup_if_due(session)
        except Exception:
            pass

        # Step 4: Launch MainWindow and wait for logout or exit
        relogin_state: dict[str, str] = {"active": "", "msg": "", "tone": "info"}
        window = MainWindow(ctx, session)

        def _handle_logout(msg: str, tone: str) -> None:
            relogin_state["active"] = "1"
            relogin_state["msg"] = msg
            relogin_state["tone"] = tone

        window.logout_requested.connect(_handle_logout)
        window.show()
        app.exec()

        if relogin_state["active"]:
            notice = relogin_state["msg"]
            notice_tone = relogin_state["tone"]
            continue
        return 0
