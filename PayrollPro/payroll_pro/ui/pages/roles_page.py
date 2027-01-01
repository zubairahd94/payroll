"""Roles & Permissions Matrix page."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from payroll_pro.exceptions import PayrollProError
from payroll_pro.security.permissions import PERMISSION_DEFINITIONS
from payroll_pro.services.container import AppContext
from payroll_pro.ui import theme
from payroll_pro.ui.widgets import InfoBanner, PageHeader, make_card


class RolesPage(QWidget):
    """Read-only visual matrix showing role capabilities across Phase 1 and planned phases."""

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ctx = ctx

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        header = PageHeader(
            "Roles & Permissions Matrix",
            "System-defined role-based access control (RBAC) enforced in Payroll Pro's service layer.",
        )
        root.addWidget(header)

        self._banner = InfoBanner()
        root.addWidget(self._banner)

        # Role summary cards row
        self._roles_row = QHBoxLayout()
        self._roles_row.setSpacing(12)
        root.addLayout(self._roles_row)

        # Matrix card
        card = make_card()
        cl = QVBoxLayout(card)
        cl.setContentsMargins(14, 14, 14, 14)
        cl.setSpacing(10)

        note = QLabel(
            "Phase 1 permissions are actively enforced now. Phase 2–6 permissions are pre-defined "
            "for transparency and will activate as each module is delivered."
        )
        note.setWordWrap(True)
        note.setStyleSheet(f"font-size: 12px; color: {theme.TEXT_MUTED};")
        cl.addWidget(note)

        self._table = QTableWidget(0, 7)
        self._table.setHorizontalHeaderLabels(
            ["Module", "Permission", "Phase", "Administrator", "Payroll Manager", "Data Entry", "Viewer"]
        )
        self._table.setAlternatingRowColors(True)
        self._table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._table.verticalHeader().setVisible(False)
        hdr = self._table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        for col in range(3, 7):
            hdr.setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        cl.addWidget(self._table, 1)

        root.addWidget(card, 1)

    def refresh(self) -> None:
        self._banner.clear()
        session = self._ctx.auth.current_session
        if session is None:
            return
        try:
            roles = self._ctx.users.list_roles(session)
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return

        # Clear summary cards
        while self._roles_row.count():
            item = self._roles_row.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

        for r in roles:
            rc = make_card()
            rl = QVBoxLayout(rc)
            rl.setContentsMargins(14, 12, 14, 12)
            rl.setSpacing(4)
            t = QLabel(r.name)
            t.setStyleSheet(f"font-size: 13.5px; font-weight: 700; color: {theme.TEXT_PRIMARY};")
            d = QLabel(r.description)
            d.setWordWrap(True)
            d.setStyleSheet(f"font-size: 11.5px; color: {theme.TEXT_SECONDARY};")
            c = QLabel(f"{len(r.permissions)} permission(s) granted")
            c.setStyleSheet(f"font-size: 11px; font-weight: 600; color: {theme.PRIMARY_PRESSED};")
            rl.addWidget(t)
            rl.addWidget(d, 1)
            rl.addWidget(c)
            self._roles_row.addWidget(rc, 1)

        role_by_code = {r.code: r for r in roles}
        order = ["ADMIN", "PAYROLL_MANAGER", "DATA_ENTRY", "VIEWER"]

        self._table.setRowCount(0)
        for row_idx, perm in enumerate(PERMISSION_DEFINITIONS):
            self._table.insertRow(row_idx)
            self._table.setItem(row_idx, 0, QTableWidgetItem(perm.module))
            name_item = QTableWidgetItem(perm.name)
            name_item.setToolTip(perm.description)
            self._table.setItem(row_idx, 1, name_item)

            phase_item = QTableWidgetItem(f"Phase {perm.phase}")
            phase_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            if perm.phase == 1:
                phase_item.setForeground(Qt.GlobalColor.darkBlue)
            else:
                phase_item.setForeground(Qt.GlobalColor.gray)
            self._table.setItem(row_idx, 2, phase_item)

            for offset, code in enumerate(order):
                role = role_by_code.get(code)
                granted = role is not None and perm.code in role.permissions
                cell = QTableWidgetItem("✓" if granted else "—")
                cell.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                cell.setForeground(Qt.GlobalColor.darkGreen if granted else Qt.GlobalColor.gray)
                self._table.setItem(row_idx, 3 + offset, cell)
