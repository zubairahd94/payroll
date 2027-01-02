"""Phase 5 Advance Recovery Schedules page (monthly approved deductions synced to payroll)."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from payroll_pro.exceptions import PayrollProError
from payroll_pro.models import AdvanceRecoverySchedule, EmployeeFilter
from payroll_pro.money import format_inr
from payroll_pro.security.permissions import Permission
from payroll_pro.services.container import AppContext
from payroll_pro.ui.dialogs.payroll_dialogs import AdvanceScheduleDialog
from payroll_pro.ui.widgets import InfoBanner, PageHeader, make_card


class AdvanceSchedulesPage(QWidget):
    """Manage monthly advance recovery schedules automatically applied during payroll generation."""

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self._schedules: list[AdvanceRecoverySchedule] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        header = PageHeader(
            "Advance Recovery Schedules",
            "Create and approve recurring monthly advance recovery amounts applied automatically in Phase 5 payroll.",
        )
        self._add_btn = QPushButton("New Schedule")
        self._add_btn.setProperty("variant", "primary")
        self._add_btn.clicked.connect(self._on_add)
        header.actions_layout.addWidget(self._add_btn)
        root.addWidget(header)

        self._banner = InfoBanner()
        root.addWidget(self._banner)

        card = make_card()
        cl = QVBoxLayout(card)
        cl.setContentsMargins(14, 12, 14, 12)
        cl.setSpacing(10)

        bar = QHBoxLayout()
        self._status = QComboBox()
        self._status.addItems(["All Statuses", "Pending", "Approved", "Paused", "Completed"])
        self._status.currentIndexChanged.connect(self.refresh)
        self._approve_btn = QPushButton("Approve")
        self._approve_btn.clicked.connect(self._on_approve)
        self._pause_btn = QPushButton("Pause")
        self._pause_btn.clicked.connect(self._on_pause)
        ref_btn = QPushButton("Refresh")
        ref_btn.clicked.connect(self.refresh)

        bar.addWidget(self._status)
        bar.addWidget(self._approve_btn)
        bar.addWidget(self._pause_btn)
        bar.addStretch()
        bar.addWidget(ref_btn)
        cl.addLayout(bar)

        self._table = QTableWidget(0, 9)
        self._table.setHorizontalHeaderLabels([
            "Schedule", "Emp ID", "Employee", "Department", "Monthly Deduction",
            "Outstanding Balance", "Effective From", "Status", "Approved By",
        ])
        self._table.setAlternatingRowColors(True)
        self._table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._table.verticalHeader().setVisible(False)
        th = self._table.horizontalHeader()
        for c in range(9):
            th.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        cl.addWidget(self._table, 1)
        root.addWidget(card, 1)

    def refresh(self) -> None:
        self._banner.clear()
        session = self._ctx.auth.current_session
        if session is None:
            return
        self._add_btn.setEnabled(session.has_permission(Permission.PAYROLL_PREPARE))
        can_fin = session.has_permission(Permission.PAYROLL_FINALIZE)
        self._approve_btn.setEnabled(can_fin)
        self._pause_btn.setEnabled(can_fin)

        st = self._status.currentText()
        try:
            self._schedules = self._ctx.payroll.list_advance_schedules(
                session, status="" if st == "All Statuses" else st
            )
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return

        self._table.setRowCount(len(self._schedules))
        for i, s in enumerate(self._schedules):
            self._table.setItem(i, 0, QTableWidgetItem(s.schedule_code))
            self._table.setItem(i, 1, QTableWidgetItem(s.emp_code))
            self._table.setItem(i, 2, QTableWidgetItem(s.employee_name))
            self._table.setItem(i, 3, QTableWidgetItem(s.department_name))
            m_it = QTableWidgetItem(format_inr(s.monthly_amount_paise))
            m_it.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self._table.setItem(i, 4, m_it)
            b_it = QTableWidgetItem(format_inr(s.outstanding_balance_paise))
            b_it.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self._table.setItem(i, 5, b_it)
            self._table.setItem(i, 6, QTableWidgetItem(s.effective_from))
            st_it = QTableWidgetItem(s.status)
            if s.status == "Approved":
                st_it.setForeground(Qt.GlobalColor.darkGreen)
            elif s.status == "Completed":
                st_it.setForeground(Qt.GlobalColor.darkBlue)
            self._table.setItem(i, 7, st_it)
            self._table.setItem(i, 8, QTableWidgetItem(s.approved_by_name or "—"))

    def _selected(self) -> AdvanceRecoverySchedule | None:
        row = self._table.currentRow()
        return self._schedules[row] if 0 <= row < len(self._schedules) else None

    def _on_add(self) -> None:
        session = self._ctx.auth.current_session
        if session is None:
            return
        try:
            emps, _ = self._ctx.employees.query_employees(session, EmployeeFilter(limit=10000))
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        if AdvanceScheduleDialog(self._ctx, emps, parent=self).exec() == AdvanceScheduleDialog.DialogCode.Accepted:
            self.refresh()
            self._banner.set_message("Advance recovery schedule created (Pending approval).", "success")

    def _on_approve(self) -> None:
        s = self._selected()
        if not s:
            self._banner.set_message("Select a recovery schedule first.", "warning")
            return
        remarks, ok = QInputDialog.getText(self, "Approve Schedule", f"Approval remarks for {s.schedule_code} (optional):")
        if not ok:
            return
        try:
            self._ctx.payroll.approve_advance_schedule(self._ctx.auth.current_session, s.id, remarks)
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        self.refresh()
        self._banner.set_message(f"Schedule {s.schedule_code} approved.", "success")

    def _on_pause(self) -> None:
        s = self._selected()
        if not s:
            self._banner.set_message("Select an approved schedule to pause.", "warning")
            return
        remarks, ok = QInputDialog.getText(self, "Pause Schedule", f"Reason to pause {s.schedule_code} (optional):")
        if not ok:
            return
        try:
            self._ctx.payroll.pause_advance_schedule(self._ctx.auth.current_session, s.id, remarks)
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        self.refresh()
        self._banner.set_message(f"Schedule {s.schedule_code} paused.", "info")
