"""Phase 6 Salary Payment Register UI page."""

from __future__ import annotations

from datetime import date

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDateEdit,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from payroll_pro.exceptions import PayrollProError
from payroll_pro.models import MasterItem, SalaryPaymentRecord
from payroll_pro.money import format_inr
from payroll_pro.security.permissions import Permission
from payroll_pro.services.container import AppContext
from payroll_pro.services.payment_service import PAYMENT_STATUSES
from payroll_pro.ui.dialogs.payslip_dialogs import UpdatePaymentDialog
from payroll_pro.ui.widgets import InfoBanner, PageHeader, make_badge, make_card


class PaymentRegisterPage(QWidget):
    """Track Cash/Bank salary payments independently of payslip generation."""

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self._items: list[SalaryPaymentRecord] = []
        self._modes: list[MasterItem] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(12)

        header = PageHeader(
            "Salary Payment Register",
            "Sync finalized payroll into Pending payment rows and record Cash/Bank payment status and references manually.",
        )
        self._sync_btn = QPushButton("Sync Finalized Payroll")
        self._sync_btn.setProperty("variant", "primary")
        self._sync_btn.clicked.connect(self._on_sync)
        header.actions_layout.addWidget(self._sync_btn)
        root.addWidget(header)

        self._banner = InfoBanner()
        root.addWidget(self._banner)

        # Filters
        flt = make_card()
        fl = QHBoxLayout(flt)
        fl.setContentsMargins(14, 10, 14, 10)
        fl.setSpacing(8)
        self._month = QComboBox()
        self._month.addItem("All Months", None)
        for m in range(1, 13):
            self._month.addItem(date(2000, m, 1).strftime("%B"), m)
        self._year = QSpinBox()
        self._year.setRange(2000, 2100)
        self._year.setValue(date.today().year)
        self._dept = QComboBox()
        self._dept.addItem("All Departments", None)
        self._status = QComboBox()
        self._status.addItem("All Statuses", "")
        for s in PAYMENT_STATUSES:
            self._status.addItem(s, s)
        self._mode_filter = QComboBox()
        self._mode_filter.addItem("All Modes", "")
        self._search = QLineEdit()
        self._search.setPlaceholderText("Emp ID, name, ref...")
        self._search.returnPressed.connect(self._load_rows)
        go_btn = QPushButton("Apply")
        go_btn.clicked.connect(self._load_rows)

        fl.addWidget(QLabel("Month"))
        fl.addWidget(self._month)
        fl.addWidget(QLabel("Year"))
        fl.addWidget(self._year)
        fl.addWidget(self._dept, 1)
        fl.addWidget(self._status)
        fl.addWidget(self._mode_filter)
        fl.addWidget(self._search, 1)
        fl.addWidget(go_btn)
        root.addWidget(flt)

        # Persistent KPI summary badges
        stats = QHBoxLayout()
        stats.setSpacing(8)
        self._b_pending = make_badge("Pending: 0 (₹0.00)", "warning")
        self._b_paid = make_badge("Paid: 0 (₹0.00)", "success")
        self._b_failed = make_badge("Failed: 0 (₹0.00)", "danger")
        self._b_cancelled = make_badge("Cancelled: 0 (₹0.00)", "neutral")
        stats.addWidget(self._b_pending)
        stats.addWidget(self._b_paid)
        stats.addWidget(self._b_failed)
        stats.addWidget(self._b_cancelled)
        stats.addStretch()
        root.addLayout(stats)

        # Table + actions card
        card = make_card()
        cl = QVBoxLayout(card)
        cl.setContentsMargins(14, 10, 14, 10)
        cl.setSpacing(8)

        bar = QHBoxLayout()
        self._edit_btn = QPushButton("Update Selected Payment")
        self._edit_btn.clicked.connect(self._on_edit_single)
        bar.addWidget(self._edit_btn)
        bar.addSpacing(12)
        bar.addWidget(QLabel("Bulk:"))
        self._bulk_status = QComboBox()
        self._bulk_status.addItems(list(PAYMENT_STATUSES))
        self._bulk_date = QDateEdit()
        self._bulk_date.setCalendarPopup(True)
        self._bulk_date.setDisplayFormat("yyyy-MM-dd")
        self._bulk_date.setDate(QDate.currentDate())
        self._bulk_ref = QLineEdit()
        self._bulk_ref.setPlaceholderText("Ref prefix (optional)")
        self._bulk_ref.setMaximumWidth(150)
        self._bulk_btn = QPushButton("Update Selected Rows")
        self._bulk_btn.clicked.connect(self._on_bulk_update)
        bar.addWidget(self._bulk_status)
        bar.addWidget(self._bulk_date)
        bar.addWidget(self._bulk_ref)
        bar.addWidget(self._bulk_btn)
        bar.addStretch()
        cl.addLayout(bar)

        self._table = QTableWidget(0, 9)
        self._table.setHorizontalHeaderLabels([
            "Period",
            "Emp ID",
            "Employee",
            "Department",
            "Net Salary",
            "Payment Mode",
            "Payment Date",
            "Transaction Ref",
            "Status",
        ])
        self._table.setAlternatingRowColors(True)
        self._table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self._table.verticalHeader().setVisible(False)
        self._table.doubleClicked.connect(self._on_edit_single)
        th = self._table.horizontalHeader()
        for c in (0, 1, 3, 4, 5, 6, 7, 8):
            th.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        th.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        cl.addWidget(self._table, 1)
        root.addWidget(card, 1)

    def refresh(self) -> None:
        self._banner.clear()
        session = self._ctx.auth.current_session
        if session is None:
            return
        can_manage = session.has_permission(Permission.PAYMENTS_MANAGE)
        self._sync_btn.setEnabled(can_manage)
        self._edit_btn.setEnabled(can_manage)
        self._bulk_btn.setEnabled(can_manage)
        try:
            depts = self._ctx.masters.list_departments(session)
            self._modes = self._ctx.masters.list_payment_modes(session)
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return

        cur_d = self._dept.currentData()
        self._dept.blockSignals(True)
        self._dept.clear()
        self._dept.addItem("All Departments", None)
        for d in depts:
            self._dept.addItem(d.name, d.id)
        self._dept.setCurrentIndex(max(0, self._dept.findData(cur_d)))
        self._dept.blockSignals(False)

        cur_m = self._mode_filter.currentData()
        self._mode_filter.blockSignals(True)
        self._mode_filter.clear()
        self._mode_filter.addItem("All Modes", "")
        for pm in self._modes:
            self._mode_filter.addItem(pm.name, pm.name)
        self._mode_filter.setCurrentIndex(max(0, self._mode_filter.findData(cur_m)))
        self._mode_filter.blockSignals(False)

        self._load_rows()

    def _load_rows(self) -> None:
        session = self._ctx.auth.current_session
        if session is None:
            return
        m = self._month.currentData()
        d = self._dept.currentData()
        try:
            self._items = self._ctx.payments.list_payments(
                session,
                year=self._year.value(),
                month=int(m) if m is not None else None,
                department_id=int(d) if d is not None else None,
                status=str(self._status.currentData() or ""),
                payment_mode_name=str(self._mode_filter.currentData() or ""),
                search=self._search.text(),
            )
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return

        totals: dict[str, list[int]] = {s: [0, 0] for s in PAYMENT_STATUSES}
        self._table.setRowCount(len(self._items))
        for i, p in enumerate(self._items):
            if p.status in totals:
                totals[p.status][0] += 1
                totals[p.status][1] += p.net_salary_paise
            self._table.setItem(i, 0, QTableWidgetItem(f"{p.period_year}-{p.period_month:02d}"))
            self._table.setItem(i, 1, QTableWidgetItem(p.emp_code))
            self._table.setItem(i, 2, QTableWidgetItem(p.employee_name))
            self._table.setItem(i, 3, QTableWidgetItem(p.department_name))
            ni = QTableWidgetItem(format_inr(p.net_salary_paise))
            ni.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self._table.setItem(i, 4, ni)
            self._table.setItem(i, 5, QTableWidgetItem(p.payment_mode_name or "—"))
            self._table.setItem(i, 6, QTableWidgetItem(p.payment_date or "—"))
            self._table.setItem(i, 7, QTableWidgetItem(p.transaction_reference or "—"))
            st = QTableWidgetItem(p.status)
            st.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            if p.status == "Paid":
                st.setForeground(Qt.GlobalColor.darkGreen)
            elif p.status == "Failed":
                st.setForeground(Qt.GlobalColor.red)
            elif p.status == "Pending":
                st.setForeground(Qt.GlobalColor.darkYellow)
            self._table.setItem(i, 8, st)

        self._b_pending.setText(f"Pending: {totals['Pending'][0]} ({format_inr(totals['Pending'][1])})")
        self._b_paid.setText(f"Paid: {totals['Paid'][0]} ({format_inr(totals['Paid'][1])})")
        self._b_failed.setText(f"Failed: {totals['Failed'][0]} ({format_inr(totals['Failed'][1])})")
        self._b_cancelled.setText(f"Cancelled: {totals['Cancelled'][0]} ({format_inr(totals['Cancelled'][1])})")

    def _on_sync(self) -> None:
        m = self._month.currentData()
        try:
            created = self._ctx.payments.sync_from_finalized_payroll(
                self._ctx.auth.current_session,
                year=self._year.value(),
                month=int(m) if m is not None else None,
            )
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        self._load_rows()
        self._banner.set_message(
            f"Synced {created} new Pending payment record(s) from Finalized/Paid payroll.",
            "success" if created else "info",
        )

    def _on_edit_single(self) -> None:
        session = self._ctx.auth.current_session
        if not session or not session.has_permission(Permission.PAYMENTS_MANAGE):
            return
        row = self._table.currentRow()
        if not (0 <= row < len(self._items)):
            self._banner.set_message("Select a payment row to update.", "warning")
            return
        if UpdatePaymentDialog(self._ctx, self._items[row], self._modes, parent=self).exec():
            self._load_rows()
            self._banner.set_message("Payment record updated.", "success")

    def _on_bulk_update(self) -> None:
        rows = sorted({idx.row() for idx in self._table.selectionModel().selectedRows()})
        ids = [self._items[r].id for r in rows if 0 <= r < len(self._items)]
        if not ids:
            self._banner.set_message("Select one or more rows for bulk status update.", "warning")
            return
        status = self._bulk_status.currentText()
        if (
            QMessageBox.question(
                self,
                "Confirm Bulk Payment Update",
                f"Update {len(ids)} selected payment record(s) to '{status}'?",
            )
            != QMessageBox.StandardButton.Yes
        ):
            return
        try:
            cnt = self._ctx.payments.bulk_update_status(
                self._ctx.auth.current_session,
                ids,
                status=status,
                payment_date=self._bulk_date.date().toString("yyyy-MM-dd"),
                reference_prefix=self._bulk_ref.text(),
            )
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        self._load_rows()
        self._banner.set_message(f"Updated {cnt} payment record(s) to '{status}'.", "success")
