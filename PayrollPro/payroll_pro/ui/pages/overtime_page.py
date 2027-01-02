"""Phase 4 Overtime Management page (request, approve, reject, mark paid)."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from payroll_pro.exceptions import PayrollProError
from payroll_pro.models import EmployeeFilter, OvertimeRecord
from payroll_pro.money import format_inr
from payroll_pro.security.permissions import Permission
from payroll_pro.services.attendance_engine import format_minutes_hhmm
from payroll_pro.services.attendance_service import OT_STATUSES
from payroll_pro.services.container import AppContext
from payroll_pro.ui.dialogs.attendance_dialogs import OvertimeDialog
from payroll_pro.ui.widgets import InfoBanner, PageHeader, make_badge, make_card


class OvertimePage(QWidget):
    """Manage Normal Day, Weekly Off, and Holiday overtime with approval workflow."""

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self._records: list[OvertimeRecord] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        header = PageHeader(
            "Overtime Management",
            "Track Normal Day, Weekly Off, and Holiday overtime. Only Approved OT is eligible for Phase 5 payroll.",
        )
        self._add_btn = QPushButton("Record Overtime")
        self._add_btn.setProperty("variant", "primary")
        self._add_btn.clicked.connect(self._on_add)
        header.actions_layout.addWidget(self._add_btn)
        root.addWidget(header)

        self._banner = InfoBanner()
        root.addWidget(self._banner)

        flt = make_card()
        fl = QHBoxLayout(flt)
        fl.setContentsMargins(14, 12, 14, 12)
        fl.setSpacing(8)
        self._search = QLineEdit()
        self._search.setPlaceholderText("Search OT code, Emp ID, name, or reason...")
        self._search.textChanged.connect(self._load_rows)
        self._status = QComboBox()
        self._status.addItem("All Statuses", "")
        for s in OT_STATUSES:
            self._status.addItem(s, s)
        self._status.currentIndexChanged.connect(self._load_rows)
        ref_btn = QPushButton("Refresh")
        ref_btn.clicked.connect(self.refresh)
        fl.addWidget(self._search, 2)
        fl.addWidget(self._status, 1)
        fl.addWidget(ref_btn)
        root.addWidget(flt)

        self._summary_row = QHBoxLayout()
        self._summary_row.setSpacing(8)
        root.addLayout(self._summary_row)

        card = make_card()
        cl = QVBoxLayout(card)
        cl.setContentsMargins(14, 12, 14, 12)
        cl.setSpacing(10)

        bar = QHBoxLayout()
        self._approve_btn = QPushButton("Approve")
        self._approve_btn.clicked.connect(self._on_approve)
        self._reject_btn = QPushButton("Reject")
        self._reject_btn.clicked.connect(self._on_reject)
        self._paid_btn = QPushButton("Mark Paid")
        self._paid_btn.clicked.connect(self._on_paid)
        bar.addWidget(self._approve_btn)
        bar.addWidget(self._reject_btn)
        bar.addWidget(self._paid_btn)
        bar.addStretch()
        cl.addLayout(bar)

        self._table = QTableWidget(0, 10)
        self._table.setHorizontalHeaderLabels(
            ["OT Code", "Date", "Emp ID", "Employee", "Department", "Type", "OT Hrs", "Rate (₹/hr)", "Amount (₹)", "Status"]
        )
        self._table.setAlternatingRowColors(True)
        self._table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._table.verticalHeader().setVisible(False)
        th = self._table.horizontalHeader()
        for col_i in (0, 1, 2, 4, 5, 6, 7, 8, 9):
            th.setSectionResizeMode(col_i, QHeaderView.ResizeMode.ResizeToContents)
        th.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        cl.addWidget(self._table, 1)
        root.addWidget(card, 1)

    def refresh(self) -> None:
        self._banner.clear()
        session = self._ctx.auth.current_session
        if session is None:
            return
        can_manage = session.has_permission(Permission.ATTENDANCE_MANAGE)
        can_approve = session.has_permission(Permission.OVERTIME_APPROVE)
        self._add_btn.setEnabled(can_manage)
        self._approve_btn.setEnabled(can_approve)
        self._reject_btn.setEnabled(can_approve)
        self._paid_btn.setEnabled(can_approve)
        self._load_rows()

    def _load_rows(self) -> None:
        session = self._ctx.auth.current_session
        if session is None:
            return
        try:
            self._records = self._ctx.attendance.list_overtime(
                session,
                status=str(self._status.currentData() or ""),
                search=self._search.text(),
            )
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return

        while self._summary_row.count():
            item = self._summary_row.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        pending_c = sum(1 for r in self._records if r.status == "Pending")
        approved_amt = sum(r.amount_paise for r in self._records if r.status == "Approved")
        paid_amt = sum(r.amount_paise for r in self._records if r.status == "Paid")
        self._summary_row.addWidget(make_badge(f"Entries: {len(self._records)}", "neutral"))
        self._summary_row.addWidget(make_badge(f"Pending: {pending_c}", "warning" if pending_c else "neutral"))
        self._summary_row.addWidget(make_badge(f"Payroll-Eligible (Approved): {format_inr(approved_amt)}", "success"))
        self._summary_row.addWidget(make_badge(f"Paid: {format_inr(paid_amt)}", "info"))
        self._summary_row.addStretch()

        self._table.setRowCount(len(self._records))
        for i, o in enumerate(self._records):
            self._table.setItem(i, 0, QTableWidgetItem(o.ot_code))
            self._table.setItem(i, 1, QTableWidgetItem(o.ot_date))
            self._table.setItem(i, 2, QTableWidgetItem(o.emp_code))
            self._table.setItem(i, 3, QTableWidgetItem(o.employee_name))
            self._table.setItem(i, 4, QTableWidgetItem(o.department_name))
            self._table.setItem(i, 5, QTableWidgetItem(o.ot_type))
            hrs = QTableWidgetItem(format_minutes_hhmm(o.ot_minutes))
            hrs.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self._table.setItem(i, 6, hrs)
            rt = QTableWidgetItem(format_inr(o.rate_paise_per_hr))
            rt.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self._table.setItem(i, 7, rt)
            am = QTableWidgetItem(format_inr(o.amount_paise))
            am.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self._table.setItem(i, 8, am)
            st = QTableWidgetItem(o.status)
            if o.status == "Approved":
                st.setForeground(Qt.GlobalColor.darkGreen)
            elif o.status == "Rejected":
                st.setForeground(Qt.GlobalColor.red)
            self._table.setItem(i, 9, st)

    def _selected(self) -> OvertimeRecord | None:
        row = self._table.currentRow()
        if 0 <= row < len(self._records):
            return self._records[row]
        return None

    def _on_add(self) -> None:
        session = self._ctx.auth.current_session
        if session is None:
            return
        try:
            emps, _ = self._ctx.employees.query_employees(session, EmployeeFilter(limit=10000))
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        if OvertimeDialog(self._ctx, emps, parent=self).exec() == OvertimeDialog.DialogCode.Accepted:
            self._load_rows()
            self._banner.set_message("Overtime entry recorded (Pending approval).", "success")

    def _on_approve(self) -> None:
        rec = self._selected()
        if not rec:
            self._banner.set_message("Select an overtime record first.", "warning")
            return
        remarks, ok = QInputDialog.getText(self, "Approve Overtime", f"Remarks for {rec.ot_code} (optional):")
        if not ok:
            return
        try:
            self._ctx.attendance.approve_overtime(self._ctx.auth.current_session, rec.id, remarks)
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        self._load_rows()
        self._banner.set_message(f"{rec.ot_code} approved (eligible for Phase 5 payroll).", "success")

    def _on_reject(self) -> None:
        rec = self._selected()
        if not rec:
            self._banner.set_message("Select an overtime record first.", "warning")
            return
        remarks, ok = QInputDialog.getText(self, "Reject Overtime", f"Reason for rejecting {rec.ot_code}:")
        if not ok:
            return
        try:
            self._ctx.attendance.reject_overtime(self._ctx.auth.current_session, rec.id, remarks)
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        self._load_rows()
        self._banner.set_message(f"{rec.ot_code} rejected.", "info")

    def _on_paid(self) -> None:
        rec = self._selected()
        if not rec:
            self._banner.set_message("Select an approved overtime record first.", "warning")
            return
        remarks, ok = QInputDialog.getText(self, "Mark Overtime Paid", f"Payment reference/remarks for {rec.ot_code}:")
        if not ok:
            return
        try:
            self._ctx.attendance.mark_overtime_paid(self._ctx.auth.current_session, rec.id, remarks)
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        self._load_rows()
        self._banner.set_message(f"{rec.ot_code} marked as Paid.", "success")
