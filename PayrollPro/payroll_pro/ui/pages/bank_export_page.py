"""Phase 6 Bank Details (masked) & Configurable Bank Salary Transfer Export page."""

from __future__ import annotations

from datetime import date

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from payroll_pro.exceptions import PayrollProError
from payroll_pro.models import (
    BankExportTemplate,
    Employee,
    EmployeeBankDetail,
    EmployeeFilter,
    mask_account_number,
)
from payroll_pro.security.permissions import Permission
from payroll_pro.services.bank_export_service import EXPORTABLE_BANK_FIELDS
from payroll_pro.services.container import AppContext
from payroll_pro.ui import theme
from payroll_pro.ui.dialogs.payslip_dialogs import BankDetailDialog
from payroll_pro.ui.widgets import InfoBanner, PageHeader, make_card


class BankExportPage(QWidget):
    """Export Bank-mode salaries using admin-configurable Excel/CSV templates with masked bank views."""

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self._employees: list[Employee] = []
        self._bank_details: list[EmployeeBankDetail] = []
        self._templates: list[BankExportTemplate] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(12)

        root.addWidget(
            PageHeader(
                "Bank Transfer Export",
                "Export Bank-mode salary sheets using configurable Excel/CSV templates. Account numbers remain masked on screen and are never logged.",
            )
        )

        self._banner = InfoBanner()
        root.addWidget(self._banner)

        tabs = QTabWidget()
        tabs.addTab(self._build_export_tab(), "Export Transfer File")
        tabs.addTab(self._build_bank_details_tab(), "Employee Bank Details")
        tabs.addTab(self._build_templates_tab(), "Export Templates")
        root.addWidget(tabs, 1)

    def _build_export_tab(self) -> QWidget:
        tab = QWidget()
        tl = QVBoxLayout(tab)
        tl.setContentsMargins(4, 12, 4, 4)
        tl.setSpacing(12)

        card = make_card()
        cl = QVBoxLayout(card)
        cl.setContentsMargins(20, 16, 20, 16)
        cl.setSpacing(10)

        form = QFormLayout()
        form.setSpacing(10)
        self._exp_month = QComboBox()
        for m in range(1, 13):
            self._exp_month.addItem(date(2000, m, 1).strftime("%B"), m)
        self._exp_month.setCurrentIndex(date.today().month - 1)
        self._exp_year = QSpinBox()
        self._exp_year.setRange(2000, 2100)
        self._exp_year.setValue(date.today().year)
        self._exp_dept = QComboBox()
        self._exp_dept.addItem("All Departments", None)
        self._exp_tpl = QComboBox()

        period_row = QHBoxLayout()
        period_row.addWidget(self._exp_month, 1)
        period_row.addWidget(self._exp_year)
        form.addRow("Payroll Period *", period_row)
        form.addRow("Department", self._exp_dept)
        form.addRow("Export Template *", self._exp_tpl)
        cl.addLayout(form)

        note = QLabel(
            "Only non-cancelled Bank-mode entries from the Salary Payment Register are exported. "
            "No bank transfer is initiated automatically; upload the generated file via your bank's portal."
        )
        note.setWordWrap(True)
        note.setStyleSheet(f"color: {theme.TEXT_MUTED}; font-size: 12px;")
        cl.addWidget(note)

        btn_row = QHBoxLayout()
        self._export_btn = QPushButton("Export Bank Transfer File")
        self._export_btn.setProperty("variant", "primary")
        self._export_btn.clicked.connect(self._on_export)
        btn_row.addWidget(self._export_btn)
        btn_row.addStretch()
        cl.addLayout(btn_row)
        tl.addWidget(card)

        self._export_result = QLabel("")
        self._export_result.setWordWrap(True)
        self._export_result.setStyleSheet(f"color: {theme.TEXT_SECONDARY}; font-size: 12.5px;")
        tl.addWidget(self._export_result)
        tl.addStretch()
        return tab

    def _build_bank_details_tab(self) -> QWidget:
        tab = QWidget()
        tl = QVBoxLayout(tab)
        tl.setContentsMargins(4, 12, 4, 4)
        tl.setSpacing(10)

        card = make_card()
        cl = QVBoxLayout(card)
        cl.setContentsMargins(14, 12, 14, 12)
        cl.setSpacing(8)

        bar = QHBoxLayout()
        self._bank_search = QLineEdit()
        self._bank_search.setPlaceholderText("Search Emp ID, name, or bank...")
        self._bank_search.returnPressed.connect(self._load_bank_details)
        search_btn = QPushButton("Search")
        search_btn.clicked.connect(self._load_bank_details)
        self._add_bank_btn = QPushButton("Add / Update Bank Details")
        self._add_bank_btn.setProperty("variant", "primary")
        self._add_bank_btn.clicked.connect(self._on_add_bank)
        bar.addWidget(self._bank_search, 1)
        bar.addWidget(search_btn)
        bar.addWidget(self._add_bank_btn)
        cl.addLayout(bar)

        self._bank_table = QTableWidget(0, 7)
        self._bank_table.setHorizontalHeaderLabels([
            "Emp ID",
            "Employee",
            "Department",
            "Account Holder",
            "Bank Name",
            "Account Number (Masked)",
            "IFSC (Masked)",
        ])
        self._bank_table.setAlternatingRowColors(True)
        self._bank_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._bank_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._bank_table.verticalHeader().setVisible(False)
        th = self._bank_table.horizontalHeader()
        for c in (0, 2, 3, 4, 5, 6):
            th.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        th.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        cl.addWidget(self._bank_table, 1)
        tl.addWidget(card, 1)
        return tab

    def _build_templates_tab(self) -> QWidget:
        tab = QWidget()
        tl = QVBoxLayout(tab)
        tl.setContentsMargins(4, 12, 4, 4)
        tl.setSpacing(10)

        list_card = make_card()
        ll = QVBoxLayout(list_card)
        ll.setContentsMargins(14, 12, 14, 12)
        ll.setSpacing(6)
        lbl = QLabel("Configured Export Templates")
        lbl.setObjectName("CardTitle")
        ll.addWidget(lbl)
        self._tpl_table = QTableWidget(0, 3)
        self._tpl_table.setHorizontalHeaderLabels(["Template Name", "Format", "Mapped Columns"])
        self._tpl_table.setAlternatingRowColors(True)
        self._tpl_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._tpl_table.verticalHeader().setVisible(False)
        th = self._tpl_table.horizontalHeader()
        th.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        th.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        th.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self._tpl_table.setMaximumHeight(160)
        ll.addWidget(self._tpl_table)
        tl.addWidget(list_card)

        editor_card = make_card()
        el = QVBoxLayout(editor_card)
        el.setContentsMargins(14, 12, 14, 12)
        el.setSpacing(8)
        el_title = QLabel("Create / Update Custom Template")
        el_title.setObjectName("CardTitle")
        el.addWidget(el_title)

        top = QHBoxLayout()
        self._tpl_name = QLineEdit()
        self._tpl_name.setPlaceholderText("e.g. Generic NEFT CSV")
        self._tpl_fmt = QComboBox()
        self._tpl_fmt.addItems(["EXCEL", "CSV"])
        self._save_tpl_btn = QPushButton("Save Template")
        self._save_tpl_btn.setProperty("variant", "primary")
        self._save_tpl_btn.clicked.connect(self._on_save_template)
        top.addWidget(QLabel("Name"))
        top.addWidget(self._tpl_name, 1)
        top.addWidget(QLabel("Format"))
        top.addWidget(self._tpl_fmt)
        top.addWidget(self._save_tpl_btn)
        el.addLayout(top)

        self._col_table = QTableWidget(len(EXPORTABLE_BANK_FIELDS), 3)
        self._col_table.setHorizontalHeaderLabels(["Include", "Source Field", "Output Column Header"])
        self._col_table.verticalHeader().setVisible(False)
        self._col_table.verticalHeader().setDefaultSectionSize(38)
        cth = self._col_table.horizontalHeader()
        cth.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        cth.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        cth.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        default_included = {"emp_code", "employee_name", "account_number", "ifsc_code", "net_salary", "payment_reference"}
        self._col_checks: list[tuple[QCheckBox, str, QLineEdit]] = []
        for idx, (fkey, label) in enumerate(EXPORTABLE_BANK_FIELDS):
            cb = QCheckBox()
            cb.setChecked(fkey in default_included)
            cb_wrap = QWidget()
            cb_lay = QHBoxLayout(cb_wrap)
            cb_lay.setContentsMargins(8, 0, 8, 0)
            cb_lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
            cb_lay.addWidget(cb)
            self._col_table.setCellWidget(idx, 0, cb_wrap)
            self._col_table.setItem(idx, 1, QTableWidgetItem(f"{label} ({fkey})"))
            hdr_edit = QLineEdit(label)
            hdr_edit.setStyleSheet("padding: 2px 8px; margin: 3px 6px;")
            self._col_table.setCellWidget(idx, 2, hdr_edit)
            self._col_checks.append((cb, fkey, hdr_edit))
        el.addWidget(self._col_table, 1)
        tl.addWidget(editor_card, 1)
        return tab

    def refresh(self) -> None:
        self._banner.clear()
        session = self._ctx.auth.current_session
        if session is None:
            return
        self._export_btn.setEnabled(session.has_permission(Permission.BANK_EXPORT))
        self._add_bank_btn.setEnabled(session.has_permission(Permission.BANK_DETAILS_MANAGE))
        can_tpl = session.has_permission(Permission.PAYSLIP_SETTINGS_MANAGE)
        self._save_tpl_btn.setEnabled(can_tpl)

        try:
            depts = self._ctx.masters.list_departments(session)
            self._employees, _ = self._ctx.employees.query_employees(session, EmployeeFilter(limit=10000))
            self._templates = self._ctx.bank_export.list_templates(session)
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return

        cur_d = self._exp_dept.currentData()
        self._exp_dept.blockSignals(True)
        self._exp_dept.clear()
        self._exp_dept.addItem("All Departments", None)
        for d in depts:
            self._exp_dept.addItem(d.name, d.id)
        self._exp_dept.setCurrentIndex(max(0, self._exp_dept.findData(cur_d)))
        self._exp_dept.blockSignals(False)

        cur_t = self._exp_tpl.currentData()
        self._exp_tpl.clear()
        for t in self._templates:
            self._exp_tpl.addItem(f"{t.template_name} ({t.file_format})", t.id)
        if cur_t is not None:
            self._exp_tpl.setCurrentIndex(max(0, self._exp_tpl.findData(cur_t)))

        self._tpl_table.setRowCount(len(self._templates))
        for i, t in enumerate(self._templates):
            self._tpl_table.setItem(i, 0, QTableWidgetItem(t.template_name))
            self._tpl_table.setItem(i, 1, QTableWidgetItem(t.file_format))
            self._tpl_table.setItem(i, 2, QTableWidgetItem(", ".join(h for h, _ in t.columns)))

        self._load_bank_details()

    def _load_bank_details(self) -> None:
        session = self._ctx.auth.current_session
        if session is None:
            return
        try:
            self._bank_details = self._ctx.bank_export.list_bank_details(
                session, search=self._bank_search.text()
            )
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        self._bank_table.setRowCount(len(self._bank_details))
        for i, b in enumerate(self._bank_details):
            self._bank_table.setItem(i, 0, QTableWidgetItem(b.emp_code))
            self._bank_table.setItem(i, 1, QTableWidgetItem(b.employee_name))
            self._bank_table.setItem(i, 2, QTableWidgetItem(b.department_name))
            self._bank_table.setItem(i, 3, QTableWidgetItem(b.account_holder_name))
            self._bank_table.setItem(i, 4, QTableWidgetItem(b.bank_name))
            self._bank_table.setItem(i, 5, QTableWidgetItem(b.masked_account_number))
            self._bank_table.setItem(i, 6, QTableWidgetItem(mask_account_number(b.ifsc_code)))

    def _on_add_bank(self) -> None:
        if BankDetailDialog(self._ctx, self._employees, parent=self).exec():
            self._load_bank_details()
            self._banner.set_message("Employee bank details saved (masked in display and audit logs).", "success")

    def _on_export(self) -> None:
        tpl_id = self._exp_tpl.currentData()
        if tpl_id is None:
            self._banner.set_message("Select an export template first.", "warning")
            return
        tpl = next((t for t in self._templates if t.id == int(tpl_id)), None)
        if not tpl:
            return
        yr = self._exp_year.value()
        mo = int(self._exp_month.currentData())
        ext = "csv" if tpl.file_format == "CSV" else "xlsx"
        flt = "CSV Files (*.csv)" if ext == "csv" else "Excel Files (*.xlsx)"
        dest, _ = QFileDialog.getSaveFileName(
            self, "Save Bank Transfer Export", f"Bank_Transfer_{yr}_{mo:02d}.{ext}", flt
        )
        if not dest:
            return
        d = self._exp_dept.currentData()
        try:
            out_path, exported_cnt, missing = self._ctx.bank_export.export_transfer_file(
                self._ctx.auth.current_session,
                year=yr,
                month=mo,
                template_id=int(tpl_id),
                output_path=dest,
                department_id=int(d) if d is not None else None,
            )
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        msg = f"Exported {exported_cnt} Bank-mode record(s) to {out_path}."
        if missing:
            msg += f" Skipped {len(missing)} employee(s) missing bank details: {', '.join(missing[:10])}"
            if len(missing) > 10:
                msg += " ..."
        self._export_result.setText(msg)
        self._banner.set_message(msg, "warning" if missing else "success")

    def _on_save_template(self) -> None:
        cols = [(ed.text(), fkey) for cb, fkey, ed in self._col_checks if cb.isChecked()]
        try:
            tpl = self._ctx.bank_export.save_template(
                self._ctx.auth.current_session,
                template_name=self._tpl_name.text(),
                file_format=self._tpl_fmt.currentText(),
                columns=cols,
            )
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        self._tpl_name.clear()
        self.refresh()
        self._banner.set_message(f"Saved export template '{tpl.template_name}' ({tpl.file_format}).", "success")
