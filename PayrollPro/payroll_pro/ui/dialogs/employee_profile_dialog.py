"""Read-only Employee Profile dialog with full Employee History viewer."""

from __future__ import annotations

import json

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from payroll_pro.exceptions import PayrollProError
from payroll_pro.models import Employee, EmployeeHistoryEntry, SessionContext
from payroll_pro.services.employee_service import EmployeeService
from payroll_pro.time_utils import format_display_timestamp
from payroll_pro.ui import theme
from payroll_pro.ui.widgets import InfoBanner, make_badge, make_card


class EmployeeProfileDialog(QDialog):
    """Displays complete employee basic profile and immutable change history."""

    def __init__(
        self,
        employee_service: EmployeeService,
        session: SessionContext,
        employee: Employee,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._service = employee_service
        self._session = session
        self._employee = employee
        self._history: list[EmployeeHistoryEntry] = []

        self.setWindowTitle(f"Employee Profile — {employee.emp_code} ({employee.full_name})")
        self.setModal(True)
        self.resize(800, 720)

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 18)
        root.setSpacing(12)

        # Header
        hdr = QHBoxLayout()
        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        name_lbl = QLabel(employee.full_name)
        name_lbl.setStyleSheet(f"font-size: 20px; font-weight: 700; color: {theme.TEXT_PRIMARY};")
        sub_lbl = QLabel(f"{employee.emp_code}  •  {employee.designation}  •  {employee.department_name}")
        sub_lbl.setStyleSheet(f"font-size: 13px; color: {theme.TEXT_SECONDARY};")
        title_col.addWidget(name_lbl)
        title_col.addWidget(sub_lbl)
        hdr.addLayout(title_col, 1)
        hdr.addWidget(
            make_badge(
                employee.status_label,
                "success" if employee.is_active else "danger",
            )
        )
        root.addLayout(hdr)

        self._banner = InfoBanner()
        root.addWidget(self._banner)

        # Profile details card
        card = make_card()
        grid = QGridLayout(card)
        grid.setContentsMargins(18, 12, 18, 12)
        grid.setHorizontalSpacing(24)
        grid.setVerticalSpacing(5)

        fields = [
            ("Employee ID", employee.emp_code),
            ("Gender", employee.gender),
            ("Date of Birth", employee.date_of_birth),
            ("Date of Joining", employee.date_of_joining),
            ("Department", employee.department_name),
            ("Designation", employee.designation),
            ("Employee Category", employee.category_name),
            ("Mobile Number", employee.mobile_number or "—"),
            ("Created", format_display_timestamp(employee.created_at)),
            ("Last Updated", format_display_timestamp(employee.updated_at)),
        ]
        for idx, (label, val) in enumerate(fields):
            r = (idx // 2) * 2
            c = idx % 2
            kl = QLabel(label)
            kl.setStyleSheet(f"font-size: 11px; font-weight: 700; color: {theme.TEXT_MUTED}; text-transform: uppercase;")
            vl = QLabel(val)
            vl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            vl.setStyleSheet(f"font-size: 13px; font-weight: 600; color: {theme.TEXT_PRIMARY};")
            grid.addWidget(kl, r, c)
            grid.addWidget(vl, r + 1, c)

        addr_row = ((len(fields) + 1) // 2) * 2
        ak = QLabel("Address")
        ak.setStyleSheet(f"font-size: 11px; font-weight: 700; color: {theme.TEXT_MUTED}; text-transform: uppercase;")
        av = QLabel(employee.address or "—")
        av.setWordWrap(True)
        av.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        av.setStyleSheet(f"font-size: 13px; color: {theme.TEXT_PRIMARY};")
        grid.addWidget(ak, addr_row, 0, 1, 2)
        grid.addWidget(av, addr_row + 1, 0, 1, 2)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        root.addWidget(card)

        # History card
        hist_card = make_card()
        hl = QVBoxLayout(hist_card)
        hl.setContentsMargins(16, 12, 16, 12)
        hl.setSpacing(8)
        ht = QLabel("Employee Change History")
        ht.setObjectName("CardTitle")
        hl.addWidget(ht)

        self._table = QTableWidget(0, 4)
        self._table.setHorizontalHeaderLabels(["Date & Time", "Event", "Summary", "Changed By"])
        self._table.setAlternatingRowColors(True)
        self._table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self._table.verticalHeader().setVisible(False)
        self._table.setMinimumHeight(150)
        self._table.itemSelectionChanged.connect(self._on_select_history)
        h = self._table.horizontalHeader()
        h.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        h.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        h.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        h.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        hl.addWidget(self._table, 1)

        self._details = QPlainTextEdit()
        self._details.setReadOnly(True)
        self._details.setPlaceholderText("Select a history entry above to view recorded field changes.")
        self._details.setMaximumHeight(96)
        self._details.setStyleSheet(
            f'font-family: "Consolas", "Courier New", monospace; font-size: 11.5px;'
            f"background-color: {theme.BG_SUBTLE}; border: 1px solid {theme.BORDER}; border-radius: 6px;"
        )
        hl.addWidget(self._details)
        root.addWidget(hist_card, 1)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        close_btn = QPushButton("Close")
        close_btn.setProperty("variant", "primary")
        close_btn.setDefault(True)
        close_btn.clicked.connect(self.accept)
        btn_row.addWidget(close_btn)
        root.addLayout(btn_row)

        self._load_history()

    def _load_history(self) -> None:
        try:
            self._history = self._service.get_history(self._session, self._employee.id)
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        self._table.setRowCount(0)
        for row_idx, entry in enumerate(self._history):
            self._table.insertRow(row_idx)
            self._table.setItem(row_idx, 0, QTableWidgetItem(format_display_timestamp(entry.created_at)))
            self._table.setItem(row_idx, 1, QTableWidgetItem(entry.event_type))
            self._table.setItem(row_idx, 2, QTableWidgetItem(entry.summary))
            self._table.setItem(row_idx, 3, QTableWidgetItem(entry.actor_username))

    def _on_select_history(self) -> None:
        row = self._table.currentRow()
        if 0 <= row < len(self._history):
            self._details.setPlainText(
                json.dumps(self._history[row].changes, indent=2, ensure_ascii=False)
            )
