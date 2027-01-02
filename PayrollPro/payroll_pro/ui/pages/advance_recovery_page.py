"""Advance Recovery Management page showing immutable recovery history."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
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
from payroll_pro.models import AdvanceRecovery, EmployeeFilter
from payroll_pro.money import format_inr
from payroll_pro.security.permissions import Permission
from payroll_pro.services.container import AppContext
from payroll_pro.ui import theme
from payroll_pro.ui.dialogs.advance_dialogs import AdvanceRecoveryDialog
from payroll_pro.ui.widgets import InfoBanner, PageHeader, make_card


class AdvanceRecoveryPage(QWidget):
    """Record partial/full recoveries against paid advances and browse recovery history."""

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self._recoveries: list[AdvanceRecovery] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        header = PageHeader(
            "Advance Recovery",
            "Record partial or full recoveries against paid advances. Historical financial transactions cannot be deleted.",
        )
        self._new_btn = QPushButton("+ Record Recovery")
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
        self._search.setPlaceholderText("Search recovery no, employee ID, name, or reference...")
        self._search.setClearButtonEnabled(True)
        self._search.returnPressed.connect(self._load)
        tb.addWidget(self._search, 2)

        ref_btn = QPushButton("Refresh")
        ref_btn.clicked.connect(self.refresh)
        tb.addWidget(ref_btn)
        root.addWidget(tb_card)

        card = make_card()
        cl = QVBoxLayout(card)
        cl.setContentsMargins(14, 12, 14, 12)
        cl.setSpacing(10)

        self._table = QTableWidget(0, 8)
        self._table.setHorizontalHeaderLabels(
            [
                "Recovery No", "Emp ID", "Employee Name", "Date",
                "Reference", "Amount (₹)", "Allocated Advances", "Recorded By",
            ]
        )
        self._table.setAlternatingRowColors(True)
        self._table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._table.verticalHeader().setVisible(False)
        hdr = self._table.horizontalHeader()
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(6, QHeaderView.ResizeMode.Stretch)
        for c in (0, 1, 3, 4, 5, 7):
            hdr.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        cl.addWidget(self._table, 1)

        self._count_lbl = QLabel("0 recoveries")
        self._count_lbl.setStyleSheet(f"font-size: 12px; color: {theme.TEXT_MUTED};")
        cl.addWidget(self._count_lbl)
        root.addWidget(card, 1)

    def _can_manage(self) -> bool:
        s = self._ctx.auth.current_session
        return s is not None and s.has_permission(Permission.ADVANCES_MANAGE)

    def refresh(self) -> None:
        self._banner.clear()
        self._new_btn.setVisible(self._can_manage())
        self._load()

    def _load(self) -> None:
        session = self._ctx.auth.current_session
        if session is None:
            return
        try:
            self._recoveries = self._ctx.advances.list_recoveries(
                session, search=self._search.text().strip()
            )
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return

        total_rec = 0
        self._table.setRowCount(0)
        for i, rc in enumerate(self._recoveries):
            total_rec += rc.amount_paise
            self._table.insertRow(i)
            self._table.setItem(i, 0, QTableWidgetItem(rc.recovery_number))
            self._table.setItem(i, 1, QTableWidgetItem(rc.emp_code))
            self._table.setItem(i, 2, QTableWidgetItem(rc.employee_name))
            self._table.setItem(i, 3, QTableWidgetItem(rc.recovery_date))
            self._table.setItem(i, 4, QTableWidgetItem(rc.recovery_reference or "—"))
            amt = QTableWidgetItem(format_inr(rc.amount_paise, with_symbol=False))
            amt.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self._table.setItem(i, 5, amt)
            alloc_str = ", ".join(
                f"{a.advance_number} ({format_inr(a.amount_paise)})" for a in rc.allocations
            )
            self._table.setItem(i, 6, QTableWidgetItem(alloc_str or "—"))
            self._table.setItem(i, 7, QTableWidgetItem(rc.recorded_by_name))

        self._count_lbl.setText(
            f"{len(self._recoveries)} recovery record(s)  •  Total Recovered: {format_inr(total_rec)}"
        )

    def _on_new(self) -> None:
        session = self._ctx.auth.current_session
        if session is None:
            return
        emps, _ = self._ctx.employees.query_employees(session, EmployeeFilter(limit=10000))
        dlg = AdvanceRecoveryDialog(self._ctx.advances, session, emps, parent=self)
        if dlg.exec():
            self.refresh()
            if dlg.saved:
                self._banner.set_message(
                    f"Recorded recovery {dlg.saved.recovery_number} of {format_inr(dlg.saved.amount_paise)}.",
                    "success",
                )
