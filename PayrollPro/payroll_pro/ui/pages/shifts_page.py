"""Phase 4 Shift Master & Employee Shift Assignments page."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from payroll_pro.exceptions import PayrollProError
from payroll_pro.models import EmployeeFilter, Shift
from payroll_pro.security.permissions import Permission
from payroll_pro.services.attendance_engine import format_minutes_hhmm
from payroll_pro.services.container import AppContext
from payroll_pro.ui.dialogs.attendance_dialogs import AssignShiftDialog, ShiftDialog
from payroll_pro.ui.widgets import InfoBanner, PageHeader, make_card


class ShiftsPage(QWidget):
    """Manage Shift Master definitions (including overnight shifts) and employee assignments."""

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self._shifts: list[Shift] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        header = PageHeader(
            "Shift Master & Assignments",
            "Define regular and overnight shifts, activate/deactivate shifts, and assign employees with history.",
        )
        self._add_btn = QPushButton("Add Shift")
        self._add_btn.setProperty("variant", "primary")
        self._add_btn.clicked.connect(self._on_add_shift)
        self._assign_btn = QPushButton("Assign Shift")
        self._assign_btn.clicked.connect(self._on_assign)
        header.actions_layout.addWidget(self._assign_btn)
        header.actions_layout.addWidget(self._add_btn)
        root.addWidget(header)

        self._banner = InfoBanner()
        root.addWidget(self._banner)

        self._tabs = QTabWidget()
        root.addWidget(self._tabs, 1)

        # Tab 1: Shift definitions
        t1 = make_card()
        l1 = QVBoxLayout(t1)
        l1.setContentsMargins(14, 12, 14, 12)
        l1.setSpacing(10)

        bar1 = QHBoxLayout()
        self._edit_btn = QPushButton("Edit Selected")
        self._edit_btn.clicked.connect(self._on_edit_shift)
        self._toggle_btn = QPushButton("Activate / Deactivate")
        self._toggle_btn.clicked.connect(self._on_toggle_shift)
        ref1 = QPushButton("Refresh")
        ref1.clicked.connect(self.refresh)
        bar1.addWidget(self._edit_btn)
        bar1.addWidget(self._toggle_btn)
        bar1.addStretch()
        bar1.addWidget(ref1)
        l1.addLayout(bar1)

        self._shift_table = QTableWidget(0, 9)
        self._shift_table.setHorizontalHeaderLabels(
            ["Shift ID", "Shift Name", "Start", "End", "Break", "Working Hrs", "Grace", "Overnight", "Status"]
        )
        self._shift_table.setAlternatingRowColors(True)
        self._shift_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._shift_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._shift_table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self._shift_table.verticalHeader().setVisible(False)
        self._shift_table.doubleClicked.connect(self._on_edit_shift)
        sh = self._shift_table.horizontalHeader()
        for col_i in (0, 2, 3, 4, 5, 6, 7, 8):
            sh.setSectionResizeMode(col_i, QHeaderView.ResizeMode.ResizeToContents)
        sh.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        l1.addWidget(self._shift_table, 1)
        self._tabs.addTab(t1, "Shift Master")

        # Tab 2: Current employee shift assignments
        t2 = make_card()
        l2 = QVBoxLayout(t2)
        l2.setContentsMargins(14, 12, 14, 12)
        l2.setSpacing(10)

        bar2 = QHBoxLayout()
        self._dept_filter = QComboBox()
        self._dept_filter.addItem("All Departments", None)
        self._dept_filter.currentIndexChanged.connect(self._load_assignments)
        bar2.addWidget(self._dept_filter)
        bar2.addStretch()
        ref2 = QPushButton("Refresh")
        ref2.clicked.connect(self._load_assignments)
        bar2.addWidget(ref2)
        l2.addLayout(bar2)

        self._assign_table = QTableWidget(0, 7)
        self._assign_table.setHorizontalHeaderLabels(
            ["Emp ID", "Employee Name", "Department", "Shift Code", "Shift Name", "Effective From", "Assigned By"]
        )
        self._assign_table.setAlternatingRowColors(True)
        self._assign_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._assign_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._assign_table.verticalHeader().setVisible(False)
        ah = self._assign_table.horizontalHeader()
        ah.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        ah.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        l2.addWidget(self._assign_table, 1)
        self._tabs.addTab(t2, "Employee Shift Assignments")

    def refresh(self) -> None:
        self._banner.clear()
        session = self._ctx.auth.current_session
        if session is None:
            return
        can_manage = session.has_permission(Permission.OVERTIME_APPROVE)
        for btn in (self._add_btn, self._edit_btn, self._toggle_btn, self._assign_btn):
            btn.setEnabled(can_manage)
        try:
            self._shifts = self._ctx.attendance.list_shifts(session)
            depts = self._ctx.masters.list_departments(session)
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return

        cur_d = self._dept_filter.currentData()
        self._dept_filter.blockSignals(True)
        self._dept_filter.clear()
        self._dept_filter.addItem("All Departments", None)
        for d in depts:
            self._dept_filter.addItem(d.name, d.id)
        self._dept_filter.setCurrentIndex(max(0, self._dept_filter.findData(cur_d)))
        self._dept_filter.blockSignals(False)

        self._shift_table.setRowCount(len(self._shifts))
        for i, s in enumerate(self._shifts):
            self._shift_table.setItem(i, 0, QTableWidgetItem(s.shift_code))
            self._shift_table.setItem(i, 1, QTableWidgetItem(s.name))
            self._shift_table.setItem(i, 2, QTableWidgetItem(s.start_time))
            self._shift_table.setItem(i, 3, QTableWidgetItem(s.end_time))
            self._shift_table.setItem(i, 4, QTableWidgetItem(f"{s.break_minutes} min"))
            self._shift_table.setItem(i, 5, QTableWidgetItem(format_minutes_hhmm(s.total_working_minutes)))
            self._shift_table.setItem(i, 6, QTableWidgetItem(f"{s.grace_period_minutes} min"))
            self._shift_table.setItem(i, 7, QTableWidgetItem("Yes" if s.is_overnight else "No"))
            st_item = QTableWidgetItem("Active" if s.is_active else "Inactive")
            st_item.setForeground(Qt.GlobalColor.darkGreen if s.is_active else Qt.GlobalColor.red)
            self._shift_table.setItem(i, 8, st_item)

        self._load_assignments()

    def _load_assignments(self) -> None:
        session = self._ctx.auth.current_session
        if session is None:
            return
        dept_id = self._dept_filter.currentData()
        try:
            rows = self._ctx.attendance.list_shift_assignments(
                session, department_id=int(dept_id) if dept_id is not None else None
            )
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        self._assign_table.setRowCount(len(rows))
        for i, a in enumerate(rows):
            self._assign_table.setItem(i, 0, QTableWidgetItem(a.emp_code))
            self._assign_table.setItem(i, 1, QTableWidgetItem(a.employee_name))
            self._assign_table.setItem(i, 2, QTableWidgetItem(a.department_name))
            self._assign_table.setItem(i, 3, QTableWidgetItem(a.shift_code))
            self._assign_table.setItem(i, 4, QTableWidgetItem(a.shift_name))
            self._assign_table.setItem(i, 5, QTableWidgetItem(a.effective_from))
            self._assign_table.setItem(i, 6, QTableWidgetItem(a.assigned_by_name))

    def _selected_shift(self) -> Shift | None:
        row = self._shift_table.currentRow()
        if 0 <= row < len(self._shifts):
            return self._shifts[row]
        return None

    def _on_add_shift(self) -> None:
        if ShiftDialog(self._ctx, parent=self).exec() == ShiftDialog.DialogCode.Accepted:
            self.refresh()
            self._banner.set_message("Shift created successfully.", "success")

    def _on_edit_shift(self) -> None:
        session = self._ctx.auth.current_session
        if not session or not session.has_permission(Permission.OVERTIME_APPROVE):
            return
        sh = self._selected_shift()
        if sh is None:
            self._banner.set_message("Select a shift to edit.", "warning")
            return
        if ShiftDialog(self._ctx, shift=sh, parent=self).exec() == ShiftDialog.DialogCode.Accepted:
            self.refresh()
            self._banner.set_message(f"Shift {sh.shift_code} updated.", "success")

    def _on_toggle_shift(self) -> None:
        sh = self._selected_shift()
        if sh is None:
            self._banner.set_message("Select a shift to activate/deactivate.", "warning")
            return
        action = "deactivate" if sh.is_active else "activate"
        if (
            QMessageBox.question(self, "Confirm", f"Are you sure you want to {action} shift '{sh.name}'?")
            != QMessageBox.StandardButton.Yes
        ):
            return
        try:
            self._ctx.attendance.set_shift_active(self._ctx.auth.current_session, sh.id, not sh.is_active)
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        self.refresh()
        self._banner.set_message(f"Shift {sh.shift_code} {'deactivated' if sh.is_active else 'activated'}.", "success")

    def _on_assign(self) -> None:
        session = self._ctx.auth.current_session
        if session is None:
            return
        try:
            depts = self._ctx.masters.list_departments(session)
            emps, _ = self._ctx.employees.query_employees(session, EmployeeFilter(limit=10000))
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        dlg = AssignShiftDialog(self._ctx, self._shifts, depts, emps, parent=self)
        if dlg.exec() == AssignShiftDialog.DialogCode.Accepted:
            self.refresh()
            self._banner.set_message(f"Shift assigned to {dlg.assigned_count} employee(s).", "success")
