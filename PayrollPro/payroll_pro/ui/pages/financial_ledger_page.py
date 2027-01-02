"""Employee Financial Ledger page showing complete statement, salary, revisions, and advances."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from payroll_pro.exceptions import PayrollProError
from payroll_pro.models import EmployeeFilter
from payroll_pro.money import format_inr
from payroll_pro.services.container import AppContext
from payroll_pro.ui import theme
from payroll_pro.ui.widgets import InfoBanner, PageHeader, StatCard, make_card


class FinancialLedgerPage(QWidget):
    """Displays complete employee financial statement and date-wise transaction history."""

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ctx = ctx

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        root.addWidget(
            PageHeader(
                "Employee Financial Ledger",
                "Unified employee statement: current salary, revisions, advance payments, recoveries, and balance.",
            )
        )

        self._banner = InfoBanner()
        root.addWidget(self._banner)

        # Employee selector bar
        bar_card = make_card()
        bl = QHBoxLayout(bar_card)
        bl.setContentsMargins(14, 10, 14, 10)
        bl.setSpacing(10)
        lbl = QLabel("Select Employee:")
        lbl.setObjectName("FormLabel")
        bl.addWidget(lbl)
        self._emp_combo = QComboBox()
        self._emp_combo.currentIndexChanged.connect(self._load_ledger)
        bl.addWidget(self._emp_combo, 1)
        ref_btn = QPushButton("Refresh")
        ref_btn.clicked.connect(self.refresh)
        bl.addWidget(ref_btn)
        root.addWidget(bar_card)

        # Summary KPI row
        kpis = QHBoxLayout()
        kpis.setSpacing(12)
        self._c_gross = StatCard("CURRENT GROSS", "₹0.00", "No salary assigned", "wallet", "#2563EB")
        self._c_net = StatCard("CURRENT NET", "₹0.00", "After deductions", "shield", "#059669")
        self._c_paid = StatCard("ADVANCES PAID", "₹0.00", "Total disbursed", "idcard", "#7C3AED")
        self._c_bal = StatCard("OUTSTANDING ADVANCE", "₹0.00", "Paid − Recovered", "clock", "#DC2626")
        kpis.addWidget(self._c_gross)
        kpis.addWidget(self._c_net)
        kpis.addWidget(self._c_paid)
        kpis.addWidget(self._c_bal)
        root.addLayout(kpis)

        # Tabbed ledger views
        self._tabs = QTabWidget()
        self._tx_table = self._make_table(
            ["Date", "Type", "Reference", "Description", "Debit (₹)", "Credit (₹)", "Balance (₹)"],
            stretch_col=3,
        )
        self._sal_table = self._make_table(
            ["Structure ID", "Effective Date", "Source", "Gross (₹)", "Deductions (₹)", "Net (₹)", "Status"],
            stretch_col=0,
        )
        self._rev_table = self._make_table(
            ["Rev ID", "Effective Date", "Prev Gross", "New Gross", "Increment", "Inc %", "Status", "Approved By"],
            stretch_col=0,
        )
        self._adv_table = self._make_table(
            ["No", "Date", "Mode", "Amount (₹)", "Recovered (₹)", "Balance (₹)", "Status", "Reason"],
            stretch_col=7,
        )
        self._tabs.addTab(self._tx_table, "Date-wise Transaction History")
        self._tabs.addTab(self._sal_table, "Salary Structure && History")
        self._tabs.addTab(self._rev_table, "Revision History")
        self._tabs.addTab(self._adv_table, "Advances")
        root.addWidget(self._tabs, 1)

    def _make_table(self, headers: list[str], stretch_col: int) -> QTableWidget:
        tbl = QTableWidget(0, len(headers))
        tbl.setHorizontalHeaderLabels(headers)
        tbl.setAlternatingRowColors(True)
        tbl.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        tbl.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        tbl.verticalHeader().setVisible(False)
        hdr = tbl.horizontalHeader()
        for i in range(len(headers)):
            hdr.setSectionResizeMode(
                i, QHeaderView.ResizeMode.Stretch if i == stretch_col else QHeaderView.ResizeMode.ResizeToContents
            )
        return tbl

    def refresh(self) -> None:
        self._banner.clear()
        session = self._ctx.auth.current_session
        if session is None:
            return
        try:
            emps, _ = self._ctx.employees.query_employees(session, EmployeeFilter(limit=10000))
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        cur_id = self._emp_combo.currentData()
        self._emp_combo.blockSignals(True)
        self._emp_combo.clear()
        for e in emps:
            self._emp_combo.addItem(f"{e.emp_code} — {e.full_name} ({e.department_name})", e.id)
        if cur_id is not None:
            idx = self._emp_combo.findData(cur_id)
            if idx >= 0:
                self._emp_combo.setCurrentIndex(idx)
        self._emp_combo.blockSignals(False)
        self._load_ledger()

    def _load_ledger(self) -> None:
        session = self._ctx.auth.current_session
        emp_id = self._emp_combo.currentData()
        if session is None or emp_id is None:
            return
        try:
            led = self._ctx.ledger.get_employee_ledger(session, int(emp_id))
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return

        if led.current_salary:
            self._c_gross.update_values(
                format_inr(led.current_salary.gross_paise),
                f"Effective {led.current_salary.effective_date}",
            )
            self._c_net.update_values(
                format_inr(led.current_salary.net_paise),
                f"Deductions: {format_inr(led.current_salary.total_deductions_paise)}",
            )
        else:
            self._c_gross.update_values("₹0.00", "No salary assigned")
            self._c_net.update_values("₹0.00", "—")
        self._c_paid.update_values(
            format_inr(led.total_paid_advances_paise),
            f"Recovered: {format_inr(led.total_recovered_paise)}",
        )
        self._c_bal.update_values(
            format_inr(led.outstanding_balance_paise),
            f"{led.employee.emp_code} • {led.employee.status_label}",
        )

        # Transactions
        self._tx_table.setRowCount(0)
        for i, tx in enumerate(led.transactions):
            self._tx_table.insertRow(i)
            self._tx_table.setItem(i, 0, QTableWidgetItem(tx.date))
            self._tx_table.setItem(i, 1, QTableWidgetItem(tx.tx_type))
            self._tx_table.setItem(i, 2, QTableWidgetItem(tx.reference))
            self._tx_table.setItem(i, 3, QTableWidgetItem(tx.description))
            for col_i, val in (
                (4, format_inr(tx.debit_paise, with_symbol=False) if tx.debit_paise else "—"),
                (5, format_inr(tx.credit_paise, with_symbol=False) if tx.credit_paise else "—"),
                (6, format_inr(tx.running_balance_paise, with_symbol=False)),
            ):
                it = QTableWidgetItem(val)
                it.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self._tx_table.setItem(i, col_i, it)

        # Salary history
        self._sal_table.setRowCount(0)
        for i, s in enumerate(led.salary_history):
            self._sal_table.insertRow(i)
            self._sal_table.setItem(i, 0, QTableWidgetItem(s.structure_code))
            self._sal_table.setItem(i, 1, QTableWidgetItem(s.effective_date))
            self._sal_table.setItem(i, 2, QTableWidgetItem(s.source_type))
            for col_i, val in ((3, s.gross_paise), (4, s.total_deductions_paise), (5, s.net_paise)):
                it = QTableWidgetItem(format_inr(val, with_symbol=False))
                it.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self._sal_table.setItem(i, col_i, it)
            self._sal_table.setItem(i, 6, QTableWidgetItem("Current" if s.is_current else "Historical"))

        # Revisions
        self._rev_table.setRowCount(0)
        for i, r in enumerate(led.revisions):
            self._rev_table.insertRow(i)
            self._rev_table.setItem(i, 0, QTableWidgetItem(r.revision_code))
            self._rev_table.setItem(i, 1, QTableWidgetItem(r.effective_date))
            for col_i, val in ((2, r.previous_gross_paise), (3, r.revised_gross_paise), (4, r.increment_amount_paise)):
                it = QTableWidgetItem(format_inr(val, with_symbol=False))
                it.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self._rev_table.setItem(i, col_i, it)
            self._rev_table.setItem(i, 5, QTableWidgetItem(f"{r.increment_percent}%"))
            self._rev_table.setItem(i, 6, QTableWidgetItem(r.status))
            self._rev_table.setItem(i, 7, QTableWidgetItem(r.approved_by_name or "—"))

        # Advances
        self._adv_table.setRowCount(0)
        for i, a in enumerate(led.advances):
            self._adv_table.insertRow(i)
            self._adv_table.setItem(i, 0, QTableWidgetItem(a.advance_number))
            self._adv_table.setItem(i, 1, QTableWidgetItem(a.advance_date))
            self._adv_table.setItem(i, 2, QTableWidgetItem(a.payment_mode_name))
            for col_i, val in ((3, a.amount_paise), (4, a.recovered_paise), (5, a.outstanding_paise)):
                it = QTableWidgetItem(format_inr(val, with_symbol=False))
                it.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self._adv_table.setItem(i, col_i, it)
            self._adv_table.setItem(i, 6, QTableWidgetItem(a.status))
            self._adv_table.setItem(i, 7, QTableWidgetItem(a.reason))
