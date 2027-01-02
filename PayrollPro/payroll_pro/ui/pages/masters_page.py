"""Tabbed Master Management page: Departments, Employee Categories, and Payment Modes."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from payroll_pro.exceptions import PayrollProError
from payroll_pro.models import MasterItem
from payroll_pro.security.permissions import Permission
from payroll_pro.services.container import AppContext
from payroll_pro.services.master_service import MasterKind
from payroll_pro.time_utils import format_display_timestamp
from payroll_pro.ui import theme
from payroll_pro.ui.dialogs.master_dialog import MasterDialog
from payroll_pro.ui.widgets import InfoBanner, PageHeader


class _MasterTabWidget(QWidget):
    """Single searchable, filterable CRUD tab for one master entity type."""

    def __init__(
        self,
        ctx: AppContext,
        kind: str,
        label: str,
        show_usage: bool = True,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self._kind = kind
        self._label = label
        self._show_usage = show_usage
        self._items: list[MasterItem] = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        self._banner = InfoBanner()
        layout.addWidget(self._banner)

        # Toolbar
        tb = QHBoxLayout()
        tb.setSpacing(8)
        self._search = QLineEdit()
        self._search.setPlaceholderText(f"Search {label.lower()} name or description...")
        self._search.setClearButtonEnabled(True)
        self._search.textChanged.connect(self.refresh)
        tb.addWidget(self._search, 2)

        self._status_filter = QComboBox()
        self._status_filter.addItems(["All Statuses", "Active", "Inactive"])
        self._status_filter.currentIndexChanged.connect(self.refresh)
        tb.addWidget(self._status_filter, 1)

        refresh_btn = QPushButton("Refresh")
        refresh_btn.clicked.connect(self.refresh)
        tb.addWidget(refresh_btn)

        self._add_btn = QPushButton(f"+ Add {label}")
        self._add_btn.setProperty("variant", "primary")
        self._add_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._add_btn.clicked.connect(self._on_add)
        tb.addWidget(self._add_btn)
        layout.addLayout(tb)

        # Table
        cols = ["Name", "Description", "Status", "Updated"]
        if show_usage:
            cols.insert(2, "Employees")
        self._table = QTableWidget(0, len(cols))
        self._table.setHorizontalHeaderLabels(cols)
        self._table.setAlternatingRowColors(True)
        self._table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self._table.verticalHeader().setVisible(False)
        self._table.itemSelectionChanged.connect(self._update_buttons)
        self._table.doubleClicked.connect(self._on_edit)

        hdr = self._table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        for col_idx in range(2, len(cols)):
            hdr.setSectionResizeMode(col_idx, QHeaderView.ResizeMode.ResizeToContents)
        layout.addWidget(self._table, 1)

        # Footer action bar
        foot = QHBoxLayout()
        foot.setSpacing(8)
        self._count_lbl = QLabel("0 records")
        self._count_lbl.setStyleSheet(f"font-size: 12px; color: {theme.TEXT_MUTED};")
        foot.addWidget(self._count_lbl)
        foot.addStretch()

        self._edit_btn = QPushButton("Edit")
        self._edit_btn.clicked.connect(self._on_edit)
        self._toggle_btn = QPushButton("Deactivate")
        self._toggle_btn.setProperty("variant", "danger")
        self._toggle_btn.clicked.connect(self._on_toggle_active)
        foot.addWidget(self._edit_btn)
        foot.addWidget(self._toggle_btn)
        layout.addLayout(foot)

    def _can_manage(self) -> bool:
        session = self._ctx.auth.current_session
        return session is not None and session.has_permission(Permission.MASTERS_MANAGE)

    def _selected_item(self) -> MasterItem | None:
        row = self._table.currentRow()
        if 0 <= row < len(self._items):
            return self._items[row]
        return None

    def refresh(self) -> None:
        session = self._ctx.auth.current_session
        if session is None:
            return
        can_manage = self._can_manage()
        self._add_btn.setVisible(can_manage)
        if not can_manage:
            self._banner.set_message(
                "Read-only view: only Administrators and Payroll Managers can add, edit, or deactivate masters.",
                "info",
            )
        else:
            if "Read-only view" in self._banner._label.text():
                self._banner.clear()

        status_text = self._status_filter.currentText()
        active_only: bool | None = None
        if status_text == "Active":
            active_only = True
        elif status_text == "Inactive":
            active_only = False

        try:
            self._items = self._ctx.masters.list_items(
                session,
                self._kind,
                search=self._search.text().strip(),
                active_only=active_only,
            )
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            self._items = []

        self._table.setRowCount(0)
        for row_idx, item in enumerate(self._items):
            self._table.insertRow(row_idx)
            name_display = f"{item.name}  [System]" if item.is_system else item.name
            self._table.setItem(row_idx, 0, QTableWidgetItem(name_display))
            self._table.setItem(row_idx, 1, QTableWidgetItem(item.description or "—"))

            col = 2
            if self._show_usage:
                usage_item = QTableWidgetItem(str(item.usage_count))
                usage_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self._table.setItem(row_idx, col, usage_item)
                col += 1

            status_item = QTableWidgetItem("Active" if item.is_active else "Inactive")
            status_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            status_item.setForeground(
                Qt.GlobalColor.darkGreen if item.is_active else Qt.GlobalColor.red
            )
            self._table.setItem(row_idx, col, status_item)
            col += 1

            self._table.setItem(row_idx, col, QTableWidgetItem(format_display_timestamp(item.updated_at)))

        self._count_lbl.setText(f"{len(self._items)} {self._label.lower()} record(s)")
        self._update_buttons()

    def _update_buttons(self) -> None:
        can_manage = self._can_manage()
        selected = self._selected_item()
        has_sel = selected is not None

        self._edit_btn.setVisible(can_manage)
        self._toggle_btn.setVisible(can_manage)
        self._edit_btn.setEnabled(can_manage and has_sel)
        self._toggle_btn.setEnabled(can_manage and has_sel)

        if selected and not selected.is_active:
            self._toggle_btn.setText("Activate")
            self._toggle_btn.setProperty("variant", "primary")
        else:
            self._toggle_btn.setText("Deactivate")
            self._toggle_btn.setProperty("variant", "danger")
        self._toggle_btn.style().unpolish(self._toggle_btn)
        self._toggle_btn.style().polish(self._toggle_btn)

    def _on_add(self) -> None:
        session = self._ctx.auth.current_session
        if session is None or not self._can_manage():
            return
        dlg = MasterDialog(self._ctx.masters, session, self._kind, self._label, parent=self)
        if dlg.exec():
            self.refresh()
            if dlg.saved_item:
                self._banner.set_message(
                    f"{self._label} '{dlg.saved_item.name}' added successfully.", "success"
                )

    def _on_edit(self) -> None:
        session = self._ctx.auth.current_session
        selected = self._selected_item()
        if session is None or selected is None or not self._can_manage():
            return
        dlg = MasterDialog(
            self._ctx.masters,
            session,
            self._kind,
            self._label,
            editing_item=selected,
            parent=self,
        )
        if dlg.exec():
            self.refresh()
            if dlg.saved_item:
                self._banner.set_message(
                    f"{self._label} '{dlg.saved_item.name}' updated successfully.", "success"
                )

    def _on_toggle_active(self) -> None:
        session = self._ctx.auth.current_session
        selected = self._selected_item()
        if session is None or selected is None or not self._can_manage():
            return
        new_state = not selected.is_active
        verb = "activate" if new_state else "deactivate"
        extra = ""
        if not new_state and self._show_usage and selected.usage_count > 0:
            extra = (
                f"\n\nNote: {selected.usage_count} employee record(s) currently reference this "
                f"{self._label.lower()}. Existing records will be preserved, but it cannot be "
                "selected for new registrations."
            )
        reply = QMessageBox.question(
            self,
            f"Confirm {verb.title()}",
            f"Are you sure you want to {verb} {self._label.lower()} '{selected.name}'?{extra}",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        try:
            self._ctx.masters.set_item_active(session, self._kind, selected.id, new_state)
            self.refresh()
            self._banner.set_message(
                f"{self._label} '{selected.name}' is now {'active' if new_state else 'inactive'}.",
                "success",
            )
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")


class MastersPage(QWidget):
    """Unified Phase 2 master data page with tabs for Departments, Categories, and Payment Modes."""

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        root.addWidget(
            PageHeader(
                "Departments, Categories & Payment Modes",
                "Maintain Reliance Poly Pack reference masters used by employee registration and payroll.",
            )
        )

        self._tabs = QTabWidget()
        self._dept_tab = _MasterTabWidget(ctx, MasterKind.DEPARTMENT, "Department", show_usage=True)
        self._cat_tab = _MasterTabWidget(ctx, MasterKind.CATEGORY, "Category", show_usage=True)
        self._mode_tab = _MasterTabWidget(ctx, MasterKind.PAYMENT_MODE, "Payment Mode", show_usage=False)

        self._tabs.addTab(self._dept_tab, "Departments")
        self._tabs.addTab(self._cat_tab, "Employee Categories")
        self._tabs.addTab(self._mode_tab, "Payment Modes")
        self._tabs.currentChanged.connect(lambda _idx: self.refresh())
        root.addWidget(self._tabs, 1)

    def refresh(self) -> None:
        current = self._tabs.currentWidget()
        if current is not None and hasattr(current, "refresh"):
            current.refresh()
