"""Create / Edit user account dialog."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from payroll_pro.exceptions import PayrollProError
from payroll_pro.models import Role, SessionContext, User
from payroll_pro.services.user_service import UserService
from payroll_pro.ui import theme
from payroll_pro.ui.widgets import InfoBanner, PasswordField


class UserDialog(QDialog):
    """Modal dialog for creating a new user or editing an existing account."""

    def __init__(
        self,
        user_service: UserService,
        session: SessionContext,
        roles: list[Role],
        editing_user: User | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._users = user_service
        self._session = session
        self._roles = roles
        self._editing = editing_user
        self.saved_user: User | None = None

        is_edit = editing_user is not None
        self.setWindowTitle("Edit User Account" if is_edit else "Create New User Account")
        self.setModal(True)
        self.setMinimumWidth(460)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.setSpacing(10)

        heading = QLabel("Edit User Account" if is_edit else "Create User Account")
        heading.setStyleSheet(f"font-size: 18px; font-weight: 700; color: {theme.TEXT_PRIMARY};")
        layout.addWidget(heading)

        self._banner = InfoBanner()
        layout.addWidget(self._banner)

        lbl_u = QLabel("Username")
        lbl_u.setObjectName("FormLabel")
        self._username = QLineEdit()
        self._username.setPlaceholderText("3–32 characters (e.g., priya.k)")
        if is_edit and editing_user:
            self._username.setText(editing_user.username)
            self._username.setEnabled(False)
        layout.addWidget(lbl_u)
        layout.addWidget(self._username)

        lbl_n = QLabel("Full Name")
        lbl_n.setObjectName("FormLabel")
        self._full_name = QLineEdit()
        self._full_name.setPlaceholderText("e.g., Priya Kulkarni")
        if is_edit and editing_user:
            self._full_name.setText(editing_user.full_name)
        layout.addWidget(lbl_n)
        layout.addWidget(self._full_name)

        lbl_r = QLabel("Role")
        lbl_r.setObjectName("FormLabel")
        self._role_combo = QComboBox()
        selected_idx = 0
        for idx, role in enumerate(roles):
            self._role_combo.addItem(role.name, role.id)
            if is_edit and editing_user and role.id == editing_user.role_id:
                selected_idx = idx
        self._role_combo.setCurrentIndex(selected_idx)
        self._role_combo.currentIndexChanged.connect(self._update_role_desc)
        layout.addWidget(lbl_r)
        layout.addWidget(self._role_combo)

        self._role_desc = QLabel()
        self._role_desc.setWordWrap(True)
        self._role_desc.setStyleSheet(
            f"font-size: 11.5px; color: {theme.TEXT_MUTED}; padding: 2px 0;"
        )
        layout.addWidget(self._role_desc)
        self._update_role_desc()

        if not is_edit:
            lbl_p = QLabel("Initial Password")
            lbl_p.setObjectName("FormLabel")
            self._password = PasswordField("Min 8 chars, upper, lower, digit, symbol")
            layout.addWidget(lbl_p)
            layout.addWidget(self._password)

            lbl_c = QLabel("Confirm Password")
            lbl_c.setObjectName("FormLabel")
            self._confirm = PasswordField("Re-enter initial password")
            layout.addWidget(lbl_c)
            layout.addWidget(self._confirm)

            self._must_change = QCheckBox("Require user to change password on first login")
            self._must_change.setChecked(True)
            layout.addWidget(self._must_change)
        else:
            self._password = None
            self._confirm = None
            self._must_change = None

        self._active_check = QCheckBox("Account is Active (can sign in)")
        self._active_check.setChecked(editing_user.is_active if editing_user else True)
        layout.addWidget(self._active_check)

        layout.addSpacing(8)
        btns = QHBoxLayout()
        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        btns.addStretch()
        btns.addWidget(cancel_btn)

        save_btn = QPushButton("Save Changes" if is_edit else "Create User")
        save_btn.setProperty("variant", "primary")
        save_btn.setDefault(True)
        save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        save_btn.clicked.connect(self._on_save)
        btns.addWidget(save_btn)
        layout.addLayout(btns)

    def _update_role_desc(self) -> None:
        idx = self._role_combo.currentIndex()
        if 0 <= idx < len(self._roles):
            self._role_desc.setText(self._roles[idx].description)

    def _on_save(self) -> None:
        self._banner.clear()
        role_id = int(self._role_combo.currentData())
        try:
            if self._editing is None:
                assert self._password is not None and self._confirm is not None and self._must_change is not None
                self.saved_user = self._users.create_user(
                    self._session,
                    username=self._username.text(),
                    full_name=self._full_name.text(),
                    password=self._password.text(),
                    confirm_password=self._confirm.text(),
                    role_id=role_id,
                    is_active=self._active_check.isChecked(),
                    must_change_password=self._must_change.isChecked(),
                )
            else:
                self.saved_user = self._users.update_user(
                    self._session,
                    user_id=self._editing.id,
                    full_name=self._full_name.text(),
                    role_id=role_id,
                    is_active=self._active_check.isChecked(),
                )
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        except Exception as exc:
            self._banner.set_message(f"Unexpected error: {exc}", "danger")
            return
        self.accept()
