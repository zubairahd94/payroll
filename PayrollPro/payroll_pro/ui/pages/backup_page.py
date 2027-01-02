"""Manual Database Backup, Verification & Restore page."""

from __future__ import annotations

from datetime import datetime
from typing import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from payroll_pro.exceptions import PayrollProError
from payroll_pro.models import BackupInfo
from payroll_pro.security.permissions import Permission
from payroll_pro.services.container import AppContext
from payroll_pro.time_utils import format_display_timestamp
from payroll_pro.ui import theme
from payroll_pro.ui.widgets import InfoBanner, PageHeader, make_card


def _fmt_size(n: int) -> str:
    if n < 1024:
        return f"{n} B"
    if n < 1024 * 1024:
        return f"{n / 1024:.1f} KB"
    return f"{n / (1024 * 1024):.2f} MB"


class BackupPage(QWidget):
    """Provides verified manual/automatic SQLite backups and safe restore workflows."""

    def __init__(
        self,
        ctx: AppContext,
        on_database_restored: Callable[[str], None],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self._on_restored = on_database_restored
        self._backups: list[BackupInfo] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(12)

        header = PageHeader(
            "Backup & Restore",
            "Create transactionally consistent SQLite backups, configure automatic daily backups, verify integrity, and safely restore payroll_pro.db.",
        )
        root.addWidget(header)

        self._banner = InfoBanner()
        root.addWidget(self._banner)

        # Create backup card
        top_row = QHBoxLayout()
        top_row.setSpacing(14)

        create_card = make_card()
        cc = QVBoxLayout(create_card)
        cc.setContentsMargins(18, 14, 18, 14)
        cc.setSpacing(8)
        c_title = QLabel("Create Manual Backup")
        c_title.setObjectName("CardTitle")
        cc.addWidget(c_title)
        c_sub = QLabel(
            "Uses SQLite's online backup API and verifies the resulting file with PRAGMA integrity_check and SHA-256."
        )
        c_sub.setWordWrap(True)
        c_sub.setObjectName("CardSubtitle")
        cc.addWidget(c_sub)

        self._notes_input = QLineEdit()
        self._notes_input.setPlaceholderText("Optional backup note (e.g., Before month-end close)")
        cc.addWidget(self._notes_input)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        self._quick_backup_btn = QPushButton("Backup Now (Default Folder)")
        self._quick_backup_btn.setProperty("variant", "primary")
        self._quick_backup_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._quick_backup_btn.clicked.connect(self._on_quick_backup)
        btn_row.addWidget(self._quick_backup_btn)

        self._save_as_btn = QPushButton("Save Backup As...")
        self._save_as_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._save_as_btn.clicked.connect(self._on_save_as_backup)
        btn_row.addWidget(self._save_as_btn)
        cc.addLayout(btn_row)
        top_row.addWidget(create_card, 3)

        # Health & Restore card
        health_card = make_card()
        hc = QVBoxLayout(health_card)
        hc.setContentsMargins(18, 14, 18, 14)
        hc.setSpacing(8)
        h_title = QLabel("Database Health & Restore")
        h_title.setObjectName("CardTitle")
        hc.addWidget(h_title)

        self._db_info_lbl = QLabel("Active DB: —")
        self._db_info_lbl.setWordWrap(True)
        self._db_info_lbl.setStyleSheet(f"font-size: 12px; color: {theme.TEXT_SECONDARY};")
        hc.addWidget(self._db_info_lbl)

        self._backup_dir_lbl = QLabel("Backup Folder: —")
        self._backup_dir_lbl.setWordWrap(True)
        self._backup_dir_lbl.setStyleSheet(f"font-size: 12px; color: {theme.TEXT_MUTED};")
        hc.addWidget(self._backup_dir_lbl)

        h_btns = QHBoxLayout()
        h_btns.setSpacing(8)
        check_btn = QPushButton("Check DB Integrity")
        check_btn.clicked.connect(self._on_health_check)
        h_btns.addWidget(check_btn)

        self._restore_file_btn = QPushButton("Restore From File...")
        self._restore_file_btn.setProperty("variant", "danger")
        self._restore_file_btn.clicked.connect(self._on_restore_from_file)
        h_btns.addWidget(self._restore_file_btn)
        hc.addLayout(h_btns)
        top_row.addWidget(health_card, 2)

        root.addLayout(top_row)

        # Automatic Daily Backup Policy card
        auto_card = make_card()
        al = QHBoxLayout(auto_card)
        al.setContentsMargins(16, 10, 16, 10)
        al.setSpacing(12)
        self._auto_cb = QCheckBox("Automatic daily backup on sign-in")
        self._auto_cb.setChecked(True)
        self._auto_keep = QSpinBox()
        self._auto_keep.setRange(1, 365)
        self._auto_keep.setValue(14)
        self._auto_keep.setSuffix(" files")
        self._auto_last_lbl = QLabel("Last auto-backup: Never")
        self._auto_last_lbl.setStyleSheet(f"font-size: 12px; color: {theme.TEXT_MUTED};")
        self._auto_save_btn = QPushButton("Save Policy")
        self._auto_save_btn.clicked.connect(self._on_save_auto_policy)
        self._auto_run_btn = QPushButton("Run Auto-Backup Now")
        self._auto_run_btn.clicked.connect(self._on_run_auto_now)
        al.addWidget(self._auto_cb)
        al.addWidget(QLabel("Keep latest"))
        al.addWidget(self._auto_keep)
        al.addWidget(self._auto_last_lbl, 1)
        al.addWidget(self._auto_save_btn)
        al.addWidget(self._auto_run_btn)
        root.addWidget(auto_card)

        # History table card
        hist_card = make_card()
        hl = QVBoxLayout(hist_card)
        hl.setContentsMargins(14, 12, 14, 12)
        hl.setSpacing(10)

        h_hdr = QHBoxLayout()
        ht = QLabel("Available Backups")
        ht.setObjectName("CardTitle")
        h_hdr.addWidget(ht)
        h_hdr.addStretch()
        refresh_btn = QPushButton("Refresh List")
        refresh_btn.clicked.connect(self.refresh)
        h_hdr.addWidget(refresh_btn)
        hl.addLayout(h_hdr)

        self._table = QTableWidget(0, 6)
        self._table.setHorizontalHeaderLabels(
            ["File Name", "Type", "Size", "Created", "Integrity", "Notes / SHA-256"]
        )
        self._table.setAlternatingRowColors(True)
        self._table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self._table.verticalHeader().setVisible(False)
        self._table.itemSelectionChanged.connect(self._update_buttons)
        hdr = self._table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(5, QHeaderView.ResizeMode.Stretch)
        hl.addWidget(self._table, 1)

        bottom = QHBoxLayout()
        self._count_lbl = QLabel("0 backup files")
        self._count_lbl.setStyleSheet(f"font-size: 12px; color: {theme.TEXT_MUTED};")
        bottom.addWidget(self._count_lbl)
        bottom.addStretch()

        self._verify_btn = QPushButton("Verify Selected")
        self._verify_btn.clicked.connect(self._on_verify_selected)
        self._restore_sel_btn = QPushButton("Restore Selected")
        self._restore_sel_btn.setProperty("variant", "danger")
        self._restore_sel_btn.clicked.connect(self._on_restore_selected)
        bottom.addWidget(self._verify_btn)
        bottom.addWidget(self._restore_sel_btn)
        hl.addLayout(bottom)

        root.addWidget(hist_card, 1)

    def _selected_backup(self) -> BackupInfo | None:
        row = self._table.currentRow()
        if 0 <= row < len(self._backups):
            return self._backups[row]
        return None

    def refresh(self) -> None:
        self._banner.clear()
        session = self._ctx.auth.current_session
        if session is None:
            return
        can_backup = session.has_permission(Permission.BACKUP_CREATE)
        can_restore = session.has_permission(Permission.BACKUP_RESTORE)
        self._quick_backup_btn.setEnabled(can_backup)
        self._save_as_btn.setEnabled(can_backup)
        self._restore_file_btn.setEnabled(can_restore)

        self._db_info_lbl.setText(
            f"Active DB: {self._ctx.paths.db_path} ({_fmt_size(self._ctx.db.file_size_bytes())})"
        )
        self._backup_dir_lbl.setText(f"Backup Folder: {self._ctx.paths.backup_dir}")

        enabled, keep_count, last_auto = self._ctx.backups.get_auto_backup_settings(session)
        self._auto_cb.setChecked(enabled)
        self._auto_keep.setValue(keep_count)
        self._auto_cb.setEnabled(can_backup)
        self._auto_keep.setEnabled(can_backup)
        self._auto_save_btn.setEnabled(can_backup)
        self._auto_run_btn.setEnabled(can_backup)
        self._auto_last_lbl.setText(f"Last auto-backup: {last_auto or 'Never'}")

        try:
            self._backups = self._ctx.backups.list_backups(session)
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            self._backups = []

        self._table.setRowCount(0)
        for row_idx, b in enumerate(self._backups):
            self._table.insertRow(row_idx)
            self._table.setItem(row_idx, 0, QTableWidgetItem(b.file_name))
            self._table.setItem(row_idx, 1, QTableWidgetItem(b.backup_type))
            self._table.setItem(row_idx, 2, QTableWidgetItem(_fmt_size(b.size_bytes)))
            self._table.setItem(row_idx, 3, QTableWidgetItem(format_display_timestamp(b.created_at)))
            status_item = QTableWidgetItem(b.integrity_status.upper())
            status_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            if b.integrity_status == "ok":
                status_item.setForeground(Qt.GlobalColor.darkGreen)
            self._table.setItem(row_idx, 4, status_item)
            short_sha = b.sha256[:12] + "…" if len(b.sha256) > 12 else b.sha256
            meta = f"{b.notes}  [{short_sha}]" if b.notes else f"SHA-256: {short_sha}"
            self._table.setItem(row_idx, 5, QTableWidgetItem(meta))

        self._count_lbl.setText(f"{len(self._backups)} backup file(s)")
        self._update_buttons()

    def _update_buttons(self) -> None:
        session = self._ctx.auth.current_session
        can_restore = session is not None and session.has_permission(Permission.BACKUP_RESTORE)
        has_sel = self._selected_backup() is not None
        self._verify_btn.setEnabled(has_sel)
        self._restore_sel_btn.setEnabled(can_restore and has_sel)

    def _on_quick_backup(self) -> None:
        session = self._ctx.auth.current_session
        if session is None:
            return
        try:
            info = self._ctx.backups.create_backup(session, notes=self._notes_input.text())
            self._notes_input.clear()
            self.refresh()
            self._banner.set_message(
                f"Backup created and verified: {info.file_name} ({_fmt_size(info.size_bytes)}).",
                "success",
            )
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")

    def _on_save_as_backup(self) -> None:
        session = self._ctx.auth.current_session
        if session is None:
            return
        default_name = f"payroll_pro_backup_{datetime.now().strftime('%Y%m%d_%H%M%S')}.db"
        default_target = str(self._ctx.paths.backup_dir / default_name)
        chosen, _ = QFileDialog.getSaveFileName(
            self,
            "Save Database Backup",
            default_target,
            "SQLite Database (*.db);;All Files (*)",
        )
        if not chosen:
            return
        try:
            info = self._ctx.backups.create_backup(
                session,
                destination_path=chosen,
                notes=self._notes_input.text(),
            )
            self._notes_input.clear()
            self.refresh()
            self._banner.set_message(
                f"Backup saved and verified at: {info.file_path}",
                "success",
            )
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")

    def _on_health_check(self) -> None:
        session = self._ctx.auth.current_session
        if session is None:
            return
        ok, msg = self._ctx.backups.run_health_check(session)
        if ok:
            self._banner.set_message("Active database passed SQLite integrity_check (ok).", "success")
        else:
            self._banner.set_message(f"Database integrity issue detected: {msg}", "danger")

    def _on_verify_selected(self) -> None:
        b = self._selected_backup()
        if b is None:
            return
        ok, msg = self._ctx.backups.verify_sqlite_file(b.file_path)
        if ok:
            self._banner.set_message(f"Backup '{b.file_name}' passed integrity and schema checks.", "success")
        else:
            self._banner.set_message(f"Backup '{b.file_name}' failed validation: {msg}", "danger")

    def _confirm_and_restore(self, source_path: str, label: str) -> None:
        session = self._ctx.auth.current_session
        if session is None:
            return
        reply = QMessageBox.warning(
            self,
            "Confirm Database Restore",
            f"You are about to replace the active payroll_pro.db with:\n\n{label}\n\n"
            "An automatic pre-restore safety backup will be created first. "
            "After restoring, you will be signed out and asked to sign in again.\n\n"
            "Do you want to continue?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        try:
            safety = self._ctx.backups.restore_backup(session, source_path)
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        self._on_restored(
            f"Database restored from '{label}'. A safety backup was saved as '{safety.file_name}'. "
            "Please sign in again."
        )

    def _on_restore_selected(self) -> None:
        b = self._selected_backup()
        if b is None:
            return
        self._confirm_and_restore(b.file_path, b.file_name)

    def _on_save_auto_policy(self) -> None:
        session = self._ctx.auth.current_session
        if session is None:
            return
        try:
            enabled, keep = self._ctx.backups.update_auto_backup_settings(
                session, enabled=self._auto_cb.isChecked(), keep_count=self._auto_keep.value()
            )
            self._banner.set_message(
                f"Auto-backup policy saved ({'enabled' if enabled else 'disabled'}, keeping latest {keep} auto backup(s)).",
                "success",
            )
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")

    def _on_run_auto_now(self) -> None:
        session = self._ctx.auth.current_session
        if session is None:
            return
        try:
            info = self._ctx.backups.run_auto_backup_if_due(session, force=True)
            self.refresh()
            if info:
                self._banner.set_message(
                    f"Auto-backup completed and verified: {info.file_name} ({_fmt_size(info.size_bytes)}).",
                    "success",
                )
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")

    def _on_restore_from_file(self) -> None:
        chosen, _ = QFileDialog.getOpenFileName(
            self,
            "Select Backup File to Restore",
            str(self._ctx.paths.backup_dir),
            "SQLite Database (*.db);;All Files (*)",
        )
        if not chosen:
            return
        self._confirm_and_restore(chosen, chosen)
