"""Phase 6 dialogs for Payslip HTML Preview/Print, Bank Details, and Payment Status Update."""

from __future__ import annotations

from datetime import date

from PySide6.QtCore import QDate, Qt
from PySide6.QtGui import QPageLayout, QPageSize, QTextDocument
from PySide6.QtPrintSupport import QPrintDialog, QPrinter
from PySide6.QtWidgets import (
    QComboBox,
    QDateEdit,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from payroll_pro.exceptions import PayrollProError
from payroll_pro.models import Employee, MasterItem, SalaryPaymentRecord
from payroll_pro.money import format_inr
from payroll_pro.services.container import AppContext
from payroll_pro.services.payment_service import PAYMENT_STATUSES
from payroll_pro.ui.widgets import InfoBanner


class PayslipPreviewDialog(QDialog):
    """Displays formatted HTML payslip preview with direct Print button."""

    def __init__(self, title: str, html_content: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._html = html_content
        self.setWindowTitle(title)
        self.resize(780, 680)

        root = QVBoxLayout(self)
        browser = QTextBrowser()
        browser.setHtml(html_content)
        root.addWidget(browser, 1)

        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        print_btn = QPushButton("Print")
        print_btn.setProperty("variant", "primary")
        print_btn.clicked.connect(self._on_print)
        btns.addButton(print_btn, QDialogButtonBox.ButtonRole.ActionRole)
        btns.rejected.connect(self.reject)
        btns.accepted.connect(self.accept)
        root.addWidget(btns)

    def _on_print(self) -> None:
        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        printer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
        printer.setPageOrientation(QPageLayout.Orientation.Portrait)
        if QPrintDialog(printer, self).exec() == QPrintDialog.DialogCode.Accepted:
            doc = QTextDocument()
            doc.setHtml(self._html)
            doc.print_(printer)


class BankDetailDialog(QDialog):
    """Add or update securely stored employee bank account details (never logged raw)."""

    def __init__(self, ctx: AppContext, employees: list[Employee], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self.setWindowTitle("Save Employee Bank Details")
        self.setMinimumWidth(440)

        root = QVBoxLayout(self)
        root.setSpacing(10)
        self._banner = InfoBanner()
        root.addWidget(self._banner)

        form = QFormLayout()
        form.setSpacing(8)
        self._emp = QComboBox()
        for e in employees:
            self._emp.addItem(f"{e.emp_code} — {e.full_name}", e.id)
        form.addRow("Employee *", self._emp)
        self._holder = QLineEdit()
        form.addRow("Account Holder Name *", self._holder)
        self._bank = QLineEdit()
        form.addRow("Bank Name *", self._bank)
        self._acct = QLineEdit()
        self._acct.setEchoMode(QLineEdit.EchoMode.PasswordEchoOnEdit)
        self._acct.setPlaceholderText("Stored locally; masked in lists and never logged")
        form.addRow("Account Number *", self._acct)
        self._ifsc = QLineEdit()
        form.addRow("IFSC Code *", self._ifsc)
        self._branch = QLineEdit()
        form.addRow("Branch", self._branch)
        root.addLayout(form)

        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        btns.accepted.connect(self._on_save)
        btns.rejected.connect(self.reject)
        root.addWidget(btns)

    def _on_save(self) -> None:
        self._banner.clear()
        eid = self._emp.currentData()
        if eid is None:
            self._banner.set_message("Select an employee.", "warning")
            return
        try:
            self._ctx.bank_export.save_bank_detail(
                self._ctx.auth.current_session,
                employee_id=int(eid),
                account_holder_name=self._holder.text(),
                bank_name=self._bank.text(),
                account_number=self._acct.text(),
                ifsc_code=self._ifsc.text(),
                branch=self._branch.text(),
            )
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        self.accept()


class UpdatePaymentDialog(QDialog):
    """Update individual salary payment mode, date, reference, status, and remarks."""

    def __init__(
        self,
        ctx: AppContext,
        rec: SalaryPaymentRecord,
        payment_modes: list[MasterItem],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self._rec = rec
        self.setWindowTitle(f"Update Payment — {rec.emp_code} ({rec.period_year}-{rec.period_month:02d})")
        self.setMinimumWidth(440)

        root = QVBoxLayout(self)
        root.setSpacing(10)
        self._banner = InfoBanner()
        root.addWidget(self._banner)

        root.addWidget(QLabel(f"<b>{rec.emp_code} — {rec.employee_name}</b>  •  Net: <b>{format_inr(rec.net_salary_paise)}</b>"))
        form = QFormLayout()
        form.setSpacing(8)
        self._status = QComboBox()
        self._status.addItems(list(PAYMENT_STATUSES))
        self._status.setCurrentText(rec.status)
        form.addRow("Payment Status *", self._status)

        self._mode = QComboBox()
        self._mode.addItem("(Unassigned)", None)
        for pm in payment_modes:
            if pm.is_active:
                self._mode.addItem(pm.name, pm.id)
        idx = self._mode.findData(rec.payment_mode_id)
        if idx >= 0:
            self._mode.setCurrentIndex(idx)
        form.addRow("Payment Mode", self._mode)

        self._date = QDateEdit()
        self._date.setCalendarPopup(True)
        self._date.setDisplayFormat("yyyy-MM-dd")
        if rec.payment_date:
            d = date.fromisoformat(rec.payment_date)
            self._date.setDate(QDate(d.year, d.month, d.day))
        else:
            self._date.setDate(QDate.currentDate())
        form.addRow("Payment Date", self._date)

        self._ref = QLineEdit(rec.transaction_reference)
        form.addRow("Transaction Reference", self._ref)
        self._remarks = QLineEdit(rec.remarks)
        form.addRow("Remarks", self._remarks)
        root.addLayout(form)

        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        btns.accepted.connect(self._on_save)
        btns.rejected.connect(self.reject)
        root.addWidget(btns)

    def _on_save(self) -> None:
        self._banner.clear()
        pm_id = self._mode.currentData()
        try:
            self._ctx.payments.update_payment(
                self._ctx.auth.current_session,
                self._rec.id,
                status=self._status.currentText(),
                payment_mode_id=int(pm_id) if pm_id is not None else None,
                payment_date=self._date.date().toString("yyyy-MM-dd"),
                transaction_reference=self._ref.text(),
                remarks=self._remarks.text(),
            )
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        self.accept()
