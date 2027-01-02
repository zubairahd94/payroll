"""First-time 2-step Setup Wizard (Company & Initial Settings -> Administrator Account)."""

from __future__ import annotations

from datetime import date

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from payroll_pro.config import APP_NAME, COMPANY_NAME
from payroll_pro.exceptions import PayrollProError
from payroll_pro.models import SessionContext
from payroll_pro.number_words import indian_financial_year
from payroll_pro.security.passwords import evaluate_password_rules
from payroll_pro.services.auth_service import AuthService
from payroll_pro.ui import theme
from payroll_pro.ui.widgets import BrandPanel, InfoBanner, PasswordField


class SetupAdminDialog(QDialog):
    """Guided 2-step first-run wizard (never recreates or resets an existing DB/admin)."""

    def __init__(self, auth_service: AuthService, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._auth = auth_service
        self.created_session: SessionContext | None = None

        self.setWindowTitle(f"{APP_NAME} — First-Time Setup & Administrator Wizard")
        self.setModal(True)
        self.setFixedSize(820, 590)

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        brand = BrandPanel(
            "Welcome to Payroll Pro",
            "Complete this one-time setup wizard to configure your company name, "
            "initial application settings, and your primary Administrator account.",
        )
        root.addWidget(brand)

        panel = QWidget()
        panel.setObjectName("WhiteSurface")
        outer = QVBoxLayout(panel)
        outer.setContentsMargins(34, 28, 34, 24)
        outer.setSpacing(10)

        self._step_badge = QLabel("STEP 1 OF 2  •  COMPANY & INITIAL SETTINGS")
        self._step_badge.setStyleSheet(
            f"font-size: 11px; font-weight: 700; color: {theme.PRIMARY}; letter-spacing: 0.5px;"
        )
        outer.addWidget(self._step_badge)

        self._title = QLabel("Company Configuration")
        self._title.setStyleSheet(f"font-size: 20px; font-weight: 700; color: {theme.TEXT_PRIMARY};")
        outer.addWidget(self._title)

        self._sub = QLabel(
            "These details appear on payslips and reports. You can update them anytime in Payslip Settings."
        )
        self._sub.setWordWrap(True)
        self._sub.setStyleSheet(f"font-size: 12.5px; color: {theme.TEXT_SECONDARY}; margin-bottom: 2px;")
        outer.addWidget(self._sub)

        self._banner = InfoBanner()
        outer.addWidget(self._banner)

        self._stack = QStackedWidget()
        self._stack.addWidget(self._build_company_step())
        self._stack.addWidget(self._build_admin_step())
        outer.addWidget(self._stack, 1)

        # Navigation buttons
        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        self._exit_btn = QPushButton("Exit")
        self._exit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._exit_btn.clicked.connect(self.reject)
        btn_row.addWidget(self._exit_btn)

        self._back_btn = QPushButton("← Back")
        self._back_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._back_btn.setVisible(False)
        self._back_btn.clicked.connect(self._go_step_company)
        btn_row.addWidget(self._back_btn)

        btn_row.addStretch()

        self._next_btn = QPushButton("Next: Administrator Account →")
        self._next_btn.setProperty("variant", "primary")
        self._next_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._next_btn.clicked.connect(self._go_step_admin)
        btn_row.addWidget(self._next_btn)

        self._create_btn = QPushButton("Create Administrator && Launch")
        self._create_btn.setProperty("variant", "primary")
        self._create_btn.setDefault(True)
        self._create_btn.setVisible(False)
        self._create_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._create_btn.clicked.connect(self._on_submit)
        btn_row.addWidget(self._create_btn)

        outer.addLayout(btn_row)
        root.addWidget(panel, 1)
        self._co_name.setFocus()

    def _build_company_step(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 6, 0, 0)
        lay.setSpacing(8)

        lbl_co = QLabel("Company Name *")
        lbl_co.setObjectName("FormLabel")
        self._co_name = QLineEdit()
        self._co_name.setPlaceholderText("Enter your company name")
        lay.addWidget(lbl_co)
        lay.addWidget(self._co_name)

        lbl_addr = QLabel("Company Address")
        lbl_addr.setObjectName("FormLabel")
        self._co_addr = QLineEdit()
        self._co_addr.setPlaceholderText("Street, Industrial Area, City, State, PIN")
        lay.addWidget(lbl_addr)
        lay.addWidget(self._co_addr)

        row_c = QHBoxLayout()
        row_c.setSpacing(10)
        p_col = QVBoxLayout()
        lbl_p = QLabel("Contact Phone")
        lbl_p.setObjectName("FormLabel")
        self._co_phone = QLineEdit()
        self._co_phone.setPlaceholderText("e.g., +91 98765 43210")
        p_col.addWidget(lbl_p)
        p_col.addWidget(self._co_phone)

        e_col = QVBoxLayout()
        lbl_e = QLabel("Contact Email")
        lbl_e.setObjectName("FormLabel")
        self._co_email = QLineEdit()
        self._co_email.setPlaceholderText("e.g., payroll@company.com")
        e_col.addWidget(lbl_e)
        e_col.addWidget(self._co_email)
        row_c.addLayout(p_col, 1)
        row_c.addLayout(e_col, 1)
        lay.addLayout(row_c)

        lbl_fy = QLabel("Current Financial Year (April – March)")
        lbl_fy.setObjectName("FormLabel")
        self._fy_combo = QComboBox()
        today = date.today()
        cur_fy = indian_financial_year(today.year, today.month)
        candidates = [
            indian_financial_year(today.year - 1, 4),
            indian_financial_year(today.year, 4),
            indian_financial_year(today.year + 1, 4),
        ]
        if cur_fy not in candidates:
            candidates.insert(0, cur_fy)
        self._fy_combo.addItems(candidates)
        self._fy_combo.setCurrentText(cur_fy)
        lay.addWidget(lbl_fy)
        lay.addWidget(self._fy_combo)

        self._auto_backup_cb = QCheckBox("Enable automatic daily database backups (recommended)")
        self._auto_backup_cb.setChecked(True)
        self._auto_backup_cb.setStyleSheet(f"font-size: 12.5px; color: {theme.TEXT_PRIMARY}; margin-top: 6px;")
        lay.addWidget(self._auto_backup_cb)

        lay.addStretch()
        return w

    def _build_admin_step(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 6, 0, 0)
        lay.setSpacing(8)

        lbl_name = QLabel("Administrator Full Name *")
        lbl_name.setObjectName("FormLabel")
        self._full_name = QLineEdit()
        self._full_name.setPlaceholderText("e.g., Rajesh Patel")
        lay.addWidget(lbl_name)
        lay.addWidget(self._full_name)

        lbl_user = QLabel("Username *")
        lbl_user.setObjectName("FormLabel")
        self._username = QLineEdit()
        self._username.setPlaceholderText("e.g., admin")
        lay.addWidget(lbl_user)
        lay.addWidget(self._username)

        lbl_pwd = QLabel("Password *")
        lbl_pwd.setObjectName("FormLabel")
        self._password = PasswordField("Create a strong password")
        lay.addWidget(lbl_pwd)
        lay.addWidget(self._password)

        lbl_confirm = QLabel("Confirm Password *")
        lbl_confirm.setObjectName("FormLabel")
        self._confirm = PasswordField("Re-enter password")
        lay.addWidget(lbl_confirm)
        lay.addWidget(self._confirm)

        self._rule_labels: list[QLabel] = []
        rules_box = QVBoxLayout()
        rules_box.setSpacing(2)
        for text, _ in evaluate_password_rules(""):
            lbl = QLabel(f"○  {text}")
            lbl.setStyleSheet(f"font-size: 11.5px; color: {theme.TEXT_MUTED};")
            rules_box.addWidget(lbl)
            self._rule_labels.append(lbl)
        lay.addLayout(rules_box)

        self._password.input.textChanged.connect(self._update_rules)
        lay.addStretch()
        return w

    def _go_step_company(self) -> None:
        self._banner.clear()
        self._stack.setCurrentIndex(0)
        self._step_badge.setText("STEP 1 OF 2  •  COMPANY & INITIAL SETTINGS")
        self._title.setText("Company Configuration")
        self._sub.setText(
            "These details appear on payslips and reports. You can update them anytime in Payslip Settings."
        )
        self._back_btn.setVisible(False)
        self._next_btn.setVisible(True)
        self._create_btn.setVisible(False)
        self._co_name.setFocus()

    def _go_step_admin(self) -> None:
        self._banner.clear()
        if not self._co_name.text().strip():
            self._banner.set_message("Company name is required to continue.", "warning")
            self._co_name.setFocus()
            return
        self._stack.setCurrentIndex(1)
        self._step_badge.setText("STEP 2 OF 2  •  ADMINISTRATOR ACCOUNT")
        self._title.setText("Create Administrator Account")
        self._sub.setText(
            "This account receives full system access. Keep these credentials stored safely."
        )
        self._back_btn.setVisible(True)
        self._next_btn.setVisible(False)
        self._create_btn.setVisible(True)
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
        company_setup: dict[str, str | bool] = {
            "company_name": self._co_name.text().strip(),
            "company_address": self._co_addr.text().strip(),
            "company_phone": self._co_phone.text().strip(),
            "company_email": self._co_email.text().strip(),
            "financial_year": self._fy_combo.currentText(),
            "auto_backup_enabled": self._auto_backup_cb.isChecked(),
        }
        try:
            session = self._auth.setup_initial_admin(
                username=self._username.text(),
                full_name=self._full_name.text(),
                password=self._password.text(),
                confirm_password=self._confirm.text(),
                company_setup=company_setup,
            )
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        except Exception as exc:
            self._banner.set_message(f"Unexpected error: {exc}", "danger")
            return

        self.created_session = session
        self.accept()
