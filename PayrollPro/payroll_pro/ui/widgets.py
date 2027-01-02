"""Reusable polished UI widgets for Payroll Pro."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from payroll_pro.ui import theme
from payroll_pro.ui.icons import render_icon


def make_card(parent: QWidget | None = None, subtle: bool = False) -> QFrame:
    card = QFrame(parent)
    card.setObjectName("SubtleCard" if subtle else "Card")
    return card


def make_badge(text: str, tone: str = "info") -> QLabel:
    """Create a compact semantic status badge label."""
    palette = {
        "success": (theme.SUCCESS_BG, theme.SUCCESS_TEXT, theme.SUCCESS_BORDER),
        "warning": (theme.WARNING_BG, theme.WARNING_TEXT, theme.WARNING_BORDER),
        "danger": (theme.DANGER_BG, theme.DANGER_TEXT, theme.DANGER_BORDER),
        "info": (theme.PRIMARY_SOFT, theme.PRIMARY_PRESSED, theme.PRIMARY_BORDER),
        "neutral": ("#F1F5F9", theme.TEXT_SECONDARY, theme.BORDER_STRONG),
    }
    bg, fg, border = palette.get(tone, palette["neutral"])
    label = QLabel(text)
    label.setAlignment(Qt.AlignmentFlag.AlignCenter)
    label.setStyleSheet(
        f"background-color: {bg}; color: {fg}; border: 1px solid {border};"
        "border-radius: 10px; padding: 2px 9px; font-size: 11px; font-weight: 700;"
    )
    label.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
    return label


class InfoBanner(QFrame):
    """Inline notification banner (info, success, warning, danger)."""

    def __init__(self, text: str = "", tone: str = "info", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._label = QLabel(text)
        self._label.setWordWrap(True)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 9, 12, 9)
        layout.addWidget(self._label)
        self.set_message(text, tone)
        self.setVisible(bool(text))

    def set_message(self, text: str, tone: str = "info") -> None:
        colors = {
            "info": theme.PRIMARY_PRESSED,
            "success": theme.SUCCESS_TEXT,
            "warning": theme.WARNING_TEXT,
            "danger": theme.DANGER_TEXT,
        }
        self.setProperty("banner", tone)
        self._label.setStyleSheet(
            f"color: {colors.get(tone, theme.TEXT_PRIMARY)}; font-size: 12px; font-weight: 600;"
            "background: transparent; border: none;"
        )
        self._label.setText(text)
        self.style().unpolish(self)
        self.style().polish(self)
        self.setVisible(bool(text))

    def clear(self) -> None:
        self._label.clear()
        self.setVisible(False)


class StatCard(QFrame):
    """KPI summary card displayed on the dashboard."""

    def __init__(
        self,
        title: str,
        value: str,
        hint: str,
        icon_name: str,
        accent: str = theme.PRIMARY,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("Card")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 16, 18, 16)
        outer.setSpacing(6)

        top = QHBoxLayout()
        top.setSpacing(8)
        self._title_lbl = QLabel(title)
        self._title_lbl.setObjectName("StatLabel")
        top.addWidget(self._title_lbl)
        top.addStretch()

        from PySide6.QtGui import QColor

        c = QColor(accent)
        icon_box = QLabel()
        icon_box.setFixedSize(34, 34)
        icon_box.setAlignment(Qt.AlignmentFlag.AlignCenter)
        icon_box.setPixmap(render_icon(icon_name, accent, 18).pixmap(18, 18))
        icon_box.setStyleSheet(
            f"background-color: rgba({c.red()}, {c.green()}, {c.blue()}, 0.14);"
            "border-radius: 8px; border: none;"
        )
        top.addWidget(icon_box)
        outer.addLayout(top)

        self._value_lbl = QLabel(value)
        self._value_lbl.setObjectName("StatValue")
        outer.addWidget(self._value_lbl)

        self._hint_lbl = QLabel(hint)
        self._hint_lbl.setObjectName("StatHint")
        self._hint_lbl.setWordWrap(True)
        outer.addWidget(self._hint_lbl)

    def update_values(self, value: str, hint: str | None = None) -> None:
        self._value_lbl.setText(value)
        if hint is not None:
            self._hint_lbl.setText(hint)


class PasswordField(QWidget):
    """Password input with an accessible Show/Hide toggle button."""

    def __init__(self, placeholder: str = "Enter password", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        self.input = QLineEdit()
        self.input.setPlaceholderText(placeholder)
        self.input.setEchoMode(QLineEdit.EchoMode.Password)
        layout.addWidget(self.input, 1)

        self._toggle_btn = QPushButton("Show")
        self._toggle_btn.setFixedWidth(68)
        self._toggle_btn.setStyleSheet("padding: 7px 6px;")
        self._toggle_btn.setCheckable(True)
        self._toggle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._toggle_btn.setToolTip("Show or hide password")
        self._toggle_btn.toggled.connect(self._on_toggle)
        layout.addWidget(self._toggle_btn)

    def _on_toggle(self, checked: bool) -> None:
        self.input.setEchoMode(
            QLineEdit.EchoMode.Normal if checked else QLineEdit.EchoMode.Password
        )
        self._toggle_btn.setText("Hide" if checked else "Show")

    def text(self) -> str:
        return self.input.text()

    def clear(self) -> None:
        self.input.clear()

    def setFocus(self) -> None:  # type: ignore[override]
        self.input.setFocus()


class PageHeader(QWidget):
    """Consistent header row at the top of each workspace page."""

    def __init__(
        self,
        title: str,
        subtitle: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 4)
        row.setSpacing(12)

        text_col = QVBoxLayout()
        text_col.setSpacing(2)
        self.title_lbl = QLabel(title)
        self.title_lbl.setObjectName("PageTitle")
        self.subtitle_lbl = QLabel(subtitle)
        self.subtitle_lbl.setObjectName("PageSubtitle")
        self.subtitle_lbl.setWordWrap(True)
        text_col.addWidget(self.title_lbl)
        text_col.addWidget(self.subtitle_lbl)
        row.addLayout(text_col, 1)

        self.actions_layout = QHBoxLayout()
        self.actions_layout.setSpacing(8)
        row.addLayout(self.actions_layout)


class BrandPanel(QFrame):
    """Left dark-navy branding column used in Setup and Login dialogs."""

    def __init__(self, headline: str, description: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("AuthBrandPanel")
        self.setFixedWidth(310)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(30, 34, 30, 30)
        layout.setSpacing(14)

        from payroll_pro.config import APP_VERSION

        badge = make_badge(f"RELEASE v{APP_VERSION}", "info")
        badge.setStyleSheet(
            "background-color: #1E3A8A; color: #BFDBFE; border: 1px solid #3B82F6;"
            "border-radius: 10px; padding: 3px 10px; font-size: 10px; font-weight: 700;"
        )
        layout.addWidget(badge)

        logo = QLabel("PAYROLL PRO")
        logo.setStyleSheet("color: #FFFFFF; font-size: 24px; font-weight: 800; letter-spacing: 1px;")
        layout.addWidget(logo)

        company = QLabel("Desktop Payroll Management")
        company.setStyleSheet("color: #93C5FD; font-size: 14px; font-weight: 600;")
        layout.addWidget(company)

        divider = QFrame()
        divider.setFixedHeight(1)
        divider.setStyleSheet(f"background-color: {theme.NAVY_800}; border: none;")
        layout.addWidget(divider)

        h = QLabel(headline)
        h.setWordWrap(True)
        h.setStyleSheet("color: #F8FAFC; font-size: 16px; font-weight: 700;")
        layout.addWidget(h)

        d = QLabel(description)
        d.setWordWrap(True)
        d.setStyleSheet("color: #94A3B8; font-size: 12.5px; line-height: 1.5;")
        layout.addWidget(d)

        layout.addStretch()

        bullets = [
            "SQLite local database (payroll_pro.db)",
            "Role-based access control & audit logs",
            "Automatic & manual verified backups",
        ]
        for b in bullets:
            lbl = QLabel(f"•  {b}")
            lbl.setWordWrap(True)
            lbl.setStyleSheet("color: #CBD5E1; font-size: 12px;")
            layout.addWidget(lbl)
