"""Administrator reset-password dialog."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from payroll_pro.exceptions import PayrollProError
from payroll_pro.models import SessionContext, User
from payroll_pro.services.user_service import UserService
from payroll_pro.ui import theme
from payroll_pro.ui.widgets import InfoBanner, PasswordField


class ResetPasswordDialog(QDialog):
    """Allows an Administrator to reset another user's password and clear lockouts."""

    def __init__(
        self,
        user_service: UserService,
        session: SessionContext,
        target_user: User,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._users = user_service
        self._session = session
        self._target = target_user
        self.reset_done = False

        self.setWindowTitle(f"Reset Password — {target_user.username}")
        self.setModal(True)
        self.setMinimumWidth(420)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.setSpacing(10)

        title = QLabel("Reset User Password")
        title.setStyleSheet(f"font-size: 18px; font-weight: 700; color: {theme.TEXT_PRIMARY};")
        layout.addWidget(title)

        sub = QLabel(
            f"Set a temporary password for <b>{target_user.full_name}</b> "
            f"({target_user.username}). Any account lockout will be cleared."
        )
        sub.setWordWrap(True)
        sub.setStyleSheet(f"font-size: 12.5px; color: {theme.TEXT_SECONDARY};")
        layout.addWidget(sub)

        self._banner = InfoBanner()
        layout.addWidget(self._banner)

        lbl_p = QLabel("New Temporary Password")
        lbl_p.setObjectName("FormLabel")
        self._new_pwd = PasswordField("Min 8 chars, upper, lower, digit, symbol")
        layout.addWidget(lbl_p)
        layout.addWidget(self._new_pwd)

        lbl_c = QLabel("Confirm Temporary Password")
        lbl_c.setObjectName("FormLabel")
        self._confirm = PasswordField("Re-enter new password")
        layout.addWidget(lbl_c)
        layout.addWidget(self._confirm)

        self._force_change = QCheckBox("Require password change at next sign-in")
        self._force_change.setChecked(True)
        layout.addWidget(self._force_change)

        layout.addSpacing(8)
        btns = QHBoxLayout()
        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        btns.addStretch()
        btns.addWidget(cancel_btn)

        submit_btn = QPushButton("Reset Password")
        submit_btn.setProperty("variant", "primary")
        submit_btn.setDefault(True)
        submit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        submit_btn.clicked.connect(self._on_submit)
        btns.addWidget(submit_btn)
        layout.addLayout(btns)

    def _on_submit(self) -> None:
        self._banner.clear()
        try:
            self._users.reset_user_password(
                self._session,
                user_id=self._target.id,
                new_password=self._new_pwd.text(),
                confirm_password=self._confirm.text(),
                must_change_password=self._force_change.isChecked(),
            )
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        except Exception as exc:
            self._banner.set_message(f"Unexpected error: {exc}", "danger")
            return
        self.reset_done = True
        self.accept()
