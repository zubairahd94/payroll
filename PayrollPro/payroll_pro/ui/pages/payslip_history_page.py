"""Phase 6 Payslip History & Document Archive page."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from payroll_pro.exceptions import PayrollProError
from payroll_pro.models import PayslipRecord
from payroll_pro.money import format_inr
from payroll_pro.security.permissions import Permission
from payroll_pro.services.container import AppContext
from payroll_pro.time_utils import format_display_timestamp
from payroll_pro.ui.dialogs.payslip_dialogs import PayslipPreviewDialog
from payroll_pro.ui.widgets import InfoBanner, PageHeader, make_badge, make_card


class PayslipHistoryPage(QWidget):
    """Browse archived payslips by FY, period, department, version, and employee with reprint/regenerate."""

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self._items: list[PayslipRecord] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(12)

        root.addWidget(
            PageHeader(
                "Payslip History & Archive",
                "Search historical payslip versions organized by Financial Year / Month / Employee ID, preview, reprint, or regenerate.",
            )
        )

        self._banner = InfoBanner()
        root.addWidget(self._banner)

        flt = make_card()
        fl = QVBoxLayout(flt)
        fl.setContentsMargins(14, 10, 14, 10)
        fl.setSpacing(8)

        r1 = QHBoxLayout()
        self._year = QSpinBox()
        self._year.setRange(0, 2100)
        self._year.setSpecialValueText("All Years")
        self._year.setValue(0)
        self._month = QComboBox()
        self._month.addItem("All Months", None)
        for m in range(1, 13):
            self._month.addItem(date(2000, m, 1).strftime("%B"), m)
        self._fy = QLineEdit()
        self._fy.setPlaceholderText("e.g. FY2026-27")
        self._fy.setMaximumWidth(140)
        self._dept = QComboBox()
        self._dept.addItem("All Departments", None)
        r1.addWidget(QLabel("Year"))
        r1.addWidget(self._year)
        r1.addWidget(QLabel("Month"))
        r1.addWidget(self._month)
        r1.addWidget(QLabel("FY"))
        r1.addWidget(self._fy)
        r1.addWidget(self._dept, 1)
        fl.addLayout(r1)

        r2 = QHBoxLayout()
        self._search = QLineEdit()
        self._search.setPlaceholderText("Search Emp ID, name, or payslip code...")
        self._search.returnPressed.connect(self._load_rows)
        self._latest_only = QCheckBox("Latest versions only")
        go_btn = QPushButton("Apply Filters")
        go_btn.clicked.connect(self._load_rows)
        r2.addWidget(self._search, 1)
        r2.addWidget(self._latest_only)
        r2.addWidget(go_btn)
        fl.addLayout(r2)
        root.addWidget(flt)

        card = make_card()
        cl = QVBoxLayout(card)
        cl.setContentsMargins(14, 10, 14, 10)
        cl.setSpacing(8)

        bar = QHBoxLayout()
        self._preview_btn = QPushButton("Preview && Reprint")
        self._preview_btn.clicked.connect(self._on_preview)
        self._open_btn = QPushButton("Open PDF File")
        self._open_btn.clicked.connect(self._on_open_pdf)
        self._regen_btn = QPushButton("Regenerate New Version")
        self._regen_btn.setProperty("variant", "primary")
        self._regen_btn.clicked.connect(self._on_regenerate)
        self._count_badge = make_badge("Records: 0", "info")
        bar.addWidget(self._preview_btn)
        bar.addWidget(self._open_btn)
        bar.addWidget(self._regen_btn)
        bar.addStretch()
        bar.addWidget(self._count_badge)
        cl.addLayout(bar)

        self._table = QTableWidget(0, 10)
        self._table.setHorizontalHeaderLabels([
            "Payslip Code",
            "Period",
            "FY",
            "Emp ID",
            "Employee",
            "Department",
            "Version",
            "Latest",
            "Net Salary",
            "Generated At",
        ])
        self._table.setAlternatingRowColors(True)
        self._table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._table.verticalHeader().setVisible(False)
        self._table.doubleClicked.connect(self._on_preview)
        th = self._table.horizontalHeader()
        for c in (0, 1, 2, 3, 5, 6, 7, 8, 9):
            th.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        th.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        cl.addWidget(self._table, 1)
        root.addWidget(card, 1)

    def refresh(self) -> None:
        self._banner.clear()
        session = self._ctx.auth.current_session
        if session is None:
            return
        self._regen_btn.setEnabled(session.has_permission(Permission.PAYSLIP_GENERATE))
        try:
            depts = self._ctx.masters.list_departments(session)
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        cur_d = self._dept.currentData()
        self._dept.blockSignals(True)
        self._dept.clear()
        self._dept.addItem("All Departments", None)
        for d in depts:
            self._dept.addItem(d.name, d.id)
        self._dept.setCurrentIndex(max(0, self._dept.findData(cur_d)))
        self._dept.blockSignals(False)
        self._load_rows()

    def _load_rows(self) -> None:
        session = self._ctx.auth.current_session
        if session is None:
            return
        yr = self._year.value()
        m = self._month.currentData()
        d = self._dept.currentData()
        try:
            self._items = self._ctx.payslips.list_history(
                session,
                year=yr if yr > 0 else None,
                month=int(m) if m is not None else None,
                financial_year=self._fy.text(),
                department_id=int(d) if d is not None else None,
                latest_only=self._latest_only.isChecked(),
                search=self._search.text(),
            )
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return

        self._count_badge.setText(f"Records: {len(self._items)}")
        self._table.setRowCount(len(self._items))
        for i, ps in enumerate(self._items):
            self._table.setItem(i, 0, QTableWidgetItem(ps.payslip_code))
            self._table.setItem(i, 1, QTableWidgetItem(f"{ps.period_year}-{ps.period_month:02d}"))
            self._table.setItem(i, 2, QTableWidgetItem(ps.financial_year))
            self._table.setItem(i, 3, QTableWidgetItem(ps.emp_code))
            self._table.setItem(i, 4, QTableWidgetItem(ps.employee_name))
            self._table.setItem(i, 5, QTableWidgetItem(ps.department_name))
            v_item = QTableWidgetItem(f"v{ps.version}")
            v_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self._table.setItem(i, 6, v_item)
            l_item = QTableWidgetItem("Yes" if ps.is_latest else "Superseded")
            l_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            l_item.setForeground(Qt.GlobalColor.darkGreen if ps.is_latest else Qt.GlobalColor.darkGray)
            self._table.setItem(i, 7, l_item)
            n_item = QTableWidgetItem(format_inr(ps.net_salary_paise))
            n_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self._table.setItem(i, 8, n_item)
            ts_item = QTableWidgetItem(format_display_timestamp(ps.generated_at))
            ts_item.setToolTip(ps.file_path)
            self._table.setItem(i, 9, ts_item)

    def _selected(self) -> PayslipRecord | None:
        row = self._table.currentRow()
        return self._items[row] if 0 <= row < len(self._items) else None

    def _on_preview(self) -> None:
        ps = self._selected()
        if not ps:
            self._banner.set_message("Select a payslip record to preview.", "warning")
            return
        if ps.payroll_record_id is None:
            self._banner.set_message(
                f"{ps.payslip_code} (v{ps.version}) is a superseded historical snapshot. Use Open PDF File to view the archived PDF.",
                "info",
            )
            return
        try:
            html_out = self._ctx.payslips.preview_html(self._ctx.auth.current_session, ps.payroll_record_id)
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        PayslipPreviewDialog(
            f"Payslip {ps.payslip_code} (v{ps.version}) — {ps.emp_code}",
            html_out,
            parent=self,
        ).exec()

    def _on_open_pdf(self) -> None:
        ps = self._selected()
        if not ps:
            self._banner.set_message("Select a payslip record first.", "warning")
            return
        p = Path(ps.file_path)
        if not p.is_file():
            self._banner.set_message(
                f"Archived PDF not found on disk: {p}. Use Regenerate New Version to recreate it from finalized payroll.",
                "warning",
            )
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(p.resolve())))

    def _on_regenerate(self) -> None:
        ps = self._selected()
        if not ps:
            self._banner.set_message("Select a payslip record to regenerate.", "warning")
            return
        if ps.payroll_record_id is None:
            self._banner.set_message(
                "This historical snapshot was superseded after payroll reopening. Generate the revised payslip from Payslip Generation.",
                "warning",
            )
            return
        try:
            new_ps = self._ctx.payslips.generate_single(
                self._ctx.auth.current_session,
                ps.payroll_record_id,
                remarks=f"Regenerated from {ps.payslip_code} (v{ps.version})",
            )
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        self._load_rows()
        self._banner.set_message(
            f"Created revised payslip {new_ps.payslip_code} (v{new_ps.version}); prior version {ps.payslip_code} preserved.",
            "success",
        )
