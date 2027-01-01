"""Honest placeholder page for upcoming Phases 2–6 modules (no fake data or actions)."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from payroll_pro.ui import theme
from payroll_pro.ui.icons import render_icon
from payroll_pro.ui.widgets import make_badge, make_card


class PlaceholderPage(QWidget):
    """Displays scope overview for a future development phase module."""

    def __init__(
        self,
        title: str,
        phase_label: str,
        icon_name: str,
        description: str,
        planned_items: list[str],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(40, 48, 40, 40)
        root.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)

        card = make_card()
        card.setMaximumWidth(640)
        cl = QVBoxLayout(card)
        cl.setContentsMargins(36, 32, 36, 32)
        cl.setSpacing(12)
        cl.setAlignment(Qt.AlignmentFlag.AlignHCenter)

        icon_lbl = QLabel()
        icon_lbl.setFixedSize(56, 56)
        icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon_lbl.setPixmap(render_icon(icon_name, theme.PRIMARY, 28).pixmap(28, 28))
        icon_lbl.setStyleSheet(
            f"background-color: {theme.PRIMARY_SOFT}; border: 1px solid {theme.PRIMARY_BORDER};"
            "border-radius: 14px;"
        )
        cl.addWidget(icon_lbl, 0, Qt.AlignmentFlag.AlignHCenter)

        badge = make_badge(f"PLANNED — {phase_label.upper()}", "info")
        cl.addWidget(badge, 0, Qt.AlignmentFlag.AlignHCenter)

        t = QLabel(title)
        t.setAlignment(Qt.AlignmentFlag.AlignCenter)
        t.setStyleSheet(f"font-size: 22px; font-weight: 700; color: {theme.TEXT_PRIMARY};")
        cl.addWidget(t)

        desc = QLabel(description)
        desc.setWordWrap(True)
        desc.setAlignment(Qt.AlignmentFlag.AlignCenter)
        desc.setStyleSheet(f"font-size: 13px; color: {theme.TEXT_SECONDARY};")
        cl.addWidget(desc)

        sub_card = make_card(subtle=True)
        sl = QVBoxLayout(sub_card)
        sl.setContentsMargins(20, 14, 20, 14)
        sl.setSpacing(6)
        sh = QLabel("Planned Scope (Not Implemented in Phase 1)")
        sh.setStyleSheet(f"font-size: 12px; font-weight: 700; color: {theme.TEXT_SECONDARY};")
        sl.addWidget(sh)
        for item in planned_items:
            il = QLabel(f"•  {item}")
            il.setWordWrap(True)
            il.setStyleSheet(f"font-size: 12.5px; color: {theme.TEXT_PRIMARY};")
            sl.addWidget(il)
        cl.addWidget(sub_card)

        foot = QLabel(
            "This module is intentionally disabled until Phase 1 is reviewed and approved."
        )
        foot.setAlignment(Qt.AlignmentFlag.AlignCenter)
        foot.setStyleSheet(f"font-size: 11.5px; color: {theme.TEXT_MUTED}; margin-top: 4px;")
        cl.addWidget(foot)

        root.addWidget(card)

    def refresh(self) -> None:
        pass
