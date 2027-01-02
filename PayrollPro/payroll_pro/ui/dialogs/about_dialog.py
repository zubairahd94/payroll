"""Phase 7 About, Release Notes, and Keyboard Shortcuts dialogs."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QTableWidget,
    QTableWidgetItem,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
    QHeaderView,
)

from payroll_pro.config import (
    APP_NAME,
    APP_VERSION_DISPLAY,
    COMPANY_NAME,
    resource_root,
)
from payroll_pro.services.container import AppContext
from payroll_pro.ui import theme


class AboutDialog(QDialog):
    """Displays version, schema, storage paths, and offline update policy."""

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"About {APP_NAME}")
        self.setFixedSize(480, 340)

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 18)
        root.setSpacing(12)

        top = QHBoxLayout()
        top.setSpacing(14)
        icon_path = resource_root() / "assets" / "payroll_pro.png"
        if icon_path.is_file():
            pic = QLabel()
            pic.setPixmap(QPixmap(str(icon_path)).scaled(56, 56, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
            top.addWidget(pic)
        title_col = QVBoxLayout()
        t = QLabel(APP_NAME)
        t.setStyleSheet(f"font-size: 20px; font-weight: 700; color: {theme.TEXT_PRIMARY};")
        v = QLabel(f"Version {APP_VERSION_DISPLAY}")
        v.setStyleSheet(f"font-size: 12.5px; font-weight: 600; color: {theme.PRIMARY};")
        co_name = ctx.get_company_name()
        co = QLabel(f"Prepared for {co_name}" if co_name else "Company name not configured yet")
        co.setStyleSheet(f"font-size: 12px; color: {theme.TEXT_SECONDARY};")
        title_col.addWidget(t)
        title_col.addWidget(v)
        title_col.addWidget(co)
        top.addLayout(title_col, 1)
        root.addLayout(top)

        info = ctx.updates.get_version_info()
        body = QLabel(
            f"<b>Database Schema:</b> v{info['schema_version']} (SQLite 3, WAL mode)<br/>"
            f"<b>Database Path:</b> {ctx.paths.db_path}<br/>"
            f"<b>Backup Folder:</b> {ctx.paths.backup_dir}<br/>"
            f"<b>Payslip Archive:</b> {ctx.paths.resolved_archive_dir}<br/>"
            f"<b>External Config:</b> {ctx.paths.resolved_config_file}<br/><br/>"
            "Updates use manual verified installers with pre-update backup protection "
            "(no automatic background downloads)."
        )
        body.setWordWrap(True)
        body.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        body.setStyleSheet(f"font-size: 12px; color: {theme.TEXT_SECONDARY}; line-height: 1.4;")
        root.addWidget(body, 1)

        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        btns.rejected.connect(self.reject)
        root.addWidget(btns)


class ReleaseNotesDialog(QDialog):
    """Renders bundled RELEASE_NOTES.md inside a scrollable dialog."""

    def __init__(self, markdown_text: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"{APP_NAME} — Release Notes")
        self.resize(700, 540)

        root = QVBoxLayout(self)
        browser = QTextBrowser()
        browser.setMarkdown(markdown_text)
        root.addWidget(browser, 1)

        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        btns.rejected.connect(self.reject)
        root.addWidget(btns)


class ShortcutsDialog(QDialog):
    """Displays keyboard shortcuts reference table."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"{APP_NAME} — Keyboard Shortcuts")
        self.resize(440, 380)

        root = QVBoxLayout(self)
        rows = [
            ("Alt+1", "Dashboard"),
            ("Alt+2", "User Management"),
            ("Alt+3", "Roles & Permissions"),
            ("Alt+4", "Audit Logs"),
            ("Alt+5", "Backup & Restore"),
            ("Alt+6", "Change Password"),
            ("Alt+7", "Masters"),
            ("Alt+8", "Employees"),
            ("Alt+9", "Employee Reports"),
            ("F5", "Refresh Current Page"),
            ("Ctrl+L", "Sign Out"),
            ("Enter", "Submit Dialog / Search"),
        ]
        table = QTableWidget(len(rows), 2)
        table.setHorizontalHeaderLabels(["Shortcut", "Action"])
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        table.verticalHeader().setVisible(False)
        table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        for i, (sc, desc) in enumerate(rows):
            table.setItem(i, 0, QTableWidgetItem(sc))
            table.setItem(i, 1, QTableWidgetItem(desc))
        root.addWidget(table, 1)

        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        btns.rejected.connect(self.reject)
        root.addWidget(btns)
