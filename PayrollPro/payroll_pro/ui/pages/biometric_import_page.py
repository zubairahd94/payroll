"""Phase 4 Biometric Attendance Import page (CSV / Excel, eSSL-ready adapter interface)."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from payroll_pro.exceptions import PayrollProError
from payroll_pro.models import ImportPreview
from payroll_pro.security.permissions import Permission
from payroll_pro.services.container import AppContext
from payroll_pro.time_utils import format_display_timestamp
from payroll_pro.ui import theme
from payroll_pro.ui.widgets import InfoBanner, PageHeader, make_badge, make_card


class BiometricImportPage(QWidget):
    """Import eSSL-compatible CSV/Excel biometric logs with preview, validation, and error export."""

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self._preview: ImportPreview | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        root.addWidget(
            PageHeader(
                "Biometric Attendance Import",
                "Import CSV or Excel (.xlsx) punch logs with column mapping, duplicate/missing punch detection, and error export.",
            )
        )

        self._banner = InfoBanner()
        root.addWidget(self._banner)

        note = QLabel(
            "Note: Direct LAN integration with eSSL biometric hardware is NOT enabled in Phase 4. "
            "Export punch logs as CSV or Excel (.xlsx) from your device software and import them below. "
            "An abstract adapter contract is ready for future verified LAN integration."
        )
        note.setWordWrap(True)
        note.setStyleSheet(
            f"background: {theme.PRIMARY_SOFT}; color: {theme.PRIMARY_PRESSED}; border: 1px solid {theme.PRIMARY_BORDER};"
            "border-radius: 7px; padding: 8px 12px; font-size: 12px;"
        )
        root.addWidget(note)

        self._tabs = QTabWidget()
        root.addWidget(self._tabs, 1)

        # Tab 1: Import workflow
        imp = QWidget()
        il = QVBoxLayout(imp)
        il.setContentsMargins(0, 8, 0, 0)
        il.setSpacing(10)

        cfg = make_card()
        cl = QGridLayout(cfg)
        cl.setContentsMargins(16, 12, 16, 12)
        cl.setSpacing(8)

        self._path_edit = QLineEdit()
        self._path_edit.setPlaceholderText("Select a .csv or .xlsx biometric punch log...")
        self._browse_btn = QPushButton("Browse File")
        self._browse_btn.clicked.connect(self._on_browse)
        cl.addWidget(QLabel("File"), 0, 0)
        cl.addWidget(self._path_edit, 0, 1, 1, 3)
        cl.addWidget(self._browse_btn, 0, 4)

        self._emp_col = QComboBox()
        self._dt_col = QComboBox()
        self._date_col = QComboBox()
        self._time_col = QComboBox()
        self._dev_col = QComboBox()
        self._shift_combo = QComboBox()
        self._shift_combo.setMinimumWidth(220)

        cl.addWidget(QLabel("Employee ID Col *"), 1, 0)
        cl.addWidget(self._emp_col, 1, 1)
        cl.addWidget(QLabel("DateTime Col"), 1, 2)
        cl.addWidget(self._dt_col, 1, 3)
        cl.addWidget(QLabel("Device ID Col"), 1, 4)
        cl.addWidget(self._dev_col, 1, 5)

        cl.addWidget(QLabel("Date Col (split)"), 2, 0)
        cl.addWidget(self._date_col, 2, 1)
        cl.addWidget(QLabel("Time Col (split)"), 2, 2)
        cl.addWidget(self._time_col, 2, 3)
        cl.addWidget(QLabel("Fallback Shift *"), 2, 4)
        cl.addWidget(self._shift_combo, 2, 5)

        btn_row = QHBoxLayout()
        self._preview_btn = QPushButton("Validate && Preview")
        self._preview_btn.setProperty("variant", "primary")
        self._preview_btn.clicked.connect(self._on_preview)
        self._err_export_btn = QPushButton("Export Error Report")
        self._err_export_btn.setEnabled(False)
        self._err_export_btn.clicked.connect(self._on_export_errors)
        self._commit_btn = QPushButton("Commit Import")
        self._commit_btn.setEnabled(False)
        self._commit_btn.clicked.connect(self._on_commit)
        btn_row.addWidget(self._preview_btn)
        btn_row.addWidget(self._err_export_btn)
        btn_row.addWidget(self._commit_btn)
        btn_row.addStretch()
        cl.addLayout(btn_row, 3, 0, 1, 6)
        il.addWidget(cfg)

        self._stats_row = QHBoxLayout()
        self._stats_row.setSpacing(8)
        il.addLayout(self._stats_row)

        sub_tabs = QTabWidget()
        self._daily_table = QTableWidget(0, 7)
        self._daily_table.setHorizontalHeaderLabels(
            ["Date", "Emp ID", "Employee", "Shift", "First In", "Last Out", "Flags"]
        )
        self._daily_table.setAlternatingRowColors(True)
        self._daily_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._daily_table.verticalHeader().setVisible(False)
        self._daily_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        sub_tabs.addTab(self._daily_table, "Daily Attendance Preview")

        self._issue_table = QTableWidget(0, 5)
        self._issue_table.setHorizontalHeaderLabels(["Row", "Emp ID", "Type", "Raw Value", "Message"])
        self._issue_table.setAlternatingRowColors(True)
        self._issue_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._issue_table.verticalHeader().setVisible(False)
        self._issue_table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        sub_tabs.addTab(self._issue_table, "Errors, Duplicates && Missing Punches")
        il.addWidget(sub_tabs, 1)
        self._tabs.addTab(imp, "Import Logs")

        # Tab 2: Batch history
        hist_card = make_card()
        hl = QVBoxLayout(hist_card)
        hl.setContentsMargins(14, 12, 14, 12)
        self._batch_table = QTableWidget(0, 9)
        self._batch_table.setHorizontalHeaderLabels(
            ["Batch Code", "File", "Type", "Rows", "Valid", "Dup", "Missing Days", "Errors", "Imported At"]
        )
        self._batch_table.setAlternatingRowColors(True)
        self._batch_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._batch_table.verticalHeader().setVisible(False)
        self._batch_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        hl.addWidget(self._batch_table, 1)
        self._tabs.addTab(hist_card, "Import History")

    def refresh(self) -> None:
        self._banner.clear()
        session = self._ctx.auth.current_session
        if session is None:
            return
        can_manage = session.has_permission(Permission.ATTENDANCE_MANAGE)
        self._browse_btn.setEnabled(can_manage)
        self._preview_btn.setEnabled(can_manage)
        self._commit_btn.setEnabled(can_manage and self._preview is not None and bool(self._preview.valid_punches))
        self._err_export_btn.setEnabled(can_manage and self._preview is not None and bool(self._preview.issues))

        try:
            shifts = self._ctx.attendance.list_shifts(session, active_only=True)
            batches = self._ctx.biometric_import.list_batches(session)
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return

        cur_s = self._shift_combo.currentData()
        self._shift_combo.clear()
        for s in shifts:
            self._shift_combo.addItem(f"{s.shift_code} — {s.name}", s.id)
        if cur_s is not None:
            idx = self._shift_combo.findData(cur_s)
            if idx >= 0:
                self._shift_combo.setCurrentIndex(idx)

        self._batch_table.setRowCount(len(batches))
        for i, b in enumerate(batches):
            self._batch_table.setItem(i, 0, QTableWidgetItem(b.batch_code))
            self._batch_table.setItem(i, 1, QTableWidgetItem(b.file_name))
            self._batch_table.setItem(i, 2, QTableWidgetItem(b.file_type))
            self._batch_table.setItem(i, 3, QTableWidgetItem(str(b.total_rows)))
            self._batch_table.setItem(i, 4, QTableWidgetItem(str(b.valid_punches)))
            self._batch_table.setItem(i, 5, QTableWidgetItem(str(b.duplicate_punches)))
            self._batch_table.setItem(i, 6, QTableWidgetItem(str(b.missing_punch_days)))
            self._batch_table.setItem(i, 7, QTableWidgetItem(str(b.error_count)))
            self._batch_table.setItem(i, 8, QTableWidgetItem(format_display_timestamp(b.created_at)))

    def _on_browse(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Select Biometric Attendance Log", "", "CSV / Excel Files (*.csv *.xlsx *.xlsm)"
        )
        if not path:
            return
        self._path_edit.setText(path)
        self._load_headers(path)

    def _load_headers(self, path: str) -> None:
        try:
            headers = self._ctx.biometric_import.read_headers(self._ctx.auth.current_session, path)
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        for cb, optional in (
            (self._emp_col, False),
            (self._dt_col, True),
            (self._date_col, True),
            (self._time_col, True),
            (self._dev_col, True),
        ):
            cb.clear()
            if optional:
                cb.addItem("(None)", "")
            for h in headers:
                cb.addItem(h, h)
        # Auto-select common column names
        for h in headers:
            low = h.lower()
            if any(k in low for k in ("emp", "code", "id")) and self._emp_col.currentText() in ("", headers[0]):
                if "device" not in low:
                    self._emp_col.setCurrentText(h)
            if "datetime" in low or "timestamp" in low or "punch_time" in low:
                self._dt_col.setCurrentText(h)
            elif low == "date" or "punch_date" in low:
                self._date_col.setCurrentText(h)
            elif low == "time":
                self._time_col.setCurrentText(h)
            elif "device" in low or "machine" in low:
                self._dev_col.setCurrentText(h)

    def _on_preview(self) -> None:
        self._banner.clear()
        path = self._path_edit.text().strip()
        if not path:
            self._banner.set_message("Please select a CSV or Excel file first.", "warning")
            return
        shift_id = self._shift_combo.currentData()
        try:
            preview = self._ctx.biometric_import.preview_import(
                self._ctx.auth.current_session,
                path,
                emp_col=str(self._emp_col.currentData() or ""),
                datetime_col=str(self._dt_col.currentData() or ""),
                date_col=str(self._date_col.currentData() or ""),
                time_col=str(self._time_col.currentData() or ""),
                device_col=str(self._dev_col.currentData() or ""),
                default_shift_id=int(shift_id) if shift_id is not None else None,
            )
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        self._preview = preview
        self._render_preview(preview)

    def _render_preview(self, preview: ImportPreview) -> None:
        while self._stats_row.count():
            item = self._stats_row.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        err_cnt = sum(1 for i in preview.issues if i.issue_type == "ERROR")
        self._stats_row.addWidget(make_badge(f"Rows: {preview.total_rows}", "neutral"))
        self._stats_row.addWidget(make_badge(f"Valid Punches: {len(preview.valid_punches)}", "success"))
        self._stats_row.addWidget(make_badge(f"Duplicates: {preview.duplicate_count}", "warning"))
        self._stats_row.addWidget(make_badge(f"Missing Punch Days: {preview.missing_punch_days}", "warning"))
        self._stats_row.addWidget(make_badge(f"Errors: {err_cnt}", "danger" if err_cnt else "neutral"))
        self._stats_row.addStretch()

        self._daily_table.setRowCount(len(preview.daily_summaries))
        for i, d in enumerate(preview.daily_summaries):
            self._daily_table.setItem(i, 0, QTableWidgetItem(str(d["date"])))
            self._daily_table.setItem(i, 1, QTableWidgetItem(str(d["emp_code"])))
            self._daily_table.setItem(i, 2, QTableWidgetItem(str(d["employee_name"])))
            self._daily_table.setItem(i, 3, QTableWidgetItem(str(d["shift_code"])))
            self._daily_table.setItem(i, 4, QTableWidgetItem(str(d["in_time"] or "MISSING")))
            self._daily_table.setItem(i, 5, QTableWidgetItem(str(d["out_time"] or "MISSING")))
            flag_it = QTableWidgetItem("Missing Punch" if d["is_missing_punch"] else f"{d['punch_count']} punch(es)")
            if d["is_missing_punch"]:
                flag_it.setForeground(Qt.GlobalColor.red)
            self._daily_table.setItem(i, 6, flag_it)

        self._issue_table.setRowCount(len(preview.issues))
        for i, iss in enumerate(preview.issues):
            self._issue_table.setItem(i, 0, QTableWidgetItem(str(iss.row_number or "—")))
            self._issue_table.setItem(i, 1, QTableWidgetItem(iss.emp_code or "—"))
            self._issue_table.setItem(i, 2, QTableWidgetItem(iss.issue_type))
            self._issue_table.setItem(i, 3, QTableWidgetItem(iss.raw_value))
            self._issue_table.setItem(i, 4, QTableWidgetItem(iss.message))

        self._commit_btn.setEnabled(bool(preview.valid_punches))
        self._err_export_btn.setEnabled(bool(preview.issues))

    def _on_export_errors(self) -> None:
        if self._preview is None or not self._preview.issues:
            return
        dest, _ = QFileDialog.getSaveFileName(
            self, "Save Import Error Report", "import_issues.xlsx", "Excel (*.xlsx);;CSV (*.csv)"
        )
        if not dest:
            return
        try:
            saved = self._ctx.biometric_import.export_error_report(
                self._ctx.auth.current_session, self._preview, Path(dest)
            )
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        self._banner.set_message(f"Error report saved to {saved}", "success")

    def _on_commit(self) -> None:
        if self._preview is None:
            return
        shift_id = self._shift_combo.currentData()
        if shift_id is None:
            self._banner.set_message("Create and select a fallback shift before importing.", "warning")
            return
        try:
            batch, created, updated = self._ctx.biometric_import.commit_import(
                self._ctx.auth.current_session, self._preview, default_shift_id=int(shift_id)
            )
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        self._preview = None
        self._commit_btn.setEnabled(False)
        self._err_export_btn.setEnabled(False)
        self.refresh()
        self._banner.set_message(
            f"Import {batch.batch_code} committed: {created} attendance created, {updated} updated.", "success"
        )
