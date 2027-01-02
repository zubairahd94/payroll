"""Phase 2 Employee Reports page with preview, Excel (.xlsx), PDF (.pdf), and Print."""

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
from payroll_pro.models import EmployeeReportData, MasterItem
from payroll_pro.security.permissions import Permission
from payroll_pro.services.container import AppContext
from payroll_pro.services.report_service import REPORT_DEFINITIONS, ReportKey
from payroll_pro.ui import theme
from payroll_pro.ui.widgets import InfoBanner, PageHeader, StatCard, make_card


class EmployeeReportsPage(QWidget):
    """Generates, previews, exports (Excel/PDF), and prints Phase 2 employee reports."""

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self._departments: list[MasterItem] = []
        self._categories: list[MasterItem] = []
        self._current_report: EmployeeReportData | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        root.addWidget(
            PageHeader(
                "Employee Reports & Exports",
                "Generate master, department-wise, category-wise, active, and inactive employee reports.",
            )
        )

        self._banner = InfoBanner()
        root.addWidget(self._banner)

        # Controls card
        controls = make_card()
        cl = QHBoxLayout(controls)
        cl.setContentsMargins(14, 12, 14, 12)
        cl.setSpacing(8)

        self._report_combo = QComboBox()
        for key, label in REPORT_DEFINITIONS:
            self._report_combo.addItem(label, key)
        self._report_combo.currentIndexChanged.connect(self._generate_preview)
        cl.addWidget(self._report_combo, 2)

        self._dept_combo = QComboBox()
        self._dept_combo.addItem("All Departments", None)
        self._dept_combo.currentIndexChanged.connect(self._generate_preview)
        cl.addWidget(self._dept_combo, 1)

        self._cat_combo = QComboBox()
        self._cat_combo.addItem("All Categories", None)
        self._cat_combo.currentIndexChanged.connect(self._generate_preview)
        cl.addWidget(self._cat_combo, 1)

        gen_btn = QPushButton("Refresh")
        gen_btn.clicked.connect(self._generate_preview)
        cl.addWidget(gen_btn)

        self._excel_btn = QPushButton("Export Excel (.xlsx)")
        self._excel_btn.setProperty("variant", "primary")
        self._excel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._excel_btn.clicked.connect(self._on_export_excel)
        cl.addWidget(self._excel_btn)

        self._pdf_btn = QPushButton("Export PDF (.pdf)")
        self._pdf_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._pdf_btn.clicked.connect(self._on_export_pdf)
        cl.addWidget(self._pdf_btn)

        self._print_btn = QPushButton("Print")
        self._print_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._print_btn.clicked.connect(self._on_print)
        cl.addWidget(self._print_btn)
        root.addWidget(controls)

        # Summary KPI row
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(12)
        self._card_total = StatCard("MATCHING EMPLOYEES", "0", "Current report scope", "idcard", "#2563EB")
        self._card_active = StatCard("ACTIVE", "0", "Currently active staff", "shield", "#059669")
        self._card_inactive = StatCard("INACTIVE", "0", "Deactivated records", "users", "#D97706")
        kpi_row.addWidget(self._card_total)
        kpi_row.addWidget(self._card_active)
        kpi_row.addWidget(self._card_inactive)
        root.addLayout(kpi_row)

        # Optional group summary card
        self._group_card = make_card()
        gl = QVBoxLayout(self._group_card)
        gl.setContentsMargins(14, 10, 14, 10)
        gl.setSpacing(6)
        self._group_title = QLabel("Group Summary")
        self._group_title.setObjectName("CardTitle")
        gl.addWidget(self._group_title)
        self._group_table = QTableWidget(0, 4)
        self._group_table.setHorizontalHeaderLabels(["Group", "Total", "Active", "Inactive"])
        self._group_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._group_table.setAlternatingRowColors(True)
        self._group_table.verticalHeader().setVisible(False)
        self._group_table.setMaximumHeight(150)
        gh = self._group_table.horizontalHeader()
        gh.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for c in range(1, 4):
            gh.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        gl.addWidget(self._group_table)
        self._group_card.setVisible(False)
        root.addWidget(self._group_card)

        # Employee preview table
        table_card = make_card()
        tc = QVBoxLayout(table_card)
        tc.setContentsMargins(14, 12, 14, 12)
        tc.setSpacing(8)
        self._preview_lbl = QLabel("Report Preview")
        self._preview_lbl.setStyleSheet(f"font-size: 13px; font-weight: 700; color: {theme.TEXT_PRIMARY};")
        tc.addWidget(self._preview_lbl)

        self._table = QTableWidget(0, 9)
        self._table.setHorizontalHeaderLabels(
            ["Emp ID", "Employee Name", "Gender", "DOB", "Joining", "Department", "Designation", "Category", "Status"]
        )
        self._table.setAlternatingRowColors(True)
        self._table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._table.verticalHeader().setVisible(False)
        hdr = self._table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        for c in range(2, 9):
            hdr.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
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
        if not can_export:
            self._excel_btn.setToolTip("Export requires Administrator or Payroll Manager role")
            self._pdf_btn.setToolTip("Export requires Administrator or Payroll Manager role")
        else:
            self._excel_btn.setToolTip("")
            self._pdf_btn.setToolTip("")

        try:
            self._departments = self._ctx.masters.list_departments(session)
            self._categories = self._ctx.masters.list_categories(session)
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return

        cur_d = self._dept_combo.currentData()
        self._dept_combo.blockSignals(True)
        self._dept_combo.clear()
        self._dept_combo.addItem("All Departments", None)
        for d in self._departments:
            self._dept_combo.addItem(d.name, d.id)
        self._dept_combo.setCurrentIndex(max(0, self._dept_combo.findData(cur_d)))
        self._dept_combo.blockSignals(False)

        cur_c = self._cat_combo.currentData()
        self._cat_combo.blockSignals(True)
        self._cat_combo.clear()
        self._cat_combo.addItem("All Categories", None)
        for c in self._categories:
            self._cat_combo.addItem(c.name, c.id)
        self._cat_combo.setCurrentIndex(max(0, self._cat_combo.findData(cur_c)))
        self._cat_combo.blockSignals(False)

        self._generate_preview()

    def _generate_preview(self) -> None:
        session = self._ctx.auth.current_session
        if session is None:
            return
        report_key = str(self._report_combo.currentData() or ReportKey.MASTER)
        dept_val = self._dept_combo.currentData()
        cat_val = self._cat_combo.currentData()

        try:
            report = self._ctx.reports.build_report(
                session,
                report_key,
                department_id=int(dept_val) if dept_val is not None else None,
                category_id=int(cat_val) if cat_val is not None else None,
            )
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return

        self._current_report = report
        self._card_total.update_values(str(report.total_count), report.filter_summary)
        self._card_active.update_values(str(report.active_count))
        self._card_inactive.update_values(str(report.inactive_count))
        self._preview_lbl.setText(f"{report.title}  ({report.total_count} record(s))")

        has_groups = bool(report.group_counts)
        self._group_card.setVisible(has_groups)
        if has_groups:
            lbl = "Department" if report.report_key == ReportKey.BY_DEPARTMENT else "Category"
            self._group_title.setText(f"{lbl} Summary")
            self._group_table.setHorizontalHeaderLabels([lbl, "Total", "Active", "Inactive"])
            self._group_table.setRowCount(0)
            for idx, (name, tot, act, inact) in enumerate(report.group_counts):
                self._group_table.insertRow(idx)
                self._group_table.setItem(idx, 0, QTableWidgetItem(name))
                for col_i, val in enumerate((tot, act, inact), start=1):
                    it = QTableWidgetItem(str(val))
                    it.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    self._group_table.setItem(idx, col_i, it)

        self._table.setRowCount(0)
        for row_idx, emp in enumerate(report.employees):
            self._table.insertRow(row_idx)
            self._table.setItem(row_idx, 0, QTableWidgetItem(emp.emp_code))
            self._table.setItem(row_idx, 1, QTableWidgetItem(emp.full_name))
            self._table.setItem(row_idx, 2, QTableWidgetItem(emp.gender))
            self._table.setItem(row_idx, 3, QTableWidgetItem(emp.date_of_birth))
            self._table.setItem(row_idx, 4, QTableWidgetItem(emp.date_of_joining))
            self._table.setItem(row_idx, 5, QTableWidgetItem(emp.department_name))
            self._table.setItem(row_idx, 6, QTableWidgetItem(emp.designation))
            self._table.setItem(row_idx, 7, QTableWidgetItem(emp.category_name))
            st_item = QTableWidgetItem(emp.status_label)
            st_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            st_item.setForeground(Qt.GlobalColor.darkGreen if emp.is_active else Qt.GlobalColor.red)
            self._table.setItem(row_idx, 8, st_item)

    def _on_export_excel(self) -> None:
        session = self._ctx.auth.current_session
        if session is None or self._current_report is None:
            return
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        default_name = f"{self._current_report.report_key}_{stamp}.xlsx"
        chosen, _ = QFileDialog.getSaveFileName(
            self,
            "Export Report to Excel",
            default_name,
            "Excel Workbook (*.xlsx);;All Files (*)",
        )
        if not chosen:
            return
        try:
            saved = self._ctx.reports.export_excel(session, self._current_report, chosen)
            self._banner.set_message(f"Excel report exported successfully to: {saved}", "success")
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")

    def _on_export_pdf(self) -> None:
        session = self._ctx.auth.current_session
        if session is None or self._current_report is None:
            return
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        default_name = f"{self._current_report.report_key}_{stamp}.pdf"
        chosen, _ = QFileDialog.getSaveFileName(
            self,
            "Export Report to PDF",
            default_name,
            "PDF Document (*.pdf);;All Files (*)",
        )
        if not chosen:
            return
        try:
            saved = self._ctx.reports.export_pdf(session, self._current_report, chosen)
            self._banner.set_message(f"PDF report exported successfully to: {saved}", "success")
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")

    def _on_print(self) -> None:
        session = self._ctx.auth.current_session
        if session is None or self._current_report is None:
            return
        try:
            html_doc = self._ctx.reports.render_printable_html(session, self._current_report)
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
            self._banner.set_message(
                f"Sent '{self._current_report.title}' to printer.", "success"
            )
