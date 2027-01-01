"""User Management page for Administrators and read-only Payroll Managers."""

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
    QVBoxLayout,
    QWidget,
)

from payroll_pro.exceptions import PayrollProError
from payroll_pro.models import Role, User
from payroll_pro.security.permissions import Permission
from payroll_pro.services.container import AppContext
from payroll_pro.time_utils import format_display_timestamp
from payroll_pro.ui import theme
from payroll_pro.ui.dialogs.reset_password_dialog import ResetPasswordDialog
from payroll_pro.ui.dialogs.user_dialog import UserDialog
from payroll_pro.ui.widgets import InfoBanner, PageHeader, make_card


class UsersPage(QWidget):
    """Displays and manages application user accounts with search and filtering."""

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self._all_users: list[User] = []
        self._filtered_users: list[User] = []
        self._roles: list[Role] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        header = PageHeader(
            "User Management",
            "Create accounts, assign roles, reset passwords, unlock accounts, and protect the last active Administrator.",
        )
        self._create_btn = QPushButton("+ New User")
        self._create_btn.setProperty("variant", "primary")
        self._create_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._create_btn.clicked.connect(self._on_create)
        header.actions_layout.addWidget(self._create_btn)
        root.addWidget(header)

        self._banner = InfoBanner()
        root.addWidget(self._banner)

        # Toolbar Card
        toolbar_card = make_card()
        tb = QHBoxLayout(toolbar_card)
        tb.setContentsMargins(14, 10, 14, 10)
        tb.setSpacing(10)

        self._search = QLineEdit()
        self._search.setPlaceholderText("Search by username or full name...")
        self._search.setClearButtonEnabled(True)
        self._search.textChanged.connect(self._apply_filter)
        tb.addWidget(self._search, 2)

        self._role_filter = QComboBox()
        self._role_filter.addItem("All Roles", "")
        self._role_filter.currentIndexChanged.connect(self._apply_filter)
        tb.addWidget(self._role_filter, 1)

        self._status_filter = QComboBox()
        self._status_filter.addItems(["All Statuses", "Active", "Inactive", "Locked", "Password Reset"])
        self._status_filter.currentIndexChanged.connect(self._apply_filter)
        tb.addWidget(self._status_filter, 1)

        refresh_btn = QPushButton("Refresh")
        refresh_btn.clicked.connect(self.refresh)
        tb.addWidget(refresh_btn)
        root.addWidget(toolbar_card)

        # Table Card
        table_card = make_card()
        tc = QVBoxLayout(table_card)
        tc.setContentsMargins(14, 12, 14, 12)
        tc.setSpacing(10)

        self._table = QTableWidget(0, 6)
        self._table.setHorizontalHeaderLabels(
            ["Username", "Full Name", "Role", "Status", "Last Sign-In", "Created"]
        )
        self._table.setAlternatingRowColors(True)
        self._table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self._table.verticalHeader().setVisible(False)
        self._table.itemSelectionChanged.connect(self._update_action_buttons)
        self._table.doubleClicked.connect(self._on_edit)

        hdr = self._table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)
        tc.addWidget(self._table, 1)

        # Row action bar
        action_bar = QHBoxLayout()
        action_bar.setSpacing(8)
        self._count_lbl = QLabel("0 users")
        self._count_lbl.setStyleSheet(f"font-size: 12px; color: {theme.TEXT_MUTED};")
        action_bar.addWidget(self._count_lbl)
        action_bar.addStretch()

        self._edit_btn = QPushButton("Edit")
        self._edit_btn.clicked.connect(self._on_edit)
        self._reset_btn = QPushButton("Reset Password")
        self._reset_btn.clicked.connect(self._on_reset_password)
        self._unlock_btn = QPushButton("Unlock")
        self._unlock_btn.clicked.connect(self._on_unlock)
        self._toggle_active_btn = QPushButton("Deactivate")
        self._toggle_active_btn.setProperty("variant", "danger")
        self._toggle_active_btn.clicked.connect(self._on_toggle_active)

        action_bar.addWidget(self._edit_btn)
        action_bar.addWidget(self._reset_btn)
        action_bar.addWidget(self._unlock_btn)
        action_bar.addWidget(self._toggle_active_btn)
        tc.addLayout(action_bar)

        root.addWidget(table_card, 1)

    def _can_manage(self) -> bool:
        session = self._ctx.auth.current_session
        return session is not None and session.has_permission(Permission.USERS_MANAGE)

    def _selected_user(self) -> User | None:
        row = self._table.currentRow()
        if 0 <= row < len(self._filtered_users):
            return self._filtered_users[row]
        return None

    def refresh(self) -> None:
        self._banner.clear()
        session = self._ctx.auth.current_session
        if session is None:
            return
        can_manage = self._can_manage()
        self._create_btn.setVisible(can_manage)
        if not can_manage:
            self._banner.set_message(
                "Read-only view: only Administrators can create, edit, unlock, or deactivate user accounts.",
                "info",
            )

        try:
            self._roles = self._ctx.users.list_roles(session)
            self._all_users = self._ctx.users.list_users(session)
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            self._all_users = []
            self._apply_filter()
            return

        current_role_code = self._role_filter.currentData() or ""
        self._role_filter.blockSignals(True)
        self._role_filter.clear()
        self._role_filter.addItem("All Roles", "")
        for r in self._roles:
            self._role_filter.addItem(r.name, r.code)
        idx = self._role_filter.findData(current_role_code)
        self._role_filter.setCurrentIndex(max(0, idx))
        self._role_filter.blockSignals(False)

        self._apply_filter()

    def _apply_filter(self) -> None:
        query = self._search.text().strip().lower()
        role_code = str(self._role_filter.currentData() or "")
        status_text = self._status_filter.currentText()

        result: list[User] = []
        for u in self._all_users:
            if query and query not in u.username.lower() and query not in u.full_name.lower():
                continue
            if role_code and u.role_code != role_code:
                continue
            if status_text != "All Statuses" and u.status_label != status_text:
                continue
            result.append(u)

        self._filtered_users = result
        self._table.setRowCount(0)
        for row_idx, u in enumerate(result):
            self._table.insertRow(row_idx)
            self._table.setItem(row_idx, 0, QTableWidgetItem(u.username))
            self._table.setItem(row_idx, 1, QTableWidgetItem(u.full_name))
            self._table.setItem(row_idx, 2, QTableWidgetItem(u.role_name))

            status_item = QTableWidgetItem(u.status_label)
            status_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            if u.status_label == "Active":
                status_item.setForeground(Qt.GlobalColor.darkGreen)
            elif u.status_label in ("Locked", "Password Reset"):
                status_item.setForeground(Qt.GlobalColor.darkYellow)
            else:
                status_item.setForeground(Qt.GlobalColor.red)
            self._table.setItem(row_idx, 3, status_item)

            self._table.setItem(row_idx, 4, QTableWidgetItem(format_display_timestamp(u.last_login_at)))
            self._table.setItem(row_idx, 5, QTableWidgetItem(format_display_timestamp(u.created_at)))

        self._count_lbl.setText(f"Showing {len(result)} of {len(self._all_users)} user account(s)")
        self._update_action_buttons()

    def _update_action_buttons(self) -> None:
        can_manage = self._can_manage()
        selected = self._selected_user()
        has_sel = selected is not None

        self._edit_btn.setVisible(can_manage)
        self._reset_btn.setVisible(can_manage)
        self._unlock_btn.setVisible(can_manage)
        self._toggle_active_btn.setVisible(can_manage)

        self._edit_btn.setEnabled(can_manage and has_sel)
        self._reset_btn.setEnabled(can_manage and has_sel)
        self._unlock_btn.setEnabled(can_manage and has_sel and bool(selected and selected.is_locked()))
        self._toggle_active_btn.setEnabled(can_manage and has_sel)
        if selected and not selected.is_active:
            self._toggle_active_btn.setText("Activate")
            self._toggle_active_btn.setProperty("variant", "primary")
        else:
            self._toggle_active_btn.setText("Deactivate")
            self._toggle_active_btn.setProperty("variant", "danger")
        self._toggle_active_btn.style().unpolish(self._toggle_active_btn)
        self._toggle_active_btn.style().polish(self._toggle_active_btn)

    def _on_create(self) -> None:
        session = self._ctx.auth.current_session
        if session is None or not self._can_manage():
            return
        dlg = UserDialog(self._ctx.users, session, self._roles, parent=self)
        if dlg.exec():
            self.refresh()
            if dlg.saved_user:
                self._banner.set_message(f"User '{dlg.saved_user.username}' created successfully.", "success")

    def _on_edit(self) -> None:
        session = self._ctx.auth.current_session
        target = self._selected_user()
        if session is None or target is None or not self._can_manage():
            return
        dlg = UserDialog(self._ctx.users, session, self._roles, editing_user=target, parent=self)
        if dlg.exec():
            self.refresh()
            if dlg.saved_user:
                self._banner.set_message(f"User '{dlg.saved_user.username}' updated successfully.", "success")

    def _on_reset_password(self) -> None:
        session = self._ctx.auth.current_session
        target = self._selected_user()
        if session is None or target is None or not self._can_manage():
            return
        dlg = ResetPasswordDialog(self._ctx.users, session, target, parent=self)
        if dlg.exec():
            self.refresh()
            self._banner.set_message(
                f"Password reset for '{target.username}'. Account lockout cleared.", "success"
            )

    def _on_unlock(self) -> None:
        session = self._ctx.auth.current_session
        target = self._selected_user()
        if session is None or target is None or not self._can_manage():
            return
        try:
            self._ctx.users.unlock_user(session, target.id)
            self.refresh()
            self._banner.set_message(f"Account '{target.username}' has been unlocked.", "success")
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")

    def _on_toggle_active(self) -> None:
        session = self._ctx.auth.current_session
        target = self._selected_user()
        if session is None or target is None or not self._can_manage():
            return
        new_state = not target.is_active
        verb = "activate" if new_state else "deactivate"
        reply = QMessageBox.question(
            self,
            f"Confirm {verb.title()}",
            f"Are you sure you want to {verb} user account '{target.username}' ({target.full_name})?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        try:
            self._ctx.users.set_user_active(session, target.id, new_state)
            self.refresh()
            self._banner.set_message(
                f"User '{target.username}' is now {'active' if new_state else 'inactive'}.",
                "success",
            )
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
