"""Self-service Change Password workspace page."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from payroll_pro.exceptions import PayrollProError
from payroll_pro.security.passwords import evaluate_password_rules
from payroll_pro.services.container import AppContext
from payroll_pro.ui import theme
from payroll_pro.ui.widgets import InfoBanner, PageHeader, PasswordField, make_card


class ChangePasswordPage(QWidget):
    """Allows the logged-in user to update their password safely."""

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ctx = ctx

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        header = PageHeader(
            "Change Password",
            "Update your personal login password. Passwords are stored using salted scrypt hashing.",
        )
        root.addWidget(header)

        row = QHBoxLayout()
        card = make_card()
        card.setMaximumWidth(540)
        cl = QVBoxLayout(card)
        cl.setContentsMargins(24, 22, 24, 22)
        cl.setSpacing(10)

        self._user_lbl = QLabel("Account: —")
        self._user_lbl.setStyleSheet(f"font-size: 13px; font-weight: 700; color: {theme.TEXT_PRIMARY};")
        cl.addWidget(self._user_lbl)

        self._banner = InfoBanner()
        cl.addWidget(self._banner)

        lbl_cur = QLabel("Current Password")
        lbl_cur.setObjectName("FormLabel")
        self._current = PasswordField("Enter current password")
        cl.addWidget(lbl_cur)
        cl.addWidget(self._current)

        lbl_new = QLabel("New Password")
        lbl_new.setObjectName("FormLabel")
        self._new = PasswordField("Create a strong new password")
        cl.addWidget(lbl_new)
        cl.addWidget(self._new)

        lbl_con = QLabel("Confirm New Password")
        lbl_con.setObjectName("FormLabel")
        self._confirm = PasswordField("Re-enter new password")
        cl.addWidget(lbl_con)
        cl.addWidget(self._confirm)

        self._rule_labels: list[QLabel] = []
        rules_box = QVBoxLayout()
        rules_box.setSpacing(3)
        for text, _ in evaluate_password_rules(""):
            lbl = QLabel(f"○  {text}")
            lbl.setStyleSheet(f"font-size: 12px; color: {theme.TEXT_MUTED};")
            rules_box.addWidget(lbl)
            self._rule_labels.append(lbl)
        cl.addLayout(rules_box)

        self._new.input.textChanged.connect(self._update_rules)
        cl.addSpacing(8)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        clear_btn = QPushButton("Clear")
        clear_btn.clicked.connect(self._clear_fields)
        btn_row.addWidget(clear_btn)

        save_btn = QPushButton("Update Password")
        save_btn.setProperty("variant", "primary")
        save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        save_btn.clicked.connect(self._on_submit)
        btn_row.addWidget(save_btn)
        cl.addLayout(btn_row)

        row.addWidget(card, 1)
        row.addStretch(1)
        root.addLayout(row)
        root.addStretch()

    def refresh(self) -> None:
        self._banner.clear()
        self._clear_fields()
        session = self._ctx.auth.current_session
        if session:
            self._user_lbl.setText(
                f"Account: {session.user.full_name} ({session.user.username}) • {session.user.role_name}"
            )

    def _clear_fields(self) -> None:
        self._current.clear()
        self._new.clear()
        self._confirm.clear()
        self._update_rules("")

    def _update_rules(self, pwd: str) -> None:
        for lbl, (text, ok) in zip(self._rule_labels, evaluate_password_rules(pwd)):
            if ok:
                lbl.setText(f"✓  {text}")
                lbl.setStyleSheet(f"font-size: 12px; color: {theme.SUCCESS_TEXT}; font-weight: 600;")
            else:
                lbl.setText(f"○  {text}")
                lbl.setStyleSheet(f"font-size: 12px; color: {theme.TEXT_MUTED};")

    def _on_submit(self) -> None:
        self._banner.clear()
        session = self._ctx.auth.current_session
        if session is None:
            return
        try:
            self._ctx.auth.change_own_password(
                session,
                current_password=self._current.text(),
                new_password=self._new.text(),
                confirm_password=self._confirm.text(),
            )
            self._clear_fields()
            self._banner.set_message("Your password has been updated successfully.", "success")
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
