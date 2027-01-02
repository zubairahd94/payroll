"""Phase 5 Monthly Payroll Processing, Validations & Workflow page."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from payroll_pro.exceptions import PayrollProError
from payroll_pro.models import (
    EmployeeFilter,
    PayrollRecord,
    PayrollRun,
    PayrollValidationIssue,
)
from payroll_pro.money import format_inr, paise_to_input_str
from payroll_pro.security.permissions import Permission
from payroll_pro.services.container import AppContext
from payroll_pro.ui.dialogs.payroll_dialogs import (
    EmployeePayrollDetailDialog,
    GeneratePayrollDialog,
    PayrollHistoryDialog,
    RecordPaymentDialog,
)
from payroll_pro.ui.widgets import InfoBanner, PageHeader, make_badge, make_card


class PayrollProcessingPage(QWidget):
    """Generate, preview, validate, recalculate, approve, finalize, pay, and reopen monthly payroll."""

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self._runs: list[PayrollRun] = []
        self._selected_run: PayrollRun | None = None
        self._records: list[PayrollRecord] = []
        self._validations: list[PayrollValidationIssue] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(12)

        header = PageHeader(
            "Monthly Payroll Processing",
            "Draft → Calculated → Pending Approval → Approved → Finalized → Paid (controlled reopening with reason).",
        )
        self._gen_btn = QPushButton("Generate Payroll Run")
        self._gen_btn.setProperty("variant", "primary")
        self._gen_btn.clicked.connect(self._on_generate)
        header.actions_layout.addWidget(self._gen_btn)
        root.addWidget(header)

        self._banner = InfoBanner()
        root.addWidget(self._banner)

        # Runs table card
        run_card = make_card()
        rl = QVBoxLayout(run_card)
        rl.setContentsMargins(14, 10, 14, 10)
        rl.setSpacing(8)

        wf_bar = QHBoxLayout()
        self._recalc_btn = QPushButton("Recalculate")
        self._recalc_btn.clicked.connect(self._on_recalc)
        self._submit_btn = QPushButton("Submit for Approval")
        self._submit_btn.clicked.connect(self._on_submit)
        self._approve_btn = QPushButton("Approve")
        self._approve_btn.clicked.connect(self._on_approve)
        self._finalize_btn = QPushButton("Finalize && Lock")
        self._finalize_btn.clicked.connect(self._on_finalize)
        self._pay_btn = QPushButton("Record Payment")
        self._pay_btn.clicked.connect(self._on_pay)
        self._reopen_btn = QPushButton("Reopen")
        self._reopen_btn.clicked.connect(self._on_reopen)
        self._hist_btn = QPushButton("History")
        self._hist_btn.clicked.connect(self._on_history)
        ref_btn = QPushButton("Refresh")
        ref_btn.clicked.connect(self.refresh)

        for b in (
            self._recalc_btn, self._submit_btn, self._approve_btn,
            self._finalize_btn, self._pay_btn, self._reopen_btn, self._hist_btn,
        ):
            wf_bar.addWidget(b)
        wf_bar.addStretch()
        wf_bar.addWidget(ref_btn)
        rl.addLayout(wf_bar)

        self._runs_table = QTableWidget(0, 10)
        self._runs_table.setHorizontalHeaderLabels([
            "Run Code", "Period", "Scope", "Status", "Emp", "Gross", "Deductions", "Net Payable", "Errors", "Warnings",
        ])
        self._runs_table.setAlternatingRowColors(True)
        self._runs_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._runs_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._runs_table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self._runs_table.verticalHeader().setVisible(False)
        self._runs_table.setMaximumHeight(200)
        self._runs_table.itemSelectionChanged.connect(self._on_run_selected)
        rh = self._runs_table.horizontalHeader()
        for c in (0, 1, 3, 4, 5, 6, 7, 8, 9):
            rh.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        rh.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        rl.addWidget(self._runs_table)
        root.addWidget(run_card)

        # KPI badges for selected run (persistent labels prevent deleteLater repaint glitches)
        self._kpi_row = QHBoxLayout()
        self._kpi_row.setSpacing(8)
        self._kpi_status = make_badge("Status: —", "info")
        self._kpi_gross = make_badge("Gross: ₹0.00", "neutral")
        self._kpi_ded = make_badge("Deductions: ₹0.00", "neutral")
        self._kpi_net = make_badge("Net: ₹0.00", "success")
        self._kpi_er = make_badge("Employer Contrib: ₹0.00", "warning")
        for b in (self._kpi_status, self._kpi_gross, self._kpi_ded, self._kpi_net, self._kpi_er):
            self._kpi_row.addWidget(b)
        self._kpi_row.addStretch()
        root.addLayout(self._kpi_row)

        # Detail tabs
        self._tabs = QTabWidget()
        root.addWidget(self._tabs, 1)

        # Tab 1: Employee preview
        p_card = make_card()
        pl = QVBoxLayout(p_card)
        pl.setContentsMargins(14, 10, 14, 10)
        pl.setSpacing(8)

        p_bar = QHBoxLayout()
        self._detail_btn = QPushButton("View Breakdown")
        self._detail_btn.clicked.connect(self._on_view_detail)
        self._adv_adj_btn = QPushButton("Adjust Advance Recovery")
        self._adv_adj_btn.clicked.connect(self._on_adjust_advance)
        p_bar.addWidget(self._detail_btn)
        p_bar.addWidget(self._adv_adj_btn)
        p_bar.addStretch()
        pl.addLayout(p_bar)

        self._rec_table = QTableWidget(0, 11)
        self._rec_table.setHorizontalHeaderLabels([
            "Emp ID", "Employee", "Department", "Payable/Div", "Gross", "OT",
            "Statutory", "LOP Ded", "Adv Rec", "Total Ded", "Net Salary",
        ])
        self._rec_table.setAlternatingRowColors(True)
        self._rec_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._rec_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._rec_table.verticalHeader().setVisible(False)
        self._rec_table.doubleClicked.connect(self._on_view_detail)
        pch = self._rec_table.horizontalHeader()
        for c in range(11):
            pch.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        pch.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        pch.setMinimumSectionSize(72)
        pl.addWidget(self._rec_table, 1)
        self._tabs.addTab(p_card, "Employee Payroll Preview")

        # Tab 2: Validations
        v_card = make_card()
        vl = QVBoxLayout(v_card)
        vl.setContentsMargins(14, 10, 14, 10)
        vl.setSpacing(8)

        v_bar = QHBoxLayout()
        self._override_btn = QPushButton("Override Selected Warning")
        self._override_btn.clicked.connect(self._on_override_warning)
        v_bar.addWidget(self._override_btn)
        v_bar.addStretch()
        vl.addLayout(v_bar)

        self._val_table = QTableWidget(0, 5)
        self._val_table.setHorizontalHeaderLabels(["Severity", "Emp ID", "Code", "Message", "Override Status"])
        self._val_table.setAlternatingRowColors(True)
        self._val_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._val_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._val_table.verticalHeader().setVisible(False)
        vh = self._val_table.horizontalHeader()
        for c in (0, 1, 2, 4):
            vh.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        vh.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        vl.addWidget(self._val_table, 1)
        self._tabs.addTab(v_card, "Validations (Errors && Warnings)")

    def refresh(self) -> None:
        self._banner.clear()
        session = self._ctx.auth.current_session
        if session is None:
            return
        can_prep = session.has_permission(Permission.PAYROLL_PREPARE)
        can_fin = session.has_permission(Permission.PAYROLL_FINALIZE)
        can_reopen = session.has_permission(Permission.PAYROLL_REOPEN)
        self._gen_btn.setEnabled(can_prep)
        self._recalc_btn.setEnabled(can_prep)
        self._submit_btn.setEnabled(can_prep)
        self._approve_btn.setEnabled(can_fin)
        self._finalize_btn.setEnabled(can_fin)
        self._pay_btn.setEnabled(can_fin)
        self._adv_adj_btn.setEnabled(can_fin)
        self._override_btn.setEnabled(can_fin)
        self._reopen_btn.setEnabled(can_reopen)

        prev_id = self._selected_run.id if self._selected_run else None
        try:
            self._runs = self._ctx.payroll.list_runs(session)
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return

        self._runs_table.blockSignals(True)
        self._runs_table.setRowCount(len(self._runs))
        restore_row = 0
        for i, r in enumerate(self._runs):
            if r.id == prev_id:
                restore_row = i
            self._runs_table.setItem(i, 0, QTableWidgetItem(r.run_code))
            self._runs_table.setItem(i, 1, QTableWidgetItem(f"{r.period_year}-{r.period_month:02d}"))
            self._runs_table.setItem(i, 2, QTableWidgetItem(r.department_name))
            st = QTableWidgetItem(r.status)
            if r.status in ("Finalized", "Paid"):
                st.setForeground(Qt.GlobalColor.darkGreen)
            elif r.status == "Reopened":
                st.setForeground(Qt.GlobalColor.darkYellow)
            self._runs_table.setItem(i, 3, st)
            self._runs_table.setItem(i, 4, QTableWidgetItem(str(r.employee_count)))
            for col, amt in ((5, r.total_gross_paise), (6, r.total_deductions_paise), (7, r.total_net_paise)):
                it = QTableWidgetItem(format_inr(amt))
                it.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self._runs_table.setItem(i, col, it)
            ei = QTableWidgetItem(str(r.error_count))
            if r.error_count > 0:
                ei.setForeground(Qt.GlobalColor.red)
            self._runs_table.setItem(i, 8, ei)
            self._runs_table.setItem(i, 9, QTableWidgetItem(str(r.warning_count)))

        if self._runs:
            self._runs_table.selectRow(restore_row)
            self._runs_table.blockSignals(False)
            self._load_run_details(self._runs[restore_row])
        else:
            self._runs_table.blockSignals(False)
            self._selected_run = None
            self._records = []
            self._validations = []
            self._rec_table.setRowCount(0)
            self._val_table.setRowCount(0)
            self._kpi_status.setText("Status: —")
            self._kpi_gross.setText("Gross: ₹0.00")
            self._kpi_ded.setText("Deductions: ₹0.00")
            self._kpi_net.setText("Net: ₹0.00")
            self._kpi_er.setText("Employer Contrib: ₹0.00")

    def _on_run_selected(self) -> None:
        row = self._runs_table.currentRow()
        if 0 <= row < len(self._runs):
            self._load_run_details(self._runs[row])

    def _load_run_details(self, run: PayrollRun) -> None:
        self._selected_run = run
        session = self._ctx.auth.current_session
        if session is None:
            return
        try:
            self._records = self._ctx.payroll.list_records(session, run_id=run.id)
            self._validations = self._ctx.payroll.list_validations(session, run.id)
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return

        er_tot = run.total_employer_pf_paise + run.total_employer_esi_paise + run.total_employer_pt_paise
        self._kpi_status.setText(f"Status: {run.status}")
        self._kpi_gross.setText(f"Gross: {format_inr(run.total_gross_paise)}")
        self._kpi_ded.setText(f"Deductions: {format_inr(run.total_deductions_paise)}")
        self._kpi_net.setText(f"Net: {format_inr(run.total_net_paise)}")
        self._kpi_er.setText(f"Employer Contrib: {format_inr(er_tot)}")

        self._rec_table.setRowCount(len(self._records))
        for i, p in enumerate(self._records):
            stat_emp = p.employee_pf_paise + p.employee_esi_paise + p.employee_pt_paise
            self._rec_table.setItem(i, 0, QTableWidgetItem(p.emp_code))
            self._rec_table.setItem(i, 1, QTableWidgetItem(p.employee_name))
            self._rec_table.setItem(i, 2, QTableWidgetItem(p.department_name))
            self._rec_table.setItem(i, 3, QTableWidgetItem(f"{p.payable_days}/{p.divisor_days}"))
            for col, amt in (
                (4, p.gross_earnings_paise), (5, p.overtime_paise), (6, stat_emp),
                (7, p.lop_deduction_paise), (8, p.advance_recovery_paise),
                (9, p.total_deductions_paise), (10, p.net_salary_paise),
            ):
                it = QTableWidgetItem(format_inr(amt))
                it.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                if col == 10 and amt < 0:
                    it.setForeground(Qt.GlobalColor.red)
                self._rec_table.setItem(i, col, it)

        self._val_table.setRowCount(len(self._validations))
        for i, v in enumerate(self._validations):
            si = QTableWidgetItem(v.severity)
            si.setForeground(Qt.GlobalColor.red if v.severity == "ERROR" else Qt.GlobalColor.darkYellow)
            self._val_table.setItem(i, 0, si)
            self._val_table.setItem(i, 1, QTableWidgetItem(v.emp_code))
            self._val_table.setItem(i, 2, QTableWidgetItem(v.code))
            self._val_table.setItem(i, 3, QTableWidgetItem(v.message))
            ov_txt = f"Overridden ({v.override_remarks})" if v.is_overridden else "Active"
            self._val_table.setItem(i, 4, QTableWidgetItem(ov_txt))

    def _on_generate(self) -> None:
        session = self._ctx.auth.current_session
        if session is None:
            return
        try:
            s = self._ctx.payroll.get_settings(session)
            depts = self._ctx.masters.list_departments(session)
            emps, _ = self._ctx.employees.query_employees(session, EmployeeFilter(limit=10000))
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        dlg = GeneratePayrollDialog(self._ctx, depts, emps, s.payroll_year, s.payroll_month, parent=self)
        if dlg.exec() == GeneratePayrollDialog.DialogCode.Accepted and dlg.created_run:
            self._selected_run = dlg.created_run
            self.refresh()
            self._banner.set_message(
                f"Generated {dlg.created_run.run_code} ({dlg.created_run.employee_count} employees).", "success"
            )

    def _on_recalc(self) -> None:
        if not self._selected_run:
            return
        try:
            updated = self._ctx.payroll.recalculate_run(self._ctx.auth.current_session, self._selected_run.id)
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        self.refresh()
        self._banner.set_message(f"Recalculated {updated.run_code}.", "success")

    def _on_submit(self) -> None:
        if not self._selected_run:
            return
        try:
            updated = self._ctx.payroll.submit_for_approval(self._ctx.auth.current_session, self._selected_run.id)
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        self.refresh()
        self._banner.set_message(f"{updated.run_code} submitted for approval.", "success")

    def _on_approve(self) -> None:
        if not self._selected_run:
            return
        remarks, ok = QInputDialog.getText(self, "Approve Payroll", f"Remarks for {self._selected_run.run_code} (optional):")
        if not ok:
            return
        try:
            updated = self._ctx.payroll.approve_run(self._ctx.auth.current_session, self._selected_run.id, remarks)
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        self.refresh()
        self._banner.set_message(f"{updated.run_code} approved.", "success")

    def _on_finalize(self) -> None:
        if not self._selected_run:
            return
        if (
            QMessageBox.question(
                self, "Finalize & Lock Payroll",
                f"Finalize and lock {self._selected_run.run_code}? Silent edits will be blocked afterwards.",
            )
            != QMessageBox.StandardButton.Yes
        ):
            return
        try:
            updated = self._ctx.payroll.finalize_run(self._ctx.auth.current_session, self._selected_run.id)
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        self.refresh()
        self._banner.set_message(f"{updated.run_code} finalized and locked.", "success")

    def _on_pay(self) -> None:
        if not self._selected_run:
            return
        try:
            modes = self._ctx.masters.list_payment_modes(self._ctx.auth.current_session)
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        if RecordPaymentDialog(self._ctx, self._selected_run, modes, parent=self).exec() == RecordPaymentDialog.DialogCode.Accepted:
            self.refresh()
            self._banner.set_message(f"Payment recorded for {self._selected_run.run_code}.", "success")

    def _on_reopen(self) -> None:
        if not self._selected_run:
            return
        reason, ok = QInputDialog.getText(self, "Reopen Payroll", f"Mandatory reason to reopen {self._selected_run.run_code}:")
        if not ok:
            return
        try:
            updated = self._ctx.payroll.reopen_run(self._ctx.auth.current_session, self._selected_run.id, reason)
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        self.refresh()
        self._banner.set_message(f"{updated.run_code} reopened for controlled correction.", "warning")

    def _on_history(self) -> None:
        if not self._selected_run:
            return
        hist = self._ctx.payroll.list_history(self._ctx.auth.current_session, self._selected_run.id)
        PayrollHistoryDialog(self._selected_run, hist, parent=self).exec()

    def _on_view_detail(self) -> None:
        row = self._rec_table.currentRow()
        if 0 <= row < len(self._records):
            EmployeePayrollDetailDialog(self._records[row], parent=self).exec()

    def _on_adjust_advance(self) -> None:
        row = self._rec_table.currentRow()
        if not (0 <= row < len(self._records)):
            self._banner.set_message("Select an employee row first.", "warning")
            return
        rec = self._records[row]
        amt, ok = QInputDialog.getText(
            self, "Adjust Advance Recovery",
            f"Advance recovery amount (₹) for {rec.emp_code} ({rec.employee_name}):",
            text=paise_to_input_str(rec.advance_recovery_paise),
        )
        if not ok:
            return
        reason, ok2 = QInputDialog.getText(self, "Adjustment Reason", "Reason for manual adjustment:")
        if not ok2:
            return
        try:
            self._ctx.payroll.set_manual_advance_recovery(self._ctx.auth.current_session, rec.id, amt, reason)
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        self.refresh()
        self._banner.set_message(f"Updated advance recovery for {rec.emp_code}.", "success")

    def _on_override_warning(self) -> None:
        row = self._val_table.currentRow()
        if not (0 <= row < len(self._validations)):
            self._banner.set_message("Select a validation warning row first.", "warning")
            return
        v = self._validations[row]
        remarks, ok = QInputDialog.getText(self, "Override Warning", f"Remarks to override '{v.code}' ({v.emp_code}):")
        if not ok:
            return
        try:
            self._ctx.payroll.override_warning(self._ctx.auth.current_session, v.id, remarks)
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        self.refresh()
        self._banner.set_message(f"Warning {v.code} overridden.", "success")
