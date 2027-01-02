"""Phase 5 Monthly Payroll Register page (18-column employee register & department summary)."""

from __future__ import annotations

from collections import defaultdict
from datetime import date

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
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
from payroll_pro.models import PayrollRecord
from payroll_pro.money import format_inr
from payroll_pro.services.container import AppContext
from payroll_pro.ui.dialogs.payroll_dialogs import EmployeePayrollDetailDialog
from payroll_pro.ui.widgets import InfoBanner, PageHeader, make_badge, make_card


class PayrollRegisterPage(QWidget):
    """Displays the 18-column monthly payroll register, department summary, and employer contributions."""

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self._records: list[PayrollRecord] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(12)

        root.addWidget(
            PageHeader(
                "Monthly Payroll Register",
                "Employee-wise 18-column payroll register, department-wise summary, and separate employer statutory contributions.",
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
        self._search.setPlaceholderText("Search Emp ID, name, or dept...")
        self._search.returnPressed.connect(self._load_rows)
        go_btn = QPushButton("Apply")
        go_btn.setProperty("variant", "primary")
        go_btn.clicked.connect(self._load_rows)

        fl.addWidget(QLabel("Month"))
        fl.addWidget(self._month)
        fl.addWidget(QLabel("Year"))
        fl.addWidget(self._year)
        fl.addWidget(self._dept, 1)
        fl.addWidget(self._search, 1)
        fl.addWidget(go_btn)
        root.addWidget(flt)

        self._summary_row = QHBoxLayout()
        self._summary_row.setSpacing(8)
        root.addLayout(self._summary_row)

        self._tabs = QTabWidget()
        root.addWidget(self._tabs, 1)

        # Tab 1: 18-column Employee Register
        t1 = make_card()
        l1 = QVBoxLayout(t1)
        l1.setContentsMargins(12, 10, 12, 10)
        self._table = QTableWidget(0, 18)
        self._table.setHorizontalHeaderLabels([
            "Emp ID", "Name", "Department", "Designation", "Basic", "HRA", "Other Earn",
            "Overtime", "Gross", "PF", "ESI", "PT", "LOP Ded", "Adv Rec", "Other Ded",
            "Total Ded", "Net Salary", "Status",
        ])
        self._table.setAlternatingRowColors(True)
        self._table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._table.verticalHeader().setVisible(False)
        self._table.doubleClicked.connect(self._on_open_detail)
        th = self._table.horizontalHeader()
        for c in range(18):
            th.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        l1.addWidget(self._table, 1)
        self._tabs.addTab(t1, "Employee Register")

        # Tab 2: Department-wise Summary
        t2 = make_card()
        l2 = QVBoxLayout(t2)
        l2.setContentsMargins(12, 10, 12, 10)
        self._dept_table = QTableWidget(0, 9)
        self._dept_table.setHorizontalHeaderLabels([
            "Department", "Employees", "Gross", "Overtime", "Deductions", "Net Salary",
            "Employer PF", "Employer ESI", "Employer PT",
        ])
        self._dept_table.setAlternatingRowColors(True)
        self._dept_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._dept_table.verticalHeader().setVisible(False)
        dh = self._dept_table.horizontalHeader()
        for c in range(1, 9):
            dh.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        dh.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        l2.addWidget(self._dept_table, 1)
        self._tabs.addTab(t2, "Department Summary")

    def refresh(self) -> None:
        self._banner.clear()
        session = self._ctx.auth.current_session
        if session is None:
            return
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
            self._records = self._ctx.payroll.list_records(
                session,
                year=self._year.value(),
                month=int(m) if m is not None else None,
                department_id=int(d) if d is not None else None,
                search=self._search.text(),
            )
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return

        while self._summary_row.count():
            item = self._summary_row.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        tot_gross = sum(p.gross_earnings_paise for p in self._records)
        tot_ded = sum(p.total_deductions_paise for p in self._records)
        tot_net = sum(p.net_salary_paise for p in self._records)
        tot_er = sum(p.employer_pf_paise + p.employer_esi_paise + p.employer_pt_paise for p in self._records)
        self._summary_row.addWidget(make_badge(f"Employees: {len(self._records)}", "neutral"))
        self._summary_row.addWidget(make_badge(f"Total Gross: {format_inr(tot_gross)}", "info"))
        self._summary_row.addWidget(make_badge(f"Total Deductions: {format_inr(tot_ded)}", "warning"))
        self._summary_row.addWidget(make_badge(f"Total Net: {format_inr(tot_net)}", "success"))
        self._summary_row.addWidget(make_badge(f"Employer Statutory: {format_inr(tot_er)}", "neutral"))
        self._summary_row.addStretch()

        self._table.setRowCount(len(self._records))
        d_agg: dict[str, dict[str, int]] = defaultdict(
            lambda: {"cnt": 0, "gross": 0, "ot": 0, "ded": 0, "net": 0, "pf": 0, "esi": 0, "pt": 0}
        )
        for i, p in enumerate(self._records):
            other_e = p.conveyance_paise + p.other_allowance_paise + p.special_allowance_paise + p.other_earnings_paise
            vals = [
                p.emp_code, p.employee_name, p.department_name, p.designation,
                format_inr(p.basic_paise), format_inr(p.hra_paise), format_inr(other_e),
                format_inr(p.overtime_paise), format_inr(p.gross_earnings_paise),
                format_inr(p.employee_pf_paise), format_inr(p.employee_esi_paise), format_inr(p.employee_pt_paise),
                format_inr(p.lop_deduction_paise), format_inr(p.advance_recovery_paise), format_inr(p.other_deductions_paise),
                format_inr(p.total_deductions_paise), format_inr(p.net_salary_paise), p.payment_status,
            ]
            for c, txt in enumerate(vals):
                it = QTableWidgetItem(txt)
                if 4 <= c <= 16:
                    it.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self._table.setItem(i, c, it)
            b = d_agg[p.department_name]
            b["cnt"] += 1
            b["gross"] += p.gross_earnings_paise
            b["ot"] += p.overtime_paise
            b["ded"] += p.total_deductions_paise
            b["net"] += p.net_salary_paise
            b["pf"] += p.employer_pf_paise
            b["esi"] += p.employer_esi_paise
            b["pt"] += p.employer_pt_paise

        self._dept_table.setRowCount(len(d_agg))
        for i, (dept_name, b) in enumerate(sorted(d_agg.items())):
            self._dept_table.setItem(i, 0, QTableWidgetItem(dept_name))
            for c, val in (
                (1, str(b["cnt"])), (2, format_inr(b["gross"])), (3, format_inr(b["ot"])),
                (4, format_inr(b["ded"])), (5, format_inr(b["net"])),
                (6, format_inr(b["pf"])), (7, format_inr(b["esi"])), (8, format_inr(b["pt"])),
            ):
                it = QTableWidgetItem(val)
                it.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self._dept_table.setItem(i, c, it)

    def _on_open_detail(self) -> None:
        row = self._table.currentRow()
        if 0 <= row < len(self._records):
            EmployeePayrollDetailDialog(self._records[row], parent=self).exec()
