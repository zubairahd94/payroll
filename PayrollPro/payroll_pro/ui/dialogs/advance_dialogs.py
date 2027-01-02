"""Dialogs for Employee Advance requests and Advance Recoveries."""

from __future__ import annotations

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDateEdit,
    QDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from payroll_pro.exceptions import PayrollProError
from payroll_pro.models import AdvanceRecovery, Employee, EmployeeAdvance, MasterItem, SessionContext
from payroll_pro.money import format_inr
from payroll_pro.services.advance_service import AdvanceService
from payroll_pro.ui import theme
from payroll_pro.ui.widgets import InfoBanner, make_card


class AdvanceRequestDialog(QDialog):
    """Create a new Employee Advance request (starts in Pending status)."""

    def __init__(
        self,
        service: AdvanceService,
        session: SessionContext,
        employees: list[Employee],
        payment_modes: list[MasterItem],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._service = service
        self._session = session
        self.saved: EmployeeAdvance | None = None

        self.setWindowTitle("New Employee Advance Request")
        self.setModal(True)
        self.setMinimumWidth(520)

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 20)
        root.setSpacing(10)

        t = QLabel("Request Employee Advance")
        t.setStyleSheet(f"font-size: 18px; font-weight: 700; color: {theme.TEXT_PRIMARY};")
        root.addWidget(t)

        self._banner = InfoBanner()
        root.addWidget(self._banner)

        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(8)

        def _l(txt: str) -> QLabel:
            lbl = QLabel(txt)
            lbl.setObjectName("FormLabel")
            return lbl

        self._emp = QComboBox()
        for e in employees:
            if e.is_active:
                self._emp.addItem(f"{e.emp_code} — {e.full_name} ({e.department_name})", e.id)
        grid.addWidget(_l("Employee *"), 0, 0, 1, 2)
        grid.addWidget(self._emp, 1, 0, 1, 2)

        self._date = QDateEdit(QDate.currentDate())
        self._date.setCalendarPopup(True)
        self._date.setDisplayFormat("yyyy-MM-dd")
        grid.addWidget(_l("Advance Date (YYYY-MM-DD) *"), 2, 0)
        grid.addWidget(self._date, 3, 0)

        self._amount = QLineEdit()
        self._amount.setPlaceholderText("e.g., 5000.00")
        grid.addWidget(_l("Advance Amount (₹) *"), 2, 1)
        grid.addWidget(self._amount, 3, 1)

        self._mode = QComboBox()
        for pm in payment_modes:
            if pm.is_active:
                self._mode.addItem(pm.name, pm.id)
        grid.addWidget(_l("Payment Mode *"), 4, 0)
        grid.addWidget(self._mode, 5, 0)

        self._ref = QLineEdit()
        self._ref.setPlaceholderText("Optional voucher / UTR reference")
        grid.addWidget(_l("Reference Number"), 4, 1)
        grid.addWidget(self._ref, 5, 1)

        self._reason = QLineEdit()
        self._reason.setPlaceholderText("e.g., Medical emergency, festival advance")
        grid.addWidget(_l("Reason for Advance *"), 6, 0, 1, 2)
        grid.addWidget(self._reason, 7, 0, 1, 2)

        self._remarks = QPlainTextEdit()
        self._remarks.setFixedHeight(64)
        self._remarks.setPlaceholderText("Additional remarks (optional)")
        grid.addWidget(_l("Remarks"), 8, 0, 1, 2)
        grid.addWidget(self._remarks, 9, 0, 1, 2)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        root.addLayout(grid)

        btns = QHBoxLayout()
        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        btns.addStretch()
        btns.addWidget(cancel_btn)
        save_btn = QPushButton("Submit Request")
        save_btn.setProperty("variant", "primary")
        save_btn.setDefault(True)
        save_btn.clicked.connect(self._on_save)
        btns.addWidget(save_btn)
        root.addLayout(btns)

    def _on_save(self) -> None:
        self._banner.clear()
        emp_id = self._emp.currentData()
        mode_id = self._mode.currentData()
        if emp_id is None:
            self._banner.set_message("No active employees available.", "danger")
            return
        if mode_id is None:
            self._banner.set_message("No active payment modes available.", "danger")
            return
        try:
            self.saved = self._service.request_advance(
                self._session,
                employee_id=int(emp_id),
                advance_date=self._date.date().toString("yyyy-MM-dd"),
                amount_rupees=self._amount.text(),
                reason=self._reason.text(),
                payment_mode_id=int(mode_id),
                reference_number=self._ref.text(),
                remarks=self._remarks.toPlainText(),
            )
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        self.accept()


