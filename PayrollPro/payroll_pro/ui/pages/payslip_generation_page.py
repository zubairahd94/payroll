"""Phase 6 Individual Payslip Generation & Preview page (Finalized/Paid payroll only)."""

from __future__ import annotations

from datetime import date

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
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
from payroll_pro.models import PayrollRecord, PayrollRun
from payroll_pro.money import format_inr
from payroll_pro.security.permissions import Permission
from payroll_pro.services.container import AppContext
from payroll_pro.ui.dialogs.payslip_dialogs import PayslipPreviewDialog
from payroll_pro.ui.widgets import InfoBanner, PageHeader, make_card


class PayslipGenerationPage(QWidget):
    """Preview, print, and generate individual A4 payslip PDFs from Finalized/Paid payroll."""

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self._items: list[tuple[PayrollRecord, PayrollRun]] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(12)

        root.addWidget(
            PageHeader(
                "Payslip Generation",
                "Generate, preview, and print professional payslip PDFs strictly from Finalized or Paid payroll runs.",
            )
        )

        self._banner = InfoBanner()
        root.addWidget(self._banner)

        flt = make_card()
        fl = QHBoxLayout(flt)
        fl.setContentsMargins(14, 10, 14, 10)
        fl.setSpacing(8)
        self._month = QComboBox()
        self._month.addItem("All Months", None)
        for m in range(1, 13):
            self._month.addItem(date(2000, m, 1).strftime("%B"), m)
        self._year = QSpinBox()
        self._year.setRange(2000, 2100)
        self._year.setValue(date.today().year)
        self._dept = QComboBox()
        self._dept.addItem("All Departments", None)
        self._search = QLineEdit()
        self._search.setPlaceholderText("Search Emp ID or name...")
        self._search.returnPressed.connect(self._load_rows)
        go_btn = QPushButton("Apply")
        go_btn.clicked.connect(self._load_rows)
        fl.addWidget(QLabel("Month"))
        fl.addWidget(self._month)
        fl.addWidget(QLabel("Year"))
        fl.addWidget(self._year)
        fl.addWidget(self._dept, 1)
        fl.addWidget(self._search, 1)
        fl.addWidget(go_btn)
        root.addWidget(flt)

        card = make_card()
        cl = QVBoxLayout(card)
        cl.setContentsMargins(14, 10, 14, 10)
        cl.setSpacing(8)

        bar = QHBoxLayout()
        self._preview_btn = QPushButton("Preview && Print")
        self._preview_btn.clicked.connect(self._on_preview)
        self._gen_btn = QPushButton("Generate PDF (Archive)")
        self._gen_btn.setProperty("variant", "primary")
        self._gen_btn.clicked.connect(self._on_generate)
        self._gen_to_btn = QPushButton("Generate to Folder...")
        self._gen_to_btn.clicked.connect(self._on_generate_custom)
        bar.addWidget(self._preview_btn)
        bar.addWidget(self._gen_btn)
        bar.addWidget(self._gen_to_btn)
        bar.addStretch()
        cl.addLayout(bar)

        self._table = QTableWidget(0, 9)
        self._table.setHorizontalHeaderLabels([
            "Period", "Run Code", "Emp ID", "Employee", "Department", "Gross", "Deductions", "Net Salary", "Run Status",
        ])
        self._table.setAlternatingRowColors(True)
        self._table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._table.verticalHeader().setVisible(False)
        self._table.doubleClicked.connect(self._on_preview)
        th = self._table.horizontalHeader()
        for c in (0, 1, 2, 4, 5, 6, 7, 8):
            th.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        th.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        cl.addWidget(self._table, 1)
        root.addWidget(card, 1)

    def refresh(self) -> None:
        self._banner.clear()
        session = self._ctx.auth.current_session
        if session is None:
            return
        can_gen = session.has_permission(Permission.PAYSLIP_GENERATE)
        self._gen_btn.setEnabled(can_gen)
        self._gen_to_btn.setEnabled(can_gen)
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
        m = self._month.currentData()
        d = self._dept.currentData()
        try:
            self._items = self._ctx.payslips.list_eligible_records(
                session,
                year=self._year.value(),
                month=int(m) if m is not None else None,
                department_id=int(d) if d is not None else None,
                search=self._search.text(),
            )
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        self._table.setRowCount(len(self._items))
        for i, (rec, run) in enumerate(self._items):
            self._table.setItem(i, 0, QTableWidgetItem(f"{rec.period_year}-{rec.period_month:02d}"))
            self._table.setItem(i, 1, QTableWidgetItem(run.run_code))
            self._table.setItem(i, 2, QTableWidgetItem(rec.emp_code))
            self._table.setItem(i, 3, QTableWidgetItem(rec.employee_name))
            self._table.setItem(i, 4, QTableWidgetItem(rec.department_name))
            for col, amt in ((5, rec.gross_earnings_paise), (6, rec.total_deductions_paise), (7, rec.net_salary_paise)):
                it = QTableWidgetItem(format_inr(amt))
                it.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self._table.setItem(i, col, it)
            st = QTableWidgetItem(run.status)
            st.setForeground(Qt.GlobalColor.darkGreen)
            self._table.setItem(i, 8, st)

    def _selected(self) -> tuple[PayrollRecord, PayrollRun] | None:
        row = self._table.currentRow()
        return self._items[row] if 0 <= row < len(self._items) else None

    def _on_preview(self) -> None:
        item = self._selected()
        if not item:
            self._banner.set_message("Select a finalized payroll row to preview.", "warning")
            return
        rec, _run = item
        try:
            html_out = self._ctx.payslips.preview_html(self._ctx.auth.current_session, rec.id)
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        PayslipPreviewDialog(f"Payslip Preview — {rec.emp_code}", html_out, parent=self).exec()

    def _on_generate(self) -> None:
        item = self._selected()
        if not item:
            self._banner.set_message("Select a finalized payroll row first.", "warning")
            return
        rec, _run = item
        try:
            ps = self._ctx.payslips.generate_single(self._ctx.auth.current_session, rec.id)
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        self._banner.set_message(f"Generated {ps.payslip_code} (v{ps.version}) at {ps.file_path}", "success")

    def _on_generate_custom(self) -> None:
        item = self._selected()
        if not item:
            self._banner.set_message("Select a finalized payroll row first.", "warning")
            return
        folder = QFileDialog.getExistingDirectory(self, "Select Output Folder for Payslip PDF")
        if not folder:
            return
        rec, _run = item
        try:
            ps = self._ctx.payslips.generate_single(self._ctx.auth.current_session, rec.id, output_dir=folder)
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        self._banner.set_message(f"Saved {ps.payslip_code} (v{ps.version}) to {ps.file_path}", "success")
