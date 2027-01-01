"""Forced or modal change-password dialog."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from payroll_pro.exceptions import PayrollProError
from payroll_pro.models import SessionContext
from payroll_pro.security.passwords import evaluate_password_rules
from payroll_pro.services.auth_service import AuthService
from payroll_pro.ui import theme
from payroll_pro.ui.widgets import InfoBanner, PasswordField


class ChangePasswordDialog(QDialog):
    """Modal password change dialog (used when password change is required at login)."""

    def __init__(
        self,
        auth_service: AuthService,
        session: SessionContext,
        forced: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._auth = auth_service
        self._session = session
        self.updated_session: SessionContext | None = None

        self.setWindowTitle("Password Change Required" if forced else "Change Password")
        self.setModal(True)
        self.setMinimumWidth(440)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.setSpacing(10)

        title = QLabel("Update Your Password" if forced else "Change Password")
        title.setStyleSheet(f"font-size: 18px; font-weight: 700; color: {theme.TEXT_PRIMARY};")
        layout.addWidget(title)

        msg = (
            "Your administrator requires you to set a new password before continuing."
            if forced
            else f"Update password for account <b>{session.user.username}</b>."
        )
        sub = QLabel(msg)
        sub.setWordWrap(True)
        sub.setStyleSheet(f"font-size: 12.5px; color: {theme.TEXT_SECONDARY};")
        layout.addWidget(sub)

        self._banner = InfoBanner()
        layout.addWidget(self._banner)

        lbl_cur = QLabel("Current Password")
        lbl_cur.setObjectName("FormLabel")
        self._current = PasswordField("Enter current password")
        layout.addWidget(lbl_cur)
        layout.addWidget(self._current)

        lbl_new = QLabel("New Password")
        lbl_new.setObjectName("FormLabel")
        self._new = PasswordField("Create a new strong password")
        layout.addWidget(lbl_new)
        layout.addWidget(self._new)

        lbl_con = QLabel("Confirm New Password")
        lbl_con.setObjectName("FormLabel")
        self._confirm = PasswordField("Re-enter new password")
        layout.addWidget(lbl_con)
        layout.addWidget(self._confirm)

        self._rule_labels: list[QLabel] = []
        rules_box = QVBoxLayout()
        rules_box.setSpacing(2)
        for text, _ in evaluate_password_rules(""):
            lbl = QLabel(f"○  {text}")
            lbl.setStyleSheet(f"font-size: 11.5px; color: {theme.TEXT_MUTED};")
            rules_box.addWidget(lbl)
            self._rule_labels.append(lbl)
        layout.addLayout(rules_box)
        self._new.input.textChanged.connect(self._update_rules)

        layout.addSpacing(6)
        btns = QHBoxLayout()
        cancel_btn = QPushButton("Sign Out" if forced else "Cancel")
        cancel_btn.clicked.connect(self.reject)
        btns.addStretch()
        btns.addWidget(cancel_btn)

        save_btn = QPushButton("Update Password")
        save_btn.setProperty("variant", "primary")
        save_btn.setDefault(True)
        save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        save_btn.clicked.connect(self._on_submit)
        btns.addWidget(save_btn)
        layout.addLayout(btns)

    def _update_rules(self, pwd: str) -> None:
        for lbl, (text, ok) in zip(self._rule_labels, evaluate_password_rules(pwd)):
            if ok:
                lbl.setText(f"✓  {text}")
                lbl.setStyleSheet(f"font-size: 11.5px; color: {theme.SUCCESS_TEXT}; font-weight: 600;")
            else:
                lbl.setText(f"○  {text}")
                lbl.setStyleSheet(f"font-size: 11.5px; color: {theme.TEXT_MUTED};")

    def _on_submit(self) -> None:
        self._banner.clear()
        try:
            self.updated_session = self._auth.change_own_password(
                self._session,
                current_password=self._current.text(),
                new_password=self._new.text(),
                confirm_password=self._confirm.text(),
            )
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        except Exception as exc:
            self._banner.set_message(f"Unexpected error: {exc}", "danger")
            return
        self.accept()
