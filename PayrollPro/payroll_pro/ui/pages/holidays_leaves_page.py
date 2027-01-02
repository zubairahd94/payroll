"""Phase 4 Holidays & Leave Register page."""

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
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from payroll_pro.exceptions import PayrollProError
from payroll_pro.models import EmployeeFilter, Holiday, LeaveRecord
from payroll_pro.security.permissions import Permission
from payroll_pro.services.container import AppContext
from payroll_pro.ui.dialogs.attendance_dialogs import HolidayDialog, LeaveDialog
from payroll_pro.ui.widgets import InfoBanner, PageHeader, make_card


class HolidaysLeavesPage(QWidget):
    """Holiday Master and basic Leave Register (no accrual/balance engine in Phase 4)."""

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self._holidays: list[Holiday] = []
        self._leaves: list[LeaveRecord] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        root.addWidget(
            PageHeader(
                "Holidays & Leave Register",
                "Manage company holidays and record/approve basic employee leaves (Casual, Sick, Earned, LOP, Other).",
            )
        )

        self._banner = InfoBanner()
        root.addWidget(self._banner)

        self._tabs = QTabWidget()
        root.addWidget(self._tabs, 1)

        # Tab 1: Holidays
        h_card = make_card()
        hl = QVBoxLayout(h_card)
        hl.setContentsMargins(14, 12, 14, 12)
        hl.setSpacing(10)

        h_bar = QHBoxLayout()
        self._add_hol_btn = QPushButton("Add Holiday")
        self._add_hol_btn.setProperty("variant", "primary")
        self._add_hol_btn.clicked.connect(self._on_add_holiday)
        self._edit_hol_btn = QPushButton("Edit Selected")
        self._edit_hol_btn.clicked.connect(self._on_edit_holiday)
        h_ref = QPushButton("Refresh")
        h_ref.clicked.connect(self.refresh)
        h_bar.addWidget(self._add_hol_btn)
        h_bar.addWidget(self._edit_hol_btn)
        h_bar.addStretch()
        h_bar.addWidget(h_ref)
        hl.addLayout(h_bar)

        self._hol_table = QTableWidget(0, 5)
        self._hol_table.setHorizontalHeaderLabels(["Date", "Holiday Name", "Type", "Remarks", "Status"])
        self._hol_table.setAlternatingRowColors(True)
        self._hol_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._hol_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._hol_table.verticalHeader().setVisible(False)
        self._hol_table.doubleClicked.connect(self._on_edit_holiday)
        self._hol_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self._hol_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        hl.addWidget(self._hol_table, 1)
        self._tabs.addTab(h_card, "Holiday Master")

        # Tab 2: Leave Register
        l_card = make_card()
        ll = QVBoxLayout(l_card)
        ll.setContentsMargins(14, 12, 14, 12)
        ll.setSpacing(10)

        l_bar = QHBoxLayout()
        self._lv_search = QLineEdit()
        self._lv_search.setPlaceholderText("Search code, employee, or reason...")
        self._lv_search.textChanged.connect(self._load_leaves)
        self._lv_status = QComboBox()
        self._lv_status.addItems(["All Statuses", "Pending", "Approved", "Rejected"])
        self._lv_status.currentIndexChanged.connect(self._load_leaves)

        self._add_lv_btn = QPushButton("Record Leave")
        self._add_lv_btn.setProperty("variant", "primary")
        self._add_lv_btn.clicked.connect(self._on_add_leave)
        self._approve_lv_btn = QPushButton("Approve")
        self._approve_lv_btn.clicked.connect(lambda: self._on_decide_leave(True))
        self._reject_lv_btn = QPushButton("Reject")
        self._reject_lv_btn.clicked.connect(lambda: self._on_decide_leave(False))

        l_bar.addWidget(self._lv_search, 2)
        l_bar.addWidget(self._lv_status, 1)
        l_bar.addWidget(self._add_lv_btn)
        l_bar.addWidget(self._approve_lv_btn)
        l_bar.addWidget(self._reject_lv_btn)
        ll.addLayout(l_bar)

        self._lv_table = QTableWidget(0, 9)
        self._lv_table.setHorizontalHeaderLabels(
            ["Code", "Date", "Emp ID", "Employee", "Department", "Leave Type", "Days", "Reason", "Status"]
        )
        self._lv_table.setAlternatingRowColors(True)
        self._lv_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._lv_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._lv_table.verticalHeader().setVisible(False)
        lh = self._lv_table.horizontalHeader()
        lh.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        lh.setSectionResizeMode(7, QHeaderView.ResizeMode.Stretch)
        ll.addWidget(self._lv_table, 1)
        self._tabs.addTab(l_card, "Leave Register")

    def refresh(self) -> None:
        self._banner.clear()
        session = self._ctx.auth.current_session
        if session is None:
            return
        can_manage = session.has_permission(Permission.ATTENDANCE_MANAGE)
        can_approve = session.has_permission(Permission.OVERTIME_APPROVE)
        self._add_hol_btn.setEnabled(can_approve)
        self._edit_hol_btn.setEnabled(can_approve)
        self._add_lv_btn.setEnabled(can_manage)
        self._approve_lv_btn.setEnabled(can_approve)
        self._reject_lv_btn.setEnabled(can_approve)

        try:
            self._holidays = self._ctx.attendance.list_holidays(session)
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        self._hol_table.setRowCount(len(self._holidays))
        for i, h in enumerate(self._holidays):
            self._hol_table.setItem(i, 0, QTableWidgetItem(h.holiday_date))
            self._hol_table.setItem(i, 1, QTableWidgetItem(h.name))
            self._hol_table.setItem(i, 2, QTableWidgetItem(h.holiday_type))
            self._hol_table.setItem(i, 3, QTableWidgetItem(h.remarks))
            st = QTableWidgetItem("Active" if h.is_active else "Inactive")
            st.setForeground(Qt.GlobalColor.darkGreen if h.is_active else Qt.GlobalColor.red)
            self._hol_table.setItem(i, 4, st)

        self._load_leaves()

    def _load_leaves(self) -> None:
        session = self._ctx.auth.current_session
        if session is None:
            return
        st = self._lv_status.currentText()
        try:
            self._leaves = self._ctx.attendance.list_leaves(
                session,
                approval_status="" if st == "All Statuses" else st,
                search=self._lv_search.text(),
            )
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        self._lv_table.setRowCount(len(self._leaves))
        for i, lv in enumerate(self._leaves):
            self._lv_table.setItem(i, 0, QTableWidgetItem(lv.leave_code))
            self._lv_table.setItem(i, 1, QTableWidgetItem(lv.leave_date))
            self._lv_table.setItem(i, 2, QTableWidgetItem(lv.emp_code))
            self._lv_table.setItem(i, 3, QTableWidgetItem(lv.employee_name))
            self._lv_table.setItem(i, 4, QTableWidgetItem(lv.department_name))
            self._lv_table.setItem(i, 5, QTableWidgetItem(lv.leave_type))
            self._lv_table.setItem(i, 6, QTableWidgetItem(lv.num_days))
            self._lv_table.setItem(i, 7, QTableWidgetItem(lv.reason))
            si = QTableWidgetItem(lv.approval_status)
            if lv.approval_status == "Approved":
                si.setForeground(Qt.GlobalColor.darkGreen)
            elif lv.approval_status == "Rejected":
                si.setForeground(Qt.GlobalColor.red)
            self._lv_table.setItem(i, 8, si)

    def _on_add_holiday(self) -> None:
        if HolidayDialog(self._ctx, parent=self).exec() == HolidayDialog.DialogCode.Accepted:
            self.refresh()
            self._banner.set_message("Holiday added.", "success")

    def _on_edit_holiday(self) -> None:
        session = self._ctx.auth.current_session
        if not session or not session.has_permission(Permission.OVERTIME_APPROVE):
            return
        row = self._hol_table.currentRow()
        if not (0 <= row < len(self._holidays)):
            self._banner.set_message("Select a holiday to edit.", "warning")
            return
        if HolidayDialog(self._ctx, holiday=self._holidays[row], parent=self).exec() == HolidayDialog.DialogCode.Accepted:
            self.refresh()
            self._banner.set_message("Holiday updated.", "success")

    def _on_add_leave(self) -> None:
        session = self._ctx.auth.current_session
        if session is None:
            return
        try:
            emps, _ = self._ctx.employees.query_employees(session, EmployeeFilter(limit=10000))
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        if LeaveDialog(self._ctx, emps, parent=self).exec() == LeaveDialog.DialogCode.Accepted:
            self._load_leaves()
            self._banner.set_message("Leave entry recorded (Pending approval).", "success")

    def _on_decide_leave(self, approve: bool) -> None:
        row = self._lv_table.currentRow()
        if not (0 <= row < len(self._leaves)):
            self._banner.set_message("Select a leave record first.", "warning")
            return
        lv = self._leaves[row]
        verb = "Approve" if approve else "Reject"
        remarks, ok = QInputDialog.getText(self, f"{verb} Leave", f"Decision remarks for {lv.leave_code} (optional):")
        if not ok:
            return
        try:
            self._ctx.attendance.decide_leave(
                self._ctx.auth.current_session, lv.id, approve=approve, decision_remarks=remarks
            )
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        self._load_leaves()
        self._banner.set_message(f"Leave {lv.leave_code} {'approved' if approve else 'rejected'}.", "success")
