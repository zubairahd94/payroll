"""Employee Advances page: request, approve, reject, and mark approved advances as Paid."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from payroll_pro.exceptions import PayrollProError
from payroll_pro.models import EmployeeAdvance, EmployeeFilter
from payroll_pro.money import format_inr
from payroll_pro.security.permissions import Permission
from payroll_pro.services.container import AppContext
from payroll_pro.ui import theme
from payroll_pro.ui.dialogs.advance_dialogs import AdvanceRequestDialog
from payroll_pro.ui.widgets import InfoBanner, PageHeader, StatCard, make_card


class AdvancesPage(QWidget):
    """Manage employee advance lifecycle (Pending -> Approved/Rejected -> Paid -> Recovered)."""

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self._advances: list[EmployeeAdvance] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        header = PageHeader(
            "Employee Advances",
            "Request advances, approve/reject requests, and mark only approved advances as Paid.",
        )
        self._new_btn = QPushButton("+ New Advance Request")
        self._new_btn.setProperty("variant", "primary")
        self._new_btn.clicked.connect(self._on_new)
        header.actions_layout.addWidget(self._new_btn)
        root.addWidget(header)

        self._banner = InfoBanner()
        root.addWidget(self._banner)

        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(12)
        self._card_pending = StatCard("PENDING APPROVAL", "0", "Awaiting decision", "clock", "#D97706")
        self._card_paid = StatCard("TOTAL DISBURSED", "₹0.00", "Paid advances", "wallet", "#2563EB")
        self._card_out = StatCard("OUTSTANDING BALANCE", "₹0.00", "Remaining to recover", "shield", "#DC2626")
        kpi_row.addWidget(self._card_pending)
        kpi_row.addWidget(self._card_paid)
        kpi_row.addWidget(self._card_out)
        root.addLayout(kpi_row)

        tb_card = make_card()
        tb = QHBoxLayout(tb_card)
        tb.setContentsMargins(14, 10, 14, 10)
        tb.setSpacing(8)
        self._search = QLineEdit()
        self._search.setPlaceholderText("Search advance no, employee ID, name, or reason...")
        self._search.setClearButtonEnabled(True)
        self._search.returnPressed.connect(self._load)
        tb.addWidget(self._search, 2)

        self._status = QComboBox()
        self._status.addItems([
            "All Statuses", "Pending", "Approved", "Rejected",
            "Paid", "Partially Recovered", "Fully Recovered",
        ])
        self._status.currentIndexChanged.connect(self._load)
        tb.addWidget(self._status, 1)

        ref_btn = QPushButton("Refresh")
        ref_btn.clicked.connect(self.refresh)
        tb.addWidget(ref_btn)
        root.addWidget(tb_card)

        card = make_card()
        cl = QVBoxLayout(card)
        cl.setContentsMargins(14, 12, 14, 12)
        cl.setSpacing(10)

        self._table = QTableWidget(0, 10)
        self._table.setHorizontalHeaderLabels(
            [
                "Advance No", "Emp ID", "Employee Name", "Date", "Mode",
                "Amount (₹)", "Recovered (₹)", "Balance (₹)", "Status", "Approved By",
            ]
        )
        self._table.setAlternatingRowColors(True)
        self._table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self._table.verticalHeader().setVisible(False)
        self._table.itemSelectionChanged.connect(self._update_buttons)
        hdr = self._table.horizontalHeader()
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        for c in (0, 1, 3, 4, 5, 6, 7, 8, 9):
            hdr.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        cl.addWidget(self._table, 1)

        bar = QHBoxLayout()
        self._count_lbl = QLabel("0 advances")
        self._count_lbl.setStyleSheet(f"font-size: 12px; color: {theme.TEXT_MUTED};")
        bar.addWidget(self._count_lbl)
        bar.addStretch()

        self._approve_btn = QPushButton("Approve")
        self._approve_btn.setProperty("variant", "primary")
        self._approve_btn.clicked.connect(self._on_approve)
        self._reject_btn = QPushButton("Reject")
        self._reject_btn.setProperty("variant", "danger")
        self._reject_btn.clicked.connect(self._on_reject)
        self._pay_btn = QPushButton("Mark as Paid")
        self._pay_btn.clicked.connect(self._on_pay)

        bar.addWidget(self._approve_btn)
        bar.addWidget(self._reject_btn)
        bar.addWidget(self._pay_btn)
        cl.addLayout(bar)
        root.addWidget(card, 1)

    def _can_manage(self) -> bool:
        s = self._ctx.auth.current_session
        return s is not None and s.has_permission(Permission.ADVANCES_MANAGE)

    def _selected(self) -> EmployeeAdvance | None:
        row = self._table.currentRow()
        if 0 <= row < len(self._advances):
            return self._advances[row]
        return None

    def refresh(self) -> None:
        self._banner.clear()
        can_manage = self._can_manage()
        self._new_btn.setVisible(can_manage)
        self._approve_btn.setVisible(can_manage)
        self._reject_btn.setVisible(can_manage)
        self._pay_btn.setVisible(can_manage)
        self._load()

    def _load(self) -> None:
        session = self._ctx.auth.current_session
        if session is None:
            return
        st = self._status.currentText()
        try:
            all_advs = self._ctx.advances.list_advances(session)
            self._advances = self._ctx.advances.list_advances(
                session,
                status="" if st == "All Statuses" else st,
                search=self._search.text().strip(),
            )
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return

        pending_cnt = sum(1 for a in all_advs if a.status == "Pending")
        paid_tot = sum(a.amount_paise for a in all_advs if a.status in ("Paid", "Partially Recovered", "Fully Recovered"))
        out_tot = sum(a.outstanding_paise for a in all_advs)
        self._card_pending.update_values(str(pending_cnt))
        self._card_paid.update_values(format_inr(paid_tot))
        self._card_out.update_values(format_inr(out_tot))

        self._table.setRowCount(0)
        for i, a in enumerate(self._advances):
            self._table.insertRow(i)
            self._table.setItem(i, 0, QTableWidgetItem(a.advance_number))
            self._table.setItem(i, 1, QTableWidgetItem(a.emp_code))
            self._table.setItem(i, 2, QTableWidgetItem(a.employee_name))
            self._table.setItem(i, 3, QTableWidgetItem(a.advance_date))
            self._table.setItem(i, 4, QTableWidgetItem(a.payment_mode_name))
            for col_i, val in ((5, a.amount_paise), (6, a.recovered_paise), (7, a.outstanding_paise)):
                it = QTableWidgetItem(format_inr(val, with_symbol=False))
                it.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self._table.setItem(i, col_i, it)
            st_it = QTableWidgetItem(a.status)
            st_it.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            if a.status in ("Approved", "Fully Recovered"):
                st_it.setForeground(Qt.GlobalColor.darkGreen)
            elif a.status == "Rejected":
                st_it.setForeground(Qt.GlobalColor.red)
            elif a.status in ("Paid", "Partially Recovered"):
                st_it.setForeground(Qt.GlobalColor.darkBlue)
            else:
                st_it.setForeground(Qt.GlobalColor.darkYellow)
            self._table.setItem(i, 8, st_it)
            self._table.setItem(i, 9, QTableWidgetItem(a.approved_by_name or "—"))

        self._count_lbl.setText(f"{len(self._advances)} advance record(s)")
        self._update_buttons()

    def _update_buttons(self) -> None:
        sel = self._selected()
        can = self._can_manage() and sel is not None
        self._approve_btn.setEnabled(can and sel.status == "Pending")
        self._reject_btn.setEnabled(can and sel.status == "Pending")
        self._pay_btn.setEnabled(can and sel.status == "Approved")

    def _on_new(self) -> None:
        session = self._ctx.auth.current_session
        if session is None:
            return
        emps, _ = self._ctx.employees.query_employees(session, EmployeeFilter(status="Active", limit=10000))
        modes = self._ctx.masters.list_payment_modes(session, active_only=True)
        dlg = AdvanceRequestDialog(self._ctx.advances, session, emps, modes, parent=self)
        if dlg.exec():
            self.refresh()
            if dlg.saved:
                self._banner.set_message(
                    f"Advance request {dlg.saved.advance_number} submitted (Pending).", "success"
                )

    def _on_approve(self) -> None:
        session = self._ctx.auth.current_session
        sel = self._selected()
        if session is None or sel is None:
            return
        reply = QMessageBox.question(
            self,
            "Approve Advance",
            f"Approve advance {sel.advance_number} of {format_inr(sel.amount_paise)} "
            f"for {sel.emp_code} ({sel.employee_name})?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        try:
            self._ctx.advances.approve_advance(session, sel.id)
            self.refresh()
            self._banner.set_message(f"Approved advance {sel.advance_number}.", "success")
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")

    def _on_reject(self) -> None:
        session = self._ctx.auth.current_session
        sel = self._selected()
        if session is None or sel is None:
            return
        remarks, ok = QInputDialog.getText(
            self, f"Reject Advance — {sel.advance_number}", "Reason for rejection (optional):"
        )
        if not ok:
            return
        try:
            self._ctx.advances.reject_advance(session, sel.id, decision_remarks=remarks)
            self.refresh()
            self._banner.set_message(f"Rejected advance {sel.advance_number}.", "success")
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")

    def _on_pay(self) -> None:
        session = self._ctx.auth.current_session
        sel = self._selected()
        if session is None or sel is None:
            return
        ref, ok = QInputDialog.getText(
            self,
            f"Mark Advance Paid — {sel.advance_number}",
            f"Confirm payment of {format_inr(sel.amount_paise)} ({sel.payment_mode_name}) "
            f"to {sel.employee_name}.\n\nEnter payment reference / voucher number (optional):",
            text=sel.reference_number,
        )
        if not ok:
            return
        try:
            self._ctx.advances.mark_advance_paid(session, sel.id, paid_reference=ref)
            self.refresh()
            self._banner.set_message(
                f"Advance {sel.advance_number} marked as Paid.", "success"
            )
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
