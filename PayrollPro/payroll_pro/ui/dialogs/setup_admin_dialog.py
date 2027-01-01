"""First-time Administrator account creation dialog."""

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
from payroll_pro.exceptions import PayrollProError
from payroll_pro.models import SessionContext
from payroll_pro.security.passwords import evaluate_password_rules
from payroll_pro.services.auth_service import AuthService
from payroll_pro.ui import theme
from payroll_pro.ui.widgets import BrandPanel, InfoBanner, PasswordField


class SetupAdminDialog(QDialog):
    """Guided first-run dialog to create the initial Administrator account."""

    def __init__(self, auth_service: AuthService, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._auth = auth_service
        self.created_session: SessionContext | None = None

        self.setWindowTitle(f"{APP_NAME} — First-Time Administrator Setup")
        self.setModal(True)
        self.setFixedSize(780, 560)

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        brand = BrandPanel(
            "Welcome to Payroll Pro",
            f"No user accounts were found in payroll_pro.db for {COMPANY_NAME}. "
            "Create the primary Administrator account to secure and initialize the system.",
        )
        root.addWidget(brand)

        panel = QWidget()
        panel.setObjectName("WhiteSurface")
        form_layout = QVBoxLayout(panel)
        form_layout.setContentsMargins(34, 30, 34, 26)
        form_layout.setSpacing(10)

        title = QLabel("Create Administrator Account")
        title.setStyleSheet(f"font-size: 20px; font-weight: 700; color: {theme.TEXT_PRIMARY};")
        form_layout.addWidget(title)

        sub = QLabel(
            "This account receives full system access. Keep these credentials stored safely."
        )
        sub.setWordWrap(True)
        sub.setStyleSheet(f"font-size: 12.5px; color: {theme.TEXT_SECONDARY}; margin-bottom: 4px;")
        form_layout.addWidget(sub)

        self._banner = InfoBanner()
        form_layout.addWidget(self._banner)

        lbl_name = QLabel("Full Name")
        lbl_name.setObjectName("FormLabel")
        self._full_name = QLineEdit()
        self._full_name.setPlaceholderText("e.g., Rajesh Patel")
        form_layout.addWidget(lbl_name)
        form_layout.addWidget(self._full_name)

        lbl_user = QLabel("Username")
        lbl_user.setObjectName("FormLabel")
        self._username = QLineEdit()
        self._username.setPlaceholderText("e.g., admin")
        form_layout.addWidget(lbl_user)
        form_layout.addWidget(self._username)

        lbl_pwd = QLabel("Password")
        lbl_pwd.setObjectName("FormLabel")
        self._password = PasswordField("Create a strong password")
        form_layout.addWidget(lbl_pwd)
        form_layout.addWidget(self._password)

        lbl_confirm = QLabel("Confirm Password")
        lbl_confirm.setObjectName("FormLabel")
        self._confirm = PasswordField("Re-enter password")
        form_layout.addWidget(lbl_confirm)
        form_layout.addWidget(self._confirm)

        # Live password checklist
        self._rule_labels: list[QLabel] = []
        rules_box = QVBoxLayout()
        rules_box.setSpacing(2)
        for text, _ in evaluate_password_rules(""):
            lbl = QLabel(f"○  {text}")
            lbl.setStyleSheet(f"font-size: 11.5px; color: {theme.TEXT_MUTED};")
            rules_box.addWidget(lbl)
            self._rule_labels.append(lbl)
        form_layout.addLayout(rules_box)

        self._password.input.textChanged.connect(self._update_rules)
        form_layout.addStretch()

        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        exit_btn = QPushButton("Exit")
        exit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        exit_btn.clicked.connect(self.reject)
        btn_row.addWidget(exit_btn)
        btn_row.addStretch()

        self._create_btn = QPushButton("Create Administrator && Launch")
        self._create_btn.setProperty("variant", "primary")
        self._create_btn.setDefault(True)
        self._create_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._create_btn.clicked.connect(self._on_submit)
        btn_row.addWidget(self._create_btn)
        form_layout.addLayout(btn_row)

        root.addWidget(panel, 1)
        self._full_name.setFocus()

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
            session = self._auth.setup_initial_admin(
                username=self._username.text(),
                full_name=self._full_name.text(),
                password=self._password.text(),
                confirm_password=self._confirm.text(),
            )
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        except Exception as exc:
            self._banner.set_message(f"Unexpected error: {exc}", "danger")
            return

        self.created_session = session
        self.accept()