class AdvanceRecoveryDialog(QDialog):
    """Record a partial or full advance recovery against paid advances."""

    def __init__(
        self,
        service: AdvanceService,
        session: SessionContext,
        employees: list[Employee],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._service = service
        self._session = session
        self.saved: AdvanceRecovery | None = None

        self.setWindowTitle("Record Advance Recovery")
        self.setModal(True)
        self.setMinimumWidth(540)

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 20)
        root.setSpacing(10)

        t = QLabel("Record Advance Recovery")
        t.setStyleSheet(f"font-size: 18px; font-weight: 700; color: {theme.TEXT_PRIMARY};")
        root.addWidget(t)

        self._banner = InfoBanner()
        root.addWidget(self._banner)

        le = QLabel("Employee *")
        le.setObjectName("FormLabel")
        self._emp = QComboBox()
        for e in employees:
            self._emp.addItem(f"{e.emp_code} — {e.full_name} ({e.department_name})", e.id)
        self._emp.currentIndexChanged.connect(self._refresh_balance)
        root.addWidget(le)
        root.addWidget(self._emp)

        # Balance readout card
        bal_card = make_card(subtle=True)
        bl = QHBoxLayout(bal_card)
        bl.setContentsMargins(14, 10, 14, 10)
        self._paid_lbl = QLabel("Paid: ₹0.00")
        self._rec_lbl = QLabel("Recovered: ₹0.00")
        self._out_lbl = QLabel("Outstanding: ₹0.00")
        self._out_lbl.setStyleSheet(f"font-size: 13.5px; font-weight: 800; color: {theme.DANGER_TEXT};")
        bl.addWidget(self._paid_lbl)
        bl.addStretch()
        bl.addWidget(self._rec_lbl)
        bl.addStretch()
        bl.addWidget(self._out_lbl)
        root.addWidget(bal_card)

        lt = QLabel("Allocate To")
        lt.setObjectName("FormLabel")
        self._target = QComboBox()
        root.addWidget(lt)
        root.addWidget(self._target)

        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(8)
        ld = QLabel("Recovery Date (YYYY-MM-DD) *")
        ld.setObjectName("FormLabel")
        self._date = QDateEdit(QDate.currentDate())
        self._date.setCalendarPopup(True)
        self._date.setDisplayFormat("yyyy-MM-dd")
        grid.addWidget(ld, 0, 0)
        grid.addWidget(self._date, 1, 0)

        la = QLabel("Recovery Amount (₹) *")
        la.setObjectName("FormLabel")
        self._amount = QLineEdit()
        self._amount.setPlaceholderText("e.g., 1000.00")
        grid.addWidget(la, 0, 1)
        grid.addWidget(self._amount, 1, 1)
        root.addLayout(grid)

        lr = QLabel("Recovery Reference (Unique if provided)")
        lr.setObjectName("FormLabel")
        self._ref = QLineEdit()
        self._ref.setPlaceholderText("e.g., RCPT-2027-001")
        root.addWidget(lr)
        root.addWidget(self._ref)

        lrm = QLabel("Remarks (Optional)")
        lrm.setObjectName("FormLabel")
        self._remarks = QPlainTextEdit()
        self._remarks.setFixedHeight(60)
        root.addWidget(lrm)
        root.addWidget(self._remarks)

        btns = QHBoxLayout()
        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        btns.addStretch()
        btns.addWidget(cancel_btn)
        save_btn = QPushButton("Record Recovery")
        save_btn.setProperty("variant", "primary")
        save_btn.setDefault(True)
        save_btn.clicked.connect(self._on_save)
        btns.addWidget(save_btn)
        root.addLayout(btns)

        self._refresh_balance()

    def _refresh_balance(self) -> None:
        emp_id = self._emp.currentData()
        self._target.clear()
        self._target.addItem("Auto-allocate FIFO across oldest paid advances", None)
        if emp_id is None:
            return
        try:
            paid, rec, out = self._service.get_employee_balance(self._session, int(emp_id))
            advs = self._service.list_recoverable_advances(self._session, int(emp_id))
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        self._paid_lbl.setText(f"Paid: {format_inr(paid)}")
        self._rec_lbl.setText(f"Recovered: {format_inr(rec)}")
        self._out_lbl.setText(f"Outstanding: {format_inr(out)}")
        for a in advs:
            self._target.addItem(
                f"{a.advance_number} — Remaining: {format_inr(a.outstanding_paise)} ({a.advance_date})",
                a.id,
            )

    def _on_save(self) -> None:
        self._banner.clear()
        emp_id = self._emp.currentData()
        if emp_id is None:
            self._banner.set_message("Please select an employee.", "danger")
            return
        target_id = self._target.currentData()
        try:
            self.saved = self._service.record_recovery(
                self._session,
                employee_id=int(emp_id),
                recovery_date=self._date.date().toString("yyyy-MM-dd"),
                amount_rupees=self._amount.text(),
                recovery_reference=self._ref.text(),
                remarks=self._remarks.toPlainText(),
                target_advance_id=int(target_id) if target_id is not None else None,
            )
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        self.accept()
