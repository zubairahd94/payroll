"""Phase 3 Salary & Advance Reports page (9 reports, Excel, PDF, and Print)."""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtGui import QPageLayout, QPageSize, QTextDocument
from PySide6.QtPrintSupport import QPrintDialog, QPrinter
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from payroll_pro.exceptions import PayrollProError
from payroll_pro.models import EmployeeFilter, TabularReportData
from payroll_pro.security.permissions import Permission
from payroll_pro.services.container import AppContext
from payroll_pro.services.report_service_phase3 import PHASE3_REPORT_DEFINITIONS, Phase3ReportKey
from payroll_pro.ui import theme
from payroll_pro.ui.widgets import InfoBanner, PageHeader, make_badge, make_card


class Phase3ReportsPage(QWidget):
    """Generates, previews, exports (Excel/PDF), and prints all 9 Salary & Advance reports."""

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self._current_report: TabularReportData | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        root.addWidget(
            PageHeader(
                "Salary & Advance Reports",
                "4 Salary Reports & 5 Advance Reports with live preview, Excel (.xlsx), PDF (.pdf), and Print.",
            )
        )

        self._banner = InfoBanner()
        root.addWidget(self._banner)

        ctrl = make_card()
        cl = QHBoxLayout(ctrl)
        cl.setContentsMargins(14, 12, 14, 12)
        cl.setSpacing(8)

        self._report_combo = QComboBox()
        for key, label, grp in PHASE3_REPORT_DEFINITIONS:
            self._report_combo.addItem(f"[{grp}]  {label}", key)
        self._report_combo.currentIndexChanged.connect(self._generate)
        cl.addWidget(self._report_combo, 2)

        self._dept_combo = QComboBox()
        self._dept_combo.addItem("All Departments", None)
        self._dept_combo.currentIndexChanged.connect(self._generate)
        cl.addWidget(self._dept_combo, 1)

        self._emp_combo = QComboBox()
        self._emp_combo.addItem("All Employees", None)
        self._emp_combo.currentIndexChanged.connect(self._generate)
        cl.addWidget(self._emp_combo, 1)

        ref_btn = QPushButton("Refresh")
        ref_btn.clicked.connect(self._generate)
        cl.addWidget(ref_btn)

        self._excel_btn = QPushButton("Export Excel (.xlsx)")
        self._excel_btn.setProperty("variant", "primary")
        self._excel_btn.clicked.connect(self._on_excel)
        cl.addWidget(self._excel_btn)

        self._pdf_btn = QPushButton("Export PDF (.pdf)")
        self._pdf_btn.clicked.connect(self._on_pdf)
        cl.addWidget(self._pdf_btn)

        self._print_btn = QPushButton("Print")
        self._print_btn.clicked.connect(self._on_print)
        cl.addWidget(self._print_btn)
        root.addWidget(ctrl)

        self._summary_row = QHBoxLayout()
        self._summary_row.setSpacing(8)
        root.addLayout(self._summary_row)

        table_card = make_card()
        tc = QVBoxLayout(table_card)
        tc.setContentsMargins(14, 12, 14, 12)
        tc.setSpacing(8)
        self._title_lbl = QLabel("Report Preview")
        self._title_lbl.setStyleSheet(f"font-size: 13px; font-weight: 700; color: {theme.TEXT_PRIMARY};")
        tc.addWidget(self._title_lbl)

        self._table = QTableWidget(0, 0)
        self._table.setAlternatingRowColors(True)
        self._table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._table.verticalHeader().setVisible(False)
        tc.addWidget(self._table, 1)
        root.addWidget(table_card, 1)

    def refresh(self) -> None:
        self._banner.clear()
        session = self._ctx.auth.current_session
        if session is None:
            return
        can_export = session.has_permission(Permission.REPORTS_EXPORT)
        self._excel_btn.setEnabled(can_export)
        self._pdf_btn.setEnabled(can_export)

        try:
            depts = self._ctx.masters.list_departments(session)
            emps, _ = self._ctx.employees.query_employees(session, EmployeeFilter(limit=10000))
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return

        cur_d = self._dept_combo.currentData()
        self._dept_combo.blockSignals(True)
        self._dept_combo.clear()
        self._dept_combo.addItem("All Departments", None)
        for d in depts:
            self._dept_combo.addItem(d.name, d.id)
        self._dept_combo.setCurrentIndex(max(0, self._dept_combo.findData(cur_d)))
        self._dept_combo.blockSignals(False)

        cur_e = self._emp_combo.currentData()
        self._emp_combo.blockSignals(True)
        self._emp_combo.clear()
        self._emp_combo.addItem("All Employees", None)
        for e in emps:
            self._emp_combo.addItem(f"{e.emp_code} — {e.full_name}", e.id)
        self._emp_combo.setCurrentIndex(max(0, self._emp_combo.findData(cur_e)))
        self._emp_combo.blockSignals(False)

        self._generate()

    def _generate(self) -> None:
        session = self._ctx.auth.current_session
        if session is None:
            return
        key = str(self._report_combo.currentData() or Phase3ReportKey.SALARY_STRUCTURE)
        dept = self._dept_combo.currentData()
        emp = self._emp_combo.currentData()
        try:
            report = self._ctx.phase3_reports.build_report(
                session,
                key,
                department_id=int(dept) if dept is not None else None,
                employee_id=int(emp) if emp is not None else None,
            )
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return

        self._current_report = report
        self._title_lbl.setText(f"{report.title}  ({len(report.rows)} row(s))")

        while self._summary_row.count():
            item = self._summary_row.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        for k, v in report.summary_pairs:
            self._summary_row.addWidget(make_badge(f"{k}: {v}", "info"))
        self._summary_row.addStretch()

        self._table.clear()
        self._table.setColumnCount(len(report.headers))
        self._table.setHorizontalHeaderLabels(report.headers)
        self._table.setRowCount(0)
        for r_i, row_vals in enumerate(report.rows):
            self._table.insertRow(r_i)
            for c_i, val in enumerate(row_vals):
                it = QTableWidgetItem(val)
                if c_i in report.numeric_cols:
                    it.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self._table.setItem(r_i, c_i, it)

        hdr = self._table.horizontalHeader()
        for c_i in range(len(report.headers)):
            hdr.setSectionResizeMode(
                c_i, QHeaderView.ResizeMode.Stretch if c_i == 1 else QHeaderView.ResizeMode.ResizeToContents
            )

    def _on_excel(self) -> None:
        session = self._ctx.auth.current_session
        if session is None or self._current_report is None:
            return
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        chosen, _ = QFileDialog.getSaveFileName(
            self, "Export Report to Excel", f"{self._current_report.report_key}_{stamp}.xlsx",
            "Excel Workbook (*.xlsx);;All Files (*)",
        )
        if not chosen:
            return
        try:
            saved = self._ctx.phase3_reports.export_excel(session, self._current_report, chosen)
            self._banner.set_message(f"Excel exported to: {saved}", "success")
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")

    def _on_pdf(self) -> None:
        session = self._ctx.auth.current_session
        if session is None or self._current_report is None:
            return
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        chosen, _ = QFileDialog.getSaveFileName(
            self, "Export Report to PDF", f"{self._current_report.report_key}_{stamp}.pdf",
            "PDF Document (*.pdf);;All Files (*)",
        )
        if not chosen:
            return
        try:
            saved = self._ctx.phase3_reports.export_pdf(session, self._current_report, chosen)
            self._banner.set_message(f"PDF exported to: {saved}", "success")
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")

    def _on_print(self) -> None:
        session = self._ctx.auth.current_session
        if session is None or self._current_report is None:
            return
        try:
            html_doc = self._ctx.phase3_reports.render_printable_html(session, self._current_report)
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        printer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
        printer.setPageOrientation(QPageLayout.Orientation.Landscape)
        dlg = QPrintDialog(printer, self)
        dlg.setWindowTitle(f"Print — {self._current_report.title}")
        if dlg.exec() == QPrintDialog.DialogCode.Accepted:
            doc = QTextDocument()
            doc.setHtml(html_doc)
            doc.print_(printer)
            self._banner.set_message(f"Sent '{self._current_report.title}' to printer.", "success")
