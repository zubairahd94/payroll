"""Phase 5 dialogs for Payroll Generation, Statutory Config, Recovery Schedules, Payment, and Employee Detail."""

from __future__ import annotations

from datetime import date

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from payroll_pro.exceptions import PayrollProError
from payroll_pro.models import (
    Employee,
    MasterItem,
    PayrollHistoryEntry,
    PayrollRecord,
    PayrollRun,
    PayrollStatutoryConfig,
)
from payroll_pro.money import format_inr, paise_to_input_str, to_paise
from payroll_pro.services.attendance_engine import format_minutes_hhmm
from payroll_pro.services.container import AppContext
from payroll_pro.services.payroll_service import STAT_BASES, STAT_RULE_CODES
from payroll_pro.time_utils import format_display_timestamp
from payroll_pro.ui import theme
from payroll_pro.ui.widgets import InfoBanner


class GeneratePayrollDialog(QDialog):
    """Create a monthly payroll run for all active employees, a department, or one employee."""

    def __init__(
        self,
        ctx: AppContext,
        departments: list[MasterItem],
        employees: list[Employee],
        default_year: int,
        default_month: int,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self.created_run: PayrollRun | None = None
        self.setWindowTitle("Generate Monthly Payroll Run")
        self.setMinimumWidth(460)

        root = QVBoxLayout(self)
        root.setSpacing(12)
        self._banner = InfoBanner()
        root.addWidget(self._banner)

        form = QFormLayout()
        form.setSpacing(10)

        self._month = QComboBox()
        for m in range(1, 13):
            self._month.addItem(date(2000, m, 1).strftime("%B"), m)
        self._month.setCurrentIndex(max(0, default_month - 1))
        form.addRow("Payroll Month *", self._month)

        self._year = QSpinBox()
        self._year.setRange(2000, 2100)
        self._year.setValue(default_year)
        form.addRow("Payroll Year *", self._year)

        self._scope = QComboBox()
        self._scope.addItem("All Active Employees (+ period leavers)", "all")
        self._scope.addItem("Selected Department", "dept")
        self._scope.addItem("Individual Employee", "emp")
        self._scope.currentIndexChanged.connect(self._toggle_scope)
        form.addRow("Scope *", self._scope)

        self._dept = QComboBox()
        for d in departments:
            if d.is_active:
                self._dept.addItem(d.name, d.id)
        form.addRow("Department", self._dept)

        self._emp = QComboBox()
        for e in employees:
            self._emp.addItem(f"{e.emp_code} — {e.full_name} ({e.department_name})", e.id)
        form.addRow("Employee", self._emp)

        self._remarks = QLineEdit()
        self._remarks.setPlaceholderText("Optional batch notes")
        form.addRow("Remarks", self._remarks)
        root.addLayout(form)
        self._toggle_scope()

        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        btns.button(QDialogButtonBox.StandardButton.Ok).setText("Generate Payroll")
        btns.accepted.connect(self._on_ok)
        btns.rejected.connect(self.reject)
        root.addWidget(btns)

    def _toggle_scope(self) -> None:
        s = self._scope.currentData()
        self._dept.setEnabled(s == "dept")
        self._emp.setEnabled(s == "emp")

    def _on_ok(self) -> None:
        self._banner.clear()
        s = self._scope.currentData()
        dept_id = int(self._dept.currentData()) if (s == "dept" and self._dept.currentData() is not None) else None
        emp_ids = [int(self._emp.currentData())] if (s == "emp" and self._emp.currentData() is not None) else None
        if s == "dept" and dept_id is None:
            self._banner.set_message("Select an active department.", "warning")
            return
        if s == "emp" and not emp_ids:
            self._banner.set_message("Select an employee.", "warning")
            return
        try:
            self.created_run = self._ctx.payroll.generate_payroll_run(
                self._ctx.auth.current_session,
                year=self._year.value(),
                month=int(self._month.currentData()),
                department_id=dept_id,
                employee_ids=emp_ids,
                remarks=self._remarks.text(),
            )
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        self.accept()


class StatutoryConfigDialog(QDialog):
    """Add or edit a configurable Employee & Employer statutory rule (effective-dated)."""

    def __init__(
        self,
        ctx: AppContext,
        categories: list[MasterItem],
        cfg: PayrollStatutoryConfig | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self.setWindowTitle("Configure Statutory Deduction Rule" if cfg else "Add Statutory Rule Version")
        self.setMinimumWidth(480)

        root = QVBoxLayout(self)
        root.setSpacing(12)
        self._banner = InfoBanner()
        root.addWidget(self._banner)

        form = QFormLayout()
        form.setSpacing(10)

        self._code = QComboBox()
        self._code.addItems(list(STAT_RULE_CODES))
        if cfg:
            self._code.setCurrentText(cfg.rule_code)
            self._code.setEnabled(False)
        form.addRow("Rule Code *", self._code)

        self._name = QLineEdit(cfg.name if cfg else "")
        self._name.setPlaceholderText("e.g., Provident Fund (PF)")
        form.addRow("Rule Name *", self._name)

        self._eff = QDateEdit()
        self._eff.setCalendarPopup(True)
        self._eff.setDisplayFormat("yyyy-MM-dd")
        if cfg:
            d = date.fromisoformat(cfg.effective_from)
            self._eff.setDate(QDate(d.year, d.month, d.day))
        else:
            self._eff.setDate(QDate.currentDate())
        form.addRow("Effective From *", self._eff)

        self._basis = QComboBox()
        self._basis.addItems(list(STAT_BASES))
        if cfg:
            self._basis.setCurrentText(cfg.calc_basis)
        form.addRow("Calculation Basis *", self._basis)

        self._ceiling = QLineEdit(paise_to_input_str(cfg.wage_ceiling_paise) if cfg else "0.00")
        self._ceiling.setPlaceholderText("0.00 = no ceiling")
        form.addRow("Wage Ceiling / Limit (₹)", self._ceiling)

        self._emp_rate = QLineEdit(cfg.employee_rate_percent if cfg else "0.00")
        form.addRow("Employee Rate (%)", self._emp_rate)

        self._er_rate = QLineEdit(cfg.employer_rate_percent if cfg else "0.00")
        form.addRow("Employer Rate (%)", self._er_rate)

        self._emp_fixed = QLineEdit(paise_to_input_str(cfg.fixed_employee_paise) if cfg else "0.00")
        form.addRow("Fixed Employee Amt (₹)", self._emp_fixed)

        self._er_fixed = QLineEdit(paise_to_input_str(cfg.fixed_employer_paise) if cfg else "0.00")
        form.addRow("Fixed Employer Amt (₹)", self._er_fixed)

        cats_row = QHBoxLayout()
        self._cat_checks: dict[str, QCheckBox] = {}
        for c in categories:
            cb = QCheckBox(c.name)
            cb.setChecked(cfg is not None and c.name in cfg.eligible_categories)
            self._cat_checks[c.name] = cb
            cats_row.addWidget(cb)
        cats_wrap = QWidget()
        cats_wrap.setLayout(cats_row)
        form.addRow("Eligible Categories", cats_wrap)

        self._enabled = QCheckBox("Enable rule for payroll calculation")
        self._enabled.setChecked(cfg.is_enabled if cfg else False)
        form.addRow("Status", self._enabled)
        root.addLayout(form)

        note = QLabel("Employer contributions are stored separately and never deducted from employee Net Salary.")
        note.setWordWrap(True)
        note.setStyleSheet(f"color: {theme.TEXT_MUTED}; font-size: 11.5px;")
        root.addWidget(note)

        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        btns.accepted.connect(self._on_save)
        btns.rejected.connect(self.reject)
        root.addWidget(btns)

    def _on_save(self) -> None:
        self._banner.clear()
        try:
            self._ctx.payroll.save_statutory_config(
                self._ctx.auth.current_session,
                rule_code=self._code.currentText(),
                name=self._name.text(),
                effective_from=self._eff.date().toString("yyyy-MM-dd"),
                calc_basis=self._basis.currentText(),
                eligible_categories=[k for k, cb in self._cat_checks.items() if cb.isChecked()],
                wage_ceiling_paise=to_paise(self._ceiling.text() or "0", field_label="Wage Ceiling"),
                employee_rate_percent=self._emp_rate.text() or "0",
                employer_rate_percent=self._er_rate.text() or "0",
                fixed_employee_paise=to_paise(self._emp_fixed.text() or "0", field_label="Fixed Employee Amount"),
                fixed_employer_paise=to_paise(self._er_fixed.text() or "0", field_label="Fixed Employer Amount"),
                is_enabled=self._enabled.isChecked(),
            )
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        self.accept()


class AdvanceScheduleDialog(QDialog):
    """Create a monthly advance recovery schedule for an employee with an outstanding advance."""

    def __init__(self, ctx: AppContext, employees: list[Employee], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self.setWindowTitle("New Monthly Advance Recovery Schedule")
        self.setMinimumWidth(450)

        root = QVBoxLayout(self)
        root.setSpacing(12)
        self._banner = InfoBanner()
        root.addWidget(self._banner)

        form = QFormLayout()
        form.setSpacing(10)

        self._emp = QComboBox()
        for e in employees:
            self._emp.addItem(f"{e.emp_code} — {e.full_name} ({e.department_name})", e.id)
        self._emp.currentIndexChanged.connect(self._update_balance)
        form.addRow("Employee *", self._emp)

        self._bal_lbl = QLabel("—")
        self._bal_lbl.setStyleSheet(f"color: {theme.PRIMARY_PRESSED}; font-weight: 700;")
        form.addRow("Outstanding Balance", self._bal_lbl)

        self._amt = QLineEdit()
        self._amt.setPlaceholderText("Monthly deduction in ₹")
        form.addRow("Monthly Amount (₹) *", self._amt)

        self._eff = QDateEdit()
        self._eff.setCalendarPopup(True)
        self._eff.setDisplayFormat("yyyy-MM-dd")
        self._eff.setDate(QDate.currentDate())
        form.addRow("Effective From *", self._eff)

        self._remarks = QLineEdit()
        form.addRow("Remarks", self._remarks)
        root.addLayout(form)
        self._update_balance()

        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        btns.accepted.connect(self._on_save)
        btns.rejected.connect(self.reject)
        root.addWidget(btns)

    def _update_balance(self) -> None:
        eid = self._emp.currentData()
        if eid is None:
            self._bal_lbl.setText("—")
            return
        try:
            _p, _r, out = self._ctx.advances.get_employee_balance(self._ctx.auth.current_session, int(eid))
            self._bal_lbl.setText(format_inr(out))
        except PayrollProError:
            self._bal_lbl.setText("—")

    def _on_save(self) -> None:
        self._banner.clear()
        eid = self._emp.currentData()
        if eid is None:
            self._banner.set_message("Select an employee.", "warning")
            return
        try:
            self._ctx.payroll.create_advance_schedule(
                self._ctx.auth.current_session,
                employee_id=int(eid),
                monthly_amount_rupees=self._amt.text(),
                effective_from=self._eff.date().toString("yyyy-MM-dd"),
                remarks=self._remarks.text(),
            )
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        self.accept()


class RecordPaymentDialog(QDialog):
    """Record payment date, mode, and reference for a Finalized payroll run."""

    def __init__(
        self,
        ctx: AppContext,
        run: PayrollRun,
        payment_modes: list[MasterItem],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self._run = run
        self.setWindowTitle(f"Record Payment — {run.run_code}")
        self.setMinimumWidth(440)

        root = QVBoxLayout(self)
        root.setSpacing(12)
        self._banner = InfoBanner()
        root.addWidget(self._banner)

        info = QLabel(
            f"<b>{run.run_code}</b> ({run.period_year}-{run.period_month:02d})  •  "
            f"{run.employee_count} employee(s)  •  Net Payable: <b>{format_inr(run.total_net_paise)}</b>"
        )
        root.addWidget(info)

        form = QFormLayout()
        form.setSpacing(10)
        self._date = QDateEdit()
        self._date.setCalendarPopup(True)
        self._date.setDisplayFormat("yyyy-MM-dd")
        self._date.setDate(QDate.currentDate())
        form.addRow("Payment Date *", self._date)

        self._mode = QComboBox()
        for pm in payment_modes:
            if pm.is_active:
                self._mode.addItem(pm.name, pm.id)
        form.addRow("Payment Mode *", self._mode)

        self._ref = QLineEdit()
        self._ref.setPlaceholderText("e.g., SAL-JAN27-BATCH1")
        form.addRow("Payment Reference *", self._ref)
        root.addLayout(form)

        warn = QLabel(
            "Marking as Paid locks this run permanently, marks linked Approved OT as Paid, "
            "and posts advance recoveries into the Employee Financial Ledger."
        )
        warn.setWordWrap(True)
        warn.setStyleSheet(f"color: {theme.WARNING_TEXT}; font-size: 11.5px;")
        root.addWidget(warn)

        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        btns.button(QDialogButtonBox.StandardButton.Ok).setText("Confirm Payment")
        btns.accepted.connect(self._on_ok)
        btns.rejected.connect(self.reject)
        root.addWidget(btns)

    def _on_ok(self) -> None:
        self._banner.clear()
        pm_id = self._mode.currentData()
        if pm_id is None:
            self._banner.set_message("Select an active payment mode.", "warning")
            return
        try:
            self._ctx.payroll.record_payment(
                self._ctx.auth.current_session,
                self._run.id,
                payment_date=self._date.date().toString("yyyy-MM-dd"),
                payment_mode_id=int(pm_id),
                payment_reference=self._ref.text(),
            )
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        self.accept()


class EmployeePayrollDetailDialog(QDialog):
    """Detailed breakdown dialog for a single employee's monthly payroll calculation."""

    def __init__(self, rec: PayrollRecord, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Payroll Detail — {rec.emp_code} ({rec.period_year}-{rec.period_month:02d})")
        self.resize(620, 560)

        root = QVBoxLayout(self)
        root.setSpacing(10)

        hdr = QLabel(
            f"<b>{rec.emp_code} — {rec.employee_name}</b>  •  {rec.department_name}  •  "
            f"{rec.designation}  •  Category: {rec.category_name}"
        )
        root.addWidget(hdr)

        sub = QLabel(
            f"Structure: <b>{rec.salary_structure_code}</b>  |  "
            f"Calendar: {rec.calendar_days}  |  Active: {rec.active_days_in_period}  |  "
            f"Divisor: {rec.divisor_days}  |  Present: {rec.present_days}  |  "
            f"Paid Leave: {rec.paid_leave_days}  |  LOP: {rec.lop_days}  |  Payable: <b>{rec.payable_days}</b>"
        )
        sub.setWordWrap(True)
        sub.setStyleSheet(f"color: {theme.TEXT_SECONDARY}; font-size: 12px;")
        root.addWidget(sub)

        tbl = QTableWidget(0, 2)
        tbl.setHorizontalHeaderLabels(["Component", "Amount"])
        tbl.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        tbl.verticalHeader().setVisible(False)
        rows = [
            ("EARNINGS — Basic Salary", format_inr(rec.basic_paise)),
            ("EARNINGS — HRA", format_inr(rec.hra_paise)),
            ("EARNINGS — Conveyance Allowance", format_inr(rec.conveyance_paise)),
            ("EARNINGS — Other Allowance", format_inr(rec.other_allowance_paise)),
            ("EARNINGS — Special Allowance", format_inr(rec.special_allowance_paise)),
            ("EARNINGS — Other Configured Earnings", format_inr(rec.other_earnings_paise)),
            (f"EARNINGS — Approved Overtime ({format_minutes_hhmm(rec.overtime_minutes)})", format_inr(rec.overtime_paise)),
            ("GROSS EARNINGS", format_inr(rec.gross_earnings_paise)),
            ("DEDUCTION — Employee PF", format_inr(rec.employee_pf_paise)),
            ("DEDUCTION — Employee ESI", format_inr(rec.employee_esi_paise)),
            ("DEDUCTION — Professional Tax", format_inr(rec.employee_pt_paise)),
            (f"DEDUCTION — LOP / Proration ({rec.lop_days} day(s))", format_inr(rec.lop_deduction_paise)),
            ("DEDUCTION — Advance Recovery", format_inr(rec.advance_recovery_paise)),
            ("DEDUCTION — Other Deductions", format_inr(rec.other_deductions_paise)),
            ("TOTAL DEDUCTIONS", format_inr(rec.total_deductions_paise)),
            ("Rounding Adjustment", format_inr(rec.rounding_diff_paise)),
            ("NET SALARY PAYABLE", format_inr(rec.net_salary_paise)),
            ("EMPLOYER (Separate) — PF", format_inr(rec.employer_pf_paise)),
            ("EMPLOYER (Separate) — ESI", format_inr(rec.employer_esi_paise)),
            ("EMPLOYER (Separate) — PT", format_inr(rec.employer_pt_paise)),
        ]
        tbl.setRowCount(len(rows))
        for i, (k, v) in enumerate(rows):
            ki = QTableWidgetItem(k)
            vi = QTableWidgetItem(v)
            vi.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            if k in ("GROSS EARNINGS", "TOTAL DEDUCTIONS", "NET SALARY PAYABLE"):
                f = ki.font()
                f.setBold(True)
                ki.setFont(f)
                vi.setFont(f)
            tbl.setItem(i, 0, ki)
            tbl.setItem(i, 1, vi)
        tbl.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        tbl.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        root.addWidget(tbl, 1)

        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        btns.rejected.connect(self.reject)
        btns.accepted.connect(self.accept)
        root.addWidget(btns)


class PayrollHistoryDialog(QDialog):
    """Audit trail dialog for a payroll run."""

    def __init__(self, run: PayrollRun, history: list[PayrollHistoryEntry], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Payroll Audit History — {run.run_code}")
        self.resize(740, 420)

        root = QVBoxLayout(self)
        root.addWidget(QLabel(f"<b>{run.run_code}</b>  •  {run.period_year}-{run.period_month:02d}  •  Status: {run.status}"))
        tbl = QTableWidget(len(history), 5)
        tbl.setHorizontalHeaderLabels(["Timestamp", "Event", "Transition", "User", "Summary"])
        tbl.setAlternatingRowColors(True)
        tbl.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        tbl.verticalHeader().setVisible(False)
        for i, h in enumerate(history):
            tbl.setItem(i, 0, QTableWidgetItem(format_display_timestamp(h.created_at)))
            tbl.setItem(i, 1, QTableWidgetItem(h.event_type))
            tbl.setItem(i, 2, QTableWidgetItem(f"{h.from_status} → {h.to_status}" if h.to_status else "—"))
            tbl.setItem(i, 3, QTableWidgetItem(h.actor_username))
            tbl.setItem(i, 4, QTableWidgetItem(h.summary))
        hdr = tbl.horizontalHeader()
        for c in (0, 1, 2, 3):
            hdr.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        root.addWidget(tbl, 1)

        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        btns.rejected.connect(self.reject)
        btns.accepted.connect(self.accept)
        root.addWidget(btns)
