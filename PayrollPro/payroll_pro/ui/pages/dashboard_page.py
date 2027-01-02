"""Minimal clean Dashboard displaying only Company Name, Date, and live Time."""

from __future__ import annotations

from datetime import datetime
from typing import Callable

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QFrame,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from payroll_pro.security.permissions import Permission
from payroll_pro.services.container import AppContext
from payroll_pro.ui import theme


class DashboardPage(QWidget):
    """Focused landing workspace showing configured Company Name, Date, and live Time."""

    def __init__(
        self,
        ctx: AppContext,
        navigate_cb: Callable[[str], None],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self._navigate = navigate_cb

        root = QVBoxLayout(self)
        root.setContentsMargins(32, 32, 32, 32)
        root.setAlignment(Qt.AlignmentFlag.AlignCenter)

        card = QFrame()
        card.setObjectName("Card")
        card.setMinimumWidth(560)
        card.setMaximumWidth(720)
        card.setStyleSheet(
            f"QFrame#Card {{ background-color: #FFFFFF; border: 1px solid {theme.BORDER}; border-radius: 14px; }}"
        )
        cl = QVBoxLayout(card)
        cl.setContentsMargins(48, 52, 48, 52)
        cl.setSpacing(14)
        cl.setAlignment(Qt.AlignmentFlag.AlignCenter)

        accent = QFrame()
        accent.setFixedSize(64, 4)
        accent.setStyleSheet(f"background-color: {theme.PRIMARY}; border-radius: 2px;")
        cl.addWidget(accent, 0, Qt.AlignmentFlag.AlignCenter)

        self._company_lbl = QLabel("")
        self._company_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._company_lbl.setWordWrap(True)
        self._company_lbl.setStyleSheet(
            f"font-size: 32px; font-weight: 800; color: {theme.NAVY_900}; background: transparent; border: none;"
        )
        cl.addWidget(self._company_lbl)

        divider = QFrame()
        divider.setFixedSize(260, 1)
        divider.setStyleSheet(f"background-color: {theme.BORDER}; border: none;")
        cl.addWidget(divider, 0, Qt.AlignmentFlag.AlignCenter)

        self._date_lbl = QLabel("")
        self._date_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._date_lbl.setStyleSheet(
            f"font-size: 18px; font-weight: 600; color: {theme.TEXT_SECONDARY}; background: transparent; border: none;"
        )
        cl.addWidget(self._date_lbl)

        self._time_lbl = QLabel("")
        self._time_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._time_lbl.setStyleSheet(
            f"font-size: 40px; font-weight: 700; color: {theme.PRIMARY}; background: transparent; border: none;"
        )
        cl.addWidget(self._time_lbl)

        self._set_co_btn = QPushButton("Set Company Name")
        self._set_co_btn.setProperty("variant", "primary")
        self._set_co_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._set_co_btn.setVisible(False)
        self._set_co_btn.clicked.connect(lambda: self._navigate("payslip_settings"))
        cl.addWidget(self._set_co_btn, 0, Qt.AlignmentFlag.AlignCenter)

        root.addWidget(card, 0, Qt.AlignmentFlag.AlignCenter)

        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._tick_clock)
        self._timer.start()
        self._tick_clock()

    def _tick_clock(self) -> None:
        now = datetime.now()
        self._date_lbl.setText(now.strftime("%A, %d %B %Y"))
        self._time_lbl.setText(now.strftime("%I:%M:%S %p"))

    def refresh(self) -> None:
        co_name = self._ctx.get_company_name()
        if co_name:
            self._company_lbl.setText(co_name)
            self._company_lbl.setStyleSheet(
                f"font-size: 32px; font-weight: 800; color: {theme.NAVY_900}; background: transparent; border: none;"
            )
            self._set_co_btn.setVisible(False)
        else:
            self._company_lbl.setText("Company Name Not Set")
            self._company_lbl.setStyleSheet(
                f"font-size: 24px; font-weight: 700; color: {theme.TEXT_MUTED}; background: transparent; border: none;"
            )
            session = self._ctx.auth.current_session
            can_cfg = session is not None and session.has_permission(Permission.PAYSLIP_SETTINGS_MANAGE)
            self._set_co_btn.setVisible(can_cfg)
        self._tick_clock()
