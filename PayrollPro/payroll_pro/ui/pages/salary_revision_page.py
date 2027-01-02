"""Salary Revision & Approval page with complete increment history."""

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
from payroll_pro.models import SalaryRevision
from payroll_pro.money import format_inr
from payroll_pro.security.permissions import Permission
from payroll_pro.services.container import AppContext
from payroll_pro.ui import theme
from payroll_pro.ui.dialogs.salary_dialogs import SalaryRevisionDialog
from payroll_pro.ui.widgets import InfoBanner, PageHeader, make_card


class SalaryRevisionPage(QWidget):
    """Manage employee salary revisions, increment calculations, and approvals."""

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self._revisions: list[SalaryRevision] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        header = PageHeader(
            "Salary Revision & Increments",
            "Propose, review, approve, or reject salary revisions while preserving full historical salary records.",
        )
        self._new_btn = QPushButton("+ New Revision")
        self._new_btn.setProperty("variant", "primary")
        self._new_btn.clicked.connect(self._on_new)
        header.actions_layout.addWidget(self._new_btn)
        root.addWidget(header)

        self._banner = InfoBanner()
        root.addWidget(self._banner)

        tb_card = make_card()
        tb = QHBoxLayout(tb_card)
        tb.setContentsMargins(14, 10, 14, 10)
        tb.setSpacing(8)
        self._search = QLineEdit()
        self._search.setPlaceholderText("Search revision ID, employee ID, name, or reason...")
        self._search.setClearButtonEnabled(True)
        self._search.returnPressed.connect(self._load)
        tb.addWidget(self._search, 2)

        self._status = QComboBox()
        self._status.addItems(["All Statuses", "Pending", "Approved", "Rejected"])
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
                "Rev ID", "Emp ID", "Employee Name", "Effective Date",
                "Prev Gross", "Revised Gross", "Increment", "Inc %", "Status", "Approved By",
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
        self._count_lbl = QLabel("0 revisions")
        self._count_lbl.setStyleSheet(f"font-size: 12px; color: {theme.TEXT_MUTED};")
        bar.addWidget(self._count_lbl)
        bar.addStretch()

        self._approve_btn = QPushButton("Approve Revision")
        self._approve_btn.setProperty("variant", "primary")
        self._approve_btn.clicked.connect(self._on_approve)
        self._reject_btn = QPushButton("Reject")
        self._reject_btn.setProperty("variant", "danger")
        self._reject_btn.clicked.connect(self._on_reject)
        bar.addWidget(self._approve_btn)
        bar.addWidget(self._reject_btn)
        cl.addLayout(bar)
        root.addWidget(card, 1)

    def _can_manage(self) -> bool:
        s = self._ctx.auth.current_session
        return s is not None and s.has_permission(Permission.SALARY_MANAGE)

    def _selected(self) -> SalaryRevision | None:
        row = self._table.currentRow()
        if 0 <= row < len(self._revisions):
            return self._revisions[row]
        return None

    def refresh(self) -> None:
        self._banner.clear()
        can_manage = self._can_manage()
        self._new_btn.setVisible(can_manage)
        self._approve_btn.setVisible(can_manage)
        self._reject_btn.setVisible(can_manage)
        self._load()

    def _load(self) -> None:
        session = self._ctx.auth.current_session
        if session is None:
            return
        st = self._status.currentText()
        try:
            self._revisions = self._ctx.salary.list_revisions(
                session,
                status="" if st == "All Statuses" else st,
                search=self._search.text().strip(),
            )
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return

        self._table.setRowCount(0)
        for i, r in enumerate(self._revisions):
            self._table.insertRow(i)
            self._table.setItem(i, 0, QTableWidgetItem(r.revision_code))
            self._table.setItem(i, 1, QTableWidgetItem(r.emp_code))
            self._table.setItem(i, 2, QTableWidgetItem(r.employee_name))
            self._table.setItem(i, 3, QTableWidgetItem(r.effective_date))
            for col_i, val in ((4, r.previous_gross_paise), (5, r.revised_gross_paise), (6, r.increment_amount_paise)):
                it = QTableWidgetItem(format_inr(val, with_symbol=False))
                it.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self._table.setItem(i, col_i, it)
            pct_it = QTableWidgetItem(f"{r.increment_percent}%")
            pct_it.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self._table.setItem(i, 7, pct_it)
            st_it = QTableWidgetItem(r.status)
            st_it.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            if r.status == "Approved":
                st_it.setForeground(Qt.GlobalColor.darkGreen)
            elif r.status == "Rejected":
                st_it.setForeground(Qt.GlobalColor.red)
            else:
                st_it.setForeground(Qt.GlobalColor.darkYellow)
            self._table.setItem(i, 8, st_it)
            self._table.setItem(i, 9, QTableWidgetItem(r.approved_by_name or "—"))

        self._count_lbl.setText(f"{len(self._revisions)} revision record(s)")
        self._update_buttons()

    def _update_buttons(self) -> None:
        sel = self._selected()
        can_act = self._can_manage() and sel is not None and sel.status == "Pending"
        self._approve_btn.setEnabled(can_act)
        self._reject_btn.setEnabled(can_act)

    def _on_new(self) -> None:
        session = self._ctx.auth.current_session
        if session is None:
            return
        structs = self._ctx.salary.list_current_structures(session)
        if not structs:
            self._banner.set_message(
                "No employees have an assigned salary structure yet. Assign one in Salary Structure first.",
                "warning",
            )
            return
        comps = self._ctx.salary.list_components(session)
        dlg = SalaryRevisionDialog(self._ctx.salary, session, structs, comps, parent=self)
        if dlg.exec():
            self.refresh()
            if dlg.saved:
                self._banner.set_message(
                    f"Submitted salary revision {dlg.saved.revision_code} (Pending approval).",
                    "success",
                )

    def _on_approve(self) -> None:
        session = self._ctx.auth.current_session
        sel = self._selected()
        if session is None or sel is None:
            return
        reply = QMessageBox.question(
            self,
            "Approve Salary Revision",
            f"Approve {sel.revision_code} for {sel.emp_code} ({sel.employee_name})?\n\n"
            f"Gross: {format_inr(sel.previous_gross_paise)} → {format_inr(sel.revised_gross_paise)} "
            f"({sel.increment_percent}%)\n\n"
            "A new salary structure version will be created; historical records remain preserved.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        try:
            self._ctx.salary.approve_revision(session, sel.id)
            self.refresh()
            self._banner.set_message(
                f"Approved revision {sel.revision_code}. New salary version is now active.",
                "success",
            )
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")

    def _on_reject(self) -> None:
        session = self._ctx.auth.current_session
        sel = self._selected()
        if session is None or sel is None:
            return
        remarks, ok = QInputDialog.getText(
            self,
            f"Reject Revision — {sel.revision_code}",
            "Reason / remarks for rejecting this revision (optional):",
        )
        if not ok:
            return
        try:
            self._ctx.salary.reject_revision(session, sel.id, decision_remarks=remarks)
            self.refresh()
            self._banner.set_message(f"Rejected revision {sel.revision_code}.", "success")
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
