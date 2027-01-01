"""Professional split-panel login dialog."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from payroll_pro.config import APP_NAME, COMPANY_NAME
from payroll_pro.exceptions import AccountLockedError, PayrollProError
from payroll_pro.models import SessionContext
from payroll_pro.services.auth_service import AuthService
from payroll_pro.ui import theme
from payroll_pro.ui.widgets import BrandPanel, InfoBanner, PasswordField


class LoginDialog(QDialog):
    """Authenticates desktop users before launching the main workspace."""

    def __init__(
        self,
        auth_service: AuthService,
        notice: str = "",
        notice_tone: str = "info",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._auth = auth_service
        self.session: SessionContext | None = None

        self.setWindowTitle(f"{APP_NAME} — Sign In")
        self.setModal(True)
        self.setFixedSize(740, 440)

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        brand = BrandPanel(
            "Secure Desktop Sign In",
            f"Authorized staff sign-in for {COMPANY_NAME}. "
            "All authentication attempts and account changes are recorded in the audit log.",
        )
        root.addWidget(brand)

        panel = QWidget()
        panel.setObjectName("WhiteSurface")
        form = QVBoxLayout(panel)
        form.setContentsMargins(36, 40, 36, 32)
        form.setSpacing(12)

        title = QLabel("Sign In")
        title.setStyleSheet(f"font-size: 22px; font-weight: 700; color: {theme.TEXT_PRIMARY};")
        form.addWidget(title)

        sub = QLabel(f"Enter your {APP_NAME} account credentials to continue.")
        sub.setStyleSheet(f"font-size: 12.5px; color: {theme.TEXT_SECONDARY}; margin-bottom: 6px;")
        form.addWidget(sub)

        self._banner = InfoBanner(notice, notice_tone) if notice else InfoBanner()
        form.addWidget(self._banner)

        lbl_user = QLabel("Username")
        lbl_user.setObjectName("FormLabel")
        self._username = QLineEdit()
        self._username.setPlaceholderText("Enter username")
        form.addWidget(lbl_user)
        form.addWidget(self._username)

        lbl_pwd = QLabel("Password")
        lbl_pwd.setObjectName("FormLabel")
        self._password = PasswordField("Enter password")
        form.addWidget(lbl_pwd)
        form.addWidget(self._password)

        form.addSpacing(4)
        self._login_btn = QPushButton("Sign In")
        self._login_btn.setProperty("variant", "primary")
        self._login_btn.setMinimumHeight(38)
        self._login_btn.setDefault(True)
        self._login_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._login_btn.clicked.connect(self._on_login)
        form.addWidget(self._login_btn)

        form.addStretch()

        footer = QHBoxLayout()
        hint = QLabel("Locked out? Contact your Administrator to unlock or reset your password.")
        hint.setWordWrap(True)
        hint.setStyleSheet(f"font-size: 11px; color: {theme.TEXT_MUTED};")
        footer.addWidget(hint, 1)

        exit_btn = QPushButton("Exit")
        exit_btn.setProperty("variant", "ghost")
        exit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        exit_btn.clicked.connect(self.reject)
        footer.addWidget(exit_btn)
        form.addLayout(footer)

        root.addWidget(panel, 1)
        self._username.returnPressed.connect(self._password.setFocus)
        self._password.input.returnPressed.connect(self._on_login)
        self._username.setFocus()

    def _on_login(self) -> None:
        self._banner.clear()
        try:
            session = self._auth.login(self._username.text(), self._password.text())
        except AccountLockedError as exc:
            self._banner.set_message(str(exc), "warning")
            self._password.clear()
            return
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            self._password.clear()
            self._password.setFocus()
            return
        except Exception as exc:
            self._banner.set_message(f"Unexpected error: {exc}", "danger")
            return

        self.session = session
        self.accept()
