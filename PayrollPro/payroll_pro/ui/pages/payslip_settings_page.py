"""Phase 6 Payslip Settings & Branding page."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from payroll_pro.exceptions import PayrollProError
from payroll_pro.security.permissions import Permission
from payroll_pro.services.container import AppContext
from payroll_pro.ui import theme
from payroll_pro.ui.widgets import InfoBanner, PageHeader, make_card


class PayslipSettingsPage(QWidget):
    """Configure company branding, logo, signatory, footer, paper size, and local archive folder."""

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ctx = ctx

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        outer.addWidget(scroll)

        content = QWidget()
        root = QVBoxLayout(content)
        root.setContentsMargins(24, 20, 24, 24)
        root.setSpacing(12)
        scroll.setWidget(content)

        header = PageHeader(
            "Payslip Settings & Branding",
            "Configure company header, logo, signatory block, print paper size, and local payslip archive path.",
        )
        self._save_btn = QPushButton("Save Configuration")
        self._save_btn.setProperty("variant", "primary")
        self._save_btn.clicked.connect(self._on_save)
        header.actions_layout.addWidget(self._save_btn)
        root.addWidget(header)

        self._banner = InfoBanner()
        root.addWidget(self._banner)

        card = make_card()
        cl = QVBoxLayout(card)
        cl.setContentsMargins(20, 16, 20, 16)
        form = QFormLayout()
        form.setSpacing(10)

        self._co_name = QLineEdit()
        self._co_addr = QLineEdit()
        self._phone = QLineEdit()
        self._email = QLineEdit()

        logo_row = QHBoxLayout()
        self._logo = QLineEdit()
        self._logo.setPlaceholderText("Optional PNG/JPG logo file path")
        self._logo_btn = QPushButton("Browse Logo")
        self._logo_btn.clicked.connect(self._on_pick_logo)
        logo_row.addWidget(self._logo, 1)
        logo_row.addWidget(self._logo_btn)

        self._title = QLineEdit()
        self._currency = QLineEdit()
        self._sig_name = QLineEdit()
        self._sig_desig = QLineEdit()
        self._footer = QLineEdit()

        arch_row = QHBoxLayout()
        self._archive = QLineEdit()
        self._archive.setPlaceholderText("Leave blank to use default local archive/ folder")
        self._arch_btn = QPushButton("Browse Folder")
        self._arch_btn.clicked.connect(self._on_pick_archive)
        arch_row.addWidget(self._archive, 1)
        arch_row.addWidget(self._arch_btn)

        self._paper = QComboBox()
        self._paper.addItems(["A4", "LETTER"])
        self._show_er = QCheckBox("Show separate Employer Contributions note on payslip")

        form.addRow("Company Name *", self._co_name)
        form.addRow("Company Address", self._co_addr)
        form.addRow("Company Phone", self._phone)
        form.addRow("Company Email", self._email)
        form.addRow("Company Logo", logo_row)
        form.addRow("Payslip Title", self._title)
        form.addRow("Currency Symbol", self._currency)
        form.addRow("Authorized Signatory Name", self._sig_name)
        form.addRow("Signatory Designation", self._sig_desig)
        form.addRow("Footer Text", self._footer)
        form.addRow("Local Archive Directory", arch_row)
        form.addRow("Print Paper Size", self._paper)
        form.addRow("Display Option", self._show_er)
        cl.addLayout(form)
        root.addWidget(card)

        self._ro_lbl = QLabel("Only Administrators can modify payslip branding and archive settings.")
        self._ro_lbl.setStyleSheet(f"color: {theme.TEXT_MUTED}; font-size: 12px;")
        root.addWidget(self._ro_lbl)
        root.addStretch()

    def refresh(self) -> None:
        self._banner.clear()
        session = self._ctx.auth.current_session
        if session is None:
            return
        can_edit = session.has_permission(Permission.PAYSLIP_SETTINGS_MANAGE)
        self._save_btn.setEnabled(can_edit)
        self._logo_btn.setEnabled(can_edit)
        self._arch_btn.setEnabled(can_edit)
        self._ro_lbl.setVisible(not can_edit)
        for w in (
            self._co_name, self._co_addr, self._phone, self._email, self._logo,
            self._title, self._currency, self._sig_name, self._sig_desig,
            self._footer, self._archive, self._paper, self._show_er,
        ):
            w.setEnabled(can_edit)

        try:
            s = self._ctx.payslips.get_settings(session)
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        self._co_name.setText(s.company_name)
        self._co_addr.setText(s.company_address)
        self._phone.setText(s.company_phone)
        self._email.setText(s.company_email)
        self._logo.setText(s.company_logo_path)
        self._title.setText(s.payslip_title)
        self._currency.setText(s.currency_symbol)
        self._sig_name.setText(s.signatory_name)
        self._sig_desig.setText(s.signatory_designation)
        self._footer.setText(s.footer_text)
        self._archive.setText(s.archive_dir)
        self._paper.setCurrentText(s.paper_size)
        self._show_er.setChecked(s.show_employer_contrib)

    def _on_pick_logo(self) -> None:
        p, _ = QFileDialog.getOpenFileName(self, "Select Company Logo", "", "Images (*.png *.jpg *.jpeg)")
        if p:
            self._logo.setText(p)

    def _on_pick_archive(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Select Payslip Archive Folder")
        if d:
            self._archive.setText(d)

    def _on_save(self) -> None:
        self._banner.clear()
        try:
            self._ctx.payslips.update_settings(
                self._ctx.auth.current_session,
                company_name=self._co_name.text(),
                company_address=self._co_addr.text(),
                company_logo_path=self._logo.text(),
                company_phone=self._phone.text(),
                company_email=self._email.text(),
                payslip_title=self._title.text(),
                currency_symbol=self._currency.text(),
                signatory_name=self._sig_name.text(),
                signatory_designation=self._sig_desig.text(),
                footer_text=self._footer.text(),
                archive_dir=self._archive.text(),
                paper_size=self._paper.currentText(),
                show_employer_contrib=self._show_er.isChecked(),
            )
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        self._banner.set_message("Payslip settings saved.", "success")
