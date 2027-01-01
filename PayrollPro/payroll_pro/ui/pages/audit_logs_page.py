"""Searchable, filterable, paginated Audit Logs viewer page."""

from __future__ import annotations

import json

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDateEdit,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from payroll_pro.exceptions import PayrollProError
from payroll_pro.models import AuditFilter, AuditLogEntry
from payroll_pro.services.container import AppContext
from payroll_pro.time_utils import format_display_timestamp
from payroll_pro.ui import theme
from payroll_pro.ui.widgets import InfoBanner, PageHeader, make_card

PAGE_SIZE = 50


class AuditLogsPage(QWidget):
    """Displays immutable audit events with filtering, pagination, and JSON inspector."""

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self._entries: list[AuditLogEntry] = []
        self._offset = 0
        self._total = 0

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        header = PageHeader(
            "Audit Logs",
            "Immutable security and administrative event trail recorded in payroll_pro.db.",
        )
        root.addWidget(header)

        self._banner = InfoBanner()
        root.addWidget(self._banner)

        # Filters card
        filter_card = make_card()
        fl = QHBoxLayout(filter_card)
        fl.setContentsMargins(14, 10, 14, 10)
        fl.setSpacing(8)

        self._search = QLineEdit()
        self._search.setPlaceholderText("Search user, action, target, or details...")
        self._search.setClearButtonEnabled(True)
        self._search.returnPressed.connect(self._on_apply)
        fl.addWidget(self._search, 2)

        self._action_combo = QComboBox()
        self._action_combo.addItem("All Actions", "")
        fl.addWidget(self._action_combo, 1)

        self._status_combo = QComboBox()
        self._status_combo.addItems(["All Statuses", "SUCCESS", "FAILED", "DENIED", "WARNING"])
        fl.addWidget(self._status_combo)

        self._use_dates = QCheckBox("Date range")
        self._use_dates.toggled.connect(self._toggle_dates)
        fl.addWidget(self._use_dates)

        self._date_from = QDateEdit(QDate.currentDate().addDays(-30))
        self._date_from.setCalendarPopup(True)
        self._date_from.setDisplayFormat("yyyy-MM-dd")
        self._date_from.setEnabled(False)
        fl.addWidget(self._date_from)

        self._date_to = QDateEdit(QDate.currentDate())
        self._date_to.setCalendarPopup(True)
        self._date_to.setDisplayFormat("yyyy-MM-dd")
        self._date_to.setEnabled(False)
        fl.addWidget(self._date_to)

        apply_btn = QPushButton("Filter")
        apply_btn.setProperty("variant", "primary")
        apply_btn.clicked.connect(self._on_apply)
        fl.addWidget(apply_btn)

        reset_btn = QPushButton("Reset")
        reset_btn.clicked.connect(self._on_reset)
        fl.addWidget(reset_btn)
        root.addWidget(filter_card)

        # Table + detail split
        table_card = make_card()
        tc = QVBoxLayout(table_card)
        tc.setContentsMargins(14, 12, 14, 12)
        tc.setSpacing(10)

        self._table = QTableWidget(0, 6)
        self._table.setHorizontalHeaderLabels(
            ["ID", "Timestamp", "Actor", "Action", "Target", "Status"]
        )
        self._table.setAlternatingRowColors(True)
        self._table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self._table.verticalHeader().setVisible(False)
        self._table.itemSelectionChanged.connect(self._on_select)

        hdr = self._table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)
        tc.addWidget(self._table, 1)

        # Pagination bar
        pg_row = QHBoxLayout()
        self._page_info = QLabel("0 entries")
        self._page_info.setStyleSheet(f"font-size: 12px; color: {theme.TEXT_MUTED};")
        pg_row.addWidget(self._page_info)
        pg_row.addStretch()
        self._prev_btn = QPushButton("← Previous")
        self._prev_btn.clicked.connect(self._on_prev)
        self._next_btn = QPushButton("Next →")
        self._next_btn.clicked.connect(self._on_next)
        pg_row.addWidget(self._prev_btn)
        pg_row.addWidget(self._next_btn)
        tc.addLayout(pg_row)
        root.addWidget(table_card, 3)

        # Details Inspector
        detail_card = make_card()
        dc = QVBoxLayout(detail_card)
        dc.setContentsMargins(14, 10, 14, 10)
        dc.setSpacing(6)
        d_title = QLabel("Selected Event Details (JSON)")
        d_title.setObjectName("CardTitle")
        dc.addWidget(d_title)

        self._details = QPlainTextEdit()
        self._details.setReadOnly(True)
        self._details.setPlaceholderText("Select an audit event row above to inspect metadata.")
        self._details.setMaximumHeight(120)
        self._details.setStyleSheet(
            f'font-family: "Consolas", "Courier New", monospace; font-size: 12px;'
            f"background-color: {theme.BG_SUBTLE}; border: 1px solid {theme.BORDER}; border-radius: 6px;"
        )
        dc.addWidget(self._details)
        root.addWidget(detail_card, 1)

    def _toggle_dates(self, enabled: bool) -> None:
        self._date_from.setEnabled(enabled)
        self._date_to.setEnabled(enabled)

    def _on_apply(self) -> None:
        self._offset = 0
        self._load_logs()

    def _on_reset(self) -> None:
        self._search.clear()
        self._action_combo.setCurrentIndex(0)
        self._status_combo.setCurrentIndex(0)
        self._use_dates.setChecked(False)
        self._offset = 0
        self._load_logs()

    def _on_prev(self) -> None:
        self._offset = max(0, self._offset - PAGE_SIZE)
        self._load_logs()

    def _on_next(self) -> None:
        if self._offset + PAGE_SIZE < self._total:
            self._offset += PAGE_SIZE
            self._load_logs()

    def refresh(self) -> None:
        self._banner.clear()
        session = self._ctx.auth.current_session
        if session is None:
            return
        try:
            actions = self._ctx.audit.list_actions(session)
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            self._table.setRowCount(0)
            return

        current_action = self._action_combo.currentData() or ""
        self._action_combo.blockSignals(True)
        self._action_combo.clear()
        self._action_combo.addItem("All Actions", "")
        for act in actions:
            self._action_combo.addItem(act, act)
        idx = self._action_combo.findData(current_action)
        self._action_combo.setCurrentIndex(max(0, idx))
        self._action_combo.blockSignals(False)

        self._load_logs()

    def _load_logs(self) -> None:
        session = self._ctx.auth.current_session
        if session is None:
            return
        status_text = self._status_combo.currentText()
        flt = AuditFilter(
            search=self._search.text().strip(),
            action=str(self._action_combo.currentData() or ""),
            status="" if status_text == "All Statuses" else status_text,
            date_from=self._date_from.date().toString("yyyy-MM-dd") if self._use_dates.isChecked() else "",
            date_to=self._date_to.date().toString("yyyy-MM-dd") if self._use_dates.isChecked() else "",
            limit=PAGE_SIZE,
            offset=self._offset,
        )
        try:
            entries, total = self._ctx.audit.query_logs(session, flt)
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return

        self._entries = entries
        self._total = total
        self._table.setRowCount(0)
        for row_idx, entry in enumerate(entries):
            self._table.insertRow(row_idx)
            self._table.setItem(row_idx, 0, QTableWidgetItem(str(entry.id)))
            self._table.setItem(row_idx, 1, QTableWidgetItem(format_display_timestamp(entry.timestamp)))
            self._table.setItem(row_idx, 2, QTableWidgetItem(entry.actor_username))
            self._table.setItem(row_idx, 3, QTableWidgetItem(entry.action))
            target = f"{entry.entity_type}:{entry.entity_id}" if entry.entity_id else (entry.entity_type or "—")
            self._table.setItem(row_idx, 4, QTableWidgetItem(target))
            status_item = QTableWidgetItem(entry.status)
            status_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            if entry.status == "SUCCESS":
                status_item.setForeground(Qt.GlobalColor.darkGreen)
            elif entry.status in ("FAILED", "DENIED"):
                status_item.setForeground(Qt.GlobalColor.red)
            elif entry.status == "WARNING":
                status_item.setForeground(Qt.GlobalColor.darkYellow)
            self._table.setItem(row_idx, 5, status_item)

        if total == 0:
            self._page_info.setText("No matching audit entries found.")
        else:
            start = self._offset + 1
            end = min(self._offset + len(entries), total)
            self._page_info.setText(f"Showing {start}–{end} of {total} audit event(s)")
        self._prev_btn.setEnabled(self._offset > 0)
        self._next_btn.setEnabled(self._offset + PAGE_SIZE < total)
        self._details.clear()

    def _on_select(self) -> None:
        row = self._table.currentRow()
        if 0 <= row < len(self._entries):
            entry = self._entries[row]
            payload = {
                "id": entry.id,
                "timestamp": entry.timestamp,
                "actor": entry.actor_username,
                "actor_user_id": entry.actor_user_id,
                "action": entry.action,
                "entity_type": entry.entity_type,
                "entity_id": entry.entity_id,
                "status": entry.status,
                "details": entry.details,
            }
            self._details.setPlainText(json.dumps(payload, indent=2, ensure_ascii=False))
