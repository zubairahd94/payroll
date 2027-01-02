"""Phase 4 Daily Attendance Entry, Bulk Entry, Corrections, History & Approval page."""

from __future__ import annotations

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDateEdit,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from payroll_pro.exceptions import PayrollProError
from payroll_pro.models import AttendanceRecord, EmployeeFilter
from payroll_pro.security.permissions import Permission
from payroll_pro.services.attendance_engine import format_minutes_hhmm
from payroll_pro.services.attendance_service import ATTENDANCE_STATUSES
from payroll_pro.services.container import AppContext
from payroll_pro.ui.dialogs.attendance_dialogs import (
    AttendanceEntryDialog,
    AttendanceHistoryDialog,
    BulkAttendanceDialog,
)
from payroll_pro.ui.widgets import InfoBanner, PageHeader, make_card


class AttendancePage(QWidget):
    """Manage daily attendance with individual/bulk entry, corrections, history, and approvals."""

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self._records: list[AttendanceRecord] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        header = PageHeader(
            "Daily Attendance",
            "Record individual or bulk department-wise attendance, correct entries with audit history, and approve records.",
        )
        self._bulk_btn = QPushButton("Bulk Entry")
        self._bulk_btn.clicked.connect(self._on_bulk)
        self._add_btn = QPushButton("Add Entry")
        self._add_btn.setProperty("variant", "primary")
        self._add_btn.clicked.connect(self._on_add)
        header.actions_layout.addWidget(self._bulk_btn)
        header.actions_layout.addWidget(self._add_btn)
        root.addWidget(header)

        self._banner = InfoBanner()
        root.addWidget(self._banner)

        # Filters bar
        flt = make_card()
        fl = QHBoxLayout(flt)
        fl.setContentsMargins(14, 12, 14, 12)
        fl.setSpacing(8)

        self._from = QDateEdit()
        self._from.setCalendarPopup(True)
        self._from.setDisplayFormat("yyyy-MM-dd")
        self._from.setDate(QDate.currentDate().addDays(-7))
        self._to = QDateEdit()
        self._to.setCalendarPopup(True)
        self._to.setDisplayFormat("yyyy-MM-dd")
        self._to.setDate(QDate.currentDate())

        self._dept = QComboBox()
        self._dept.addItem("All Departments", None)
        self._status = QComboBox()
        self._status.addItem("All Statuses", "")
        for s in ATTENDANCE_STATUSES:
            self._status.addItem(s, s)
        self._search = QLineEdit()
        self._search.setPlaceholderText("Search Emp ID or name...")
        self._search.returnPressed.connect(self._load_rows)

        apply_btn = QPushButton("Apply")
        apply_btn.clicked.connect(self._load_rows)

        fl.addWidget(QLabel("From"))
        fl.addWidget(self._from)
        fl.addWidget(QLabel("To"))
        fl.addWidget(self._to)
        fl.addWidget(self._dept, 1)
        fl.addWidget(self._status, 1)
        fl.addWidget(self._search, 1)
        fl.addWidget(apply_btn)
        root.addWidget(flt)

        # Action toolbar + table
        card = make_card()
        cl = QVBoxLayout(card)
        cl.setContentsMargins(14, 12, 14, 12)
        cl.setSpacing(10)

        bar = QHBoxLayout()
        self._edit_btn = QPushButton("Edit / Correct")
        self._edit_btn.clicked.connect(self._on_edit)
        self._hist_btn = QPushButton("View History")
        self._hist_btn.clicked.connect(self._on_history)
        self._approve_btn = QPushButton("Approve Selected")
        self._approve_btn.clicked.connect(self._on_approve_selected)
        self._count_lbl = QLabel("0 record(s)")
        bar.addWidget(self._edit_btn)
        bar.addWidget(self._hist_btn)
        bar.addWidget(self._approve_btn)
        bar.addStretch()
        bar.addWidget(self._count_lbl)
        cl.addLayout(bar)

        self._table = QTableWidget(0, 12)
        self._table.setHorizontalHeaderLabels(
            [
                "Date", "Emp ID", "Employee", "Department", "Shift",
                "In", "Out", "Net Hrs", "Late", "Early", "Status", "Approval",
            ]
        )
        self._table.setAlternatingRowColors(True)
        self._table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QTableWidget.SelectionMode.ExtendedSelection)
        self._table.verticalHeader().setVisible(False)
        self._table.doubleClicked.connect(self._on_edit)
        th = self._table.horizontalHeader()
        for col_i in (0, 1, 3, 4, 5, 6, 7, 8, 9, 10, 11):
            th.setSectionResizeMode(col_i, QHeaderView.ResizeMode.ResizeToContents)
        th.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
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
        self._bulk_btn.setEnabled(can_manage)
        self._edit_btn.setEnabled(can_manage)
        self._approve_btn.setEnabled(can_approve)

        try:
            depts = self._ctx.masters.list_departments(session)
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

        self._load_rows()

    def _load_rows(self) -> None:
        session = self._ctx.auth.current_session
        if session is None:
            return
        dept_id = self._dept.currentData()
        try:
            recs, total = self._ctx.attendance.query_attendance(
                session,
                date_from=self._from.date().toString("yyyy-MM-dd"),
                date_to=self._to.date().toString("yyyy-MM-dd"),
                department_id=int(dept_id) if dept_id is not None else None,
                status=str(self._status.currentData() or ""),
                search=self._search.text(),
                limit=500,
            )
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        self._records = recs
        self._count_lbl.setText(f"Showing {len(recs)} of {total} record(s)")
        self._table.setRowCount(len(recs))
        for i, r in enumerate(recs):
            self._table.setItem(i, 0, QTableWidgetItem(r.attendance_date))
            self._table.setItem(i, 1, QTableWidgetItem(r.emp_code))
            self._table.setItem(i, 2, QTableWidgetItem(r.employee_name))
            self._table.setItem(i, 3, QTableWidgetItem(r.department_name))
            self._table.setItem(i, 4, QTableWidgetItem(r.shift_code))
            self._table.setItem(i, 5, QTableWidgetItem(r.in_time or ("MISSING" if r.is_missing_punch else "—")))
            self._table.setItem(i, 6, QTableWidgetItem(r.out_time or ("MISSING" if r.is_missing_punch else "—")))
            self._table.setItem(i, 7, QTableWidgetItem(format_minutes_hhmm(r.net_minutes)))
            late_it = QTableWidgetItem(format_minutes_hhmm(r.late_minutes))
            if r.late_minutes > 0:
                late_it.setForeground(Qt.GlobalColor.red)
            self._table.setItem(i, 8, late_it)
            self._table.setItem(i, 9, QTableWidgetItem(format_minutes_hhmm(r.early_departure_minutes)))
            self._table.setItem(i, 10, QTableWidgetItem(r.status))
            app_it = QTableWidgetItem(r.approval_status)
            if r.approval_status == "Approved":
                app_it.setForeground(Qt.GlobalColor.darkGreen)
            self._table.setItem(i, 11, app_it)

    def _on_add(self) -> None:
        session = self._ctx.auth.current_session
        if session is None:
            return
        try:
            shifts = self._ctx.attendance.list_shifts(session, active_only=True)
            emps, _ = self._ctx.employees.query_employees(session, EmployeeFilter(limit=10000))
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        if not shifts:
            self._banner.set_message("Create at least one active shift before recording attendance.", "warning")
            return
        dlg = AttendanceEntryDialog(
            self._ctx, shifts, emps, default_date=self._to.date().toString("yyyy-MM-dd"), parent=self
        )
        if dlg.exec() == AttendanceEntryDialog.DialogCode.Accepted:
            self._load_rows()
            self._banner.set_message("Attendance entry saved.", "success")

    def _on_bulk(self) -> None:
        session = self._ctx.auth.current_session
        if session is None:
            return
        try:
            shifts = self._ctx.attendance.list_shifts(session, active_only=True)
            depts = self._ctx.masters.list_departments(session)
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        if not shifts:
            self._banner.set_message("Create at least one active shift before bulk entry.", "warning")
            return
        dlg = BulkAttendanceDialog(
            self._ctx, shifts, depts, default_date=self._to.date().toString("yyyy-MM-dd"), parent=self
        )
        if dlg.exec() == BulkAttendanceDialog.DialogCode.Accepted:
            created, skipped = dlg.result_counts
            self._load_rows()
            self._banner.set_message(
                f"Bulk entry complete: {created} created, {skipped} duplicate(s) skipped.", "success"
            )

    def _on_edit(self) -> None:
        session = self._ctx.auth.current_session
        if not session or not session.has_permission(Permission.ATTENDANCE_MANAGE):
            return
        row = self._table.currentRow()
        if not (0 <= row < len(self._records)):
            self._banner.set_message("Select an attendance record to edit.", "warning")
            return
        try:
            shifts = self._ctx.attendance.list_shifts(session)
            emps, _ = self._ctx.employees.query_employees(session, EmployeeFilter(limit=10000))
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        dlg = AttendanceEntryDialog(self._ctx, shifts, emps, record=self._records[row], parent=self)
        if dlg.exec() == AttendanceEntryDialog.DialogCode.Accepted:
            self._load_rows()
            self._banner.set_message("Attendance record updated and logged to history.", "success")

    def _on_history(self) -> None:
        row = self._table.currentRow()
        if not (0 <= row < len(self._records)):
            self._banner.set_message("Select an attendance record to view history.", "warning")
            return
        rec = self._records[row]
        try:
            hist = self._ctx.attendance.get_attendance_history(self._ctx.auth.current_session, rec.id)
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        AttendanceHistoryDialog(rec, hist, parent=self).exec()

    def _on_approve_selected(self) -> None:
        selected_rows = sorted({idx.row() for idx in self._table.selectionModel().selectedRows()})
        ids = [self._records[r].id for r in selected_rows if 0 <= r < len(self._records)]
        if not ids:
            self._banner.set_message("Select one or more attendance rows to approve.", "warning")
            return
        try:
            count = self._ctx.attendance.approve_attendance(self._ctx.auth.current_session, ids)
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        self._load_rows()
        self._banner.set_message(f"Approved {count} attendance record(s).", "success")
