"""Phase 5 Payroll Settings & Statutory Configuration page (Admin-configured, no hardcoded rates)."""

from __future__ import annotations

from datetime import date

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from payroll_pro.exceptions import PayrollProError
from payroll_pro.models import PayrollStatutoryConfig
from payroll_pro.money import format_inr
from payroll_pro.security.permissions import Permission
from payroll_pro.services.container import AppContext
from payroll_pro.services.payroll_service import CALC_METHODS, ROUNDING_MODES
from payroll_pro.time_utils import format_display_timestamp
from payroll_pro.ui import theme
from payroll_pro.ui.dialogs.payroll_dialogs import StatutoryConfigDialog
from payroll_pro.ui.widgets import InfoBanner, PageHeader, make_card


class PayrollSettingsPage(QWidget):
    """Configure monthly payroll policy and effective-dated Employee/Employer statutory rules."""

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self._configs: list[PayrollStatutoryConfig] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        root.addWidget(
            PageHeader(
                "Payroll Settings & Statutory Rules",
                "Configure proration method, rounding, cut-off date, default payment mode, and Employee/Employer PF, ESI & PT rules.",
            )
        )

        self._banner = InfoBanner()
        root.addWidget(self._banner)

        self._tabs = QTabWidget()
        root.addWidget(self._tabs, 1)

        # Tab 1: General payroll settings
        s_card = make_card()
        sl = QVBoxLayout(s_card)
        sl.setContentsMargins(20, 16, 20, 16)
        sl.setSpacing(12)

        form = QFormLayout()
        form.setSpacing(10)

        self._month = QComboBox()
        for m in range(1, 13):
            self._month.addItem(date(2000, m, 1).strftime("%B"), m)
        form.addRow("Default Payroll Month", self._month)

        self._year = QSpinBox()
        self._year.setRange(2000, 2100)
        form.addRow("Default Payroll Year", self._year)

        self._method = QComboBox()
        self._method.addItems(list(CALC_METHODS))
        form.addRow("Salary Calculation Method", self._method)

        self._std_days = QSpinBox()
        self._std_days.setRange(0, 31)
        self._std_days.setSuffix(" day(s)  (used for FIXED_DAYS)")
        form.addRow("Standard Monthly Working Days", self._std_days)

        self._rounding = QComboBox()
        self._rounding.addItems(list(ROUNDING_MODES))
        form.addRow("Net Salary Rounding Rule", self._rounding)

        self._cutoff = QSpinBox()
        self._cutoff.setRange(0, 31)
        self._cutoff.setSuffix(" (0 = disabled)")
        form.addRow("Salary Cut-Off Day of Month", self._cutoff)

        self._pay_mode = QComboBox()
        form.addRow("Default Payment Mode", self._pay_mode)

        self._req_approval = QCheckBox("Require approval workflow before finalization")
        self._auto_ot = QCheckBox("Automatically include Approved Phase 4 overtime")
        self._auto_adv = QCheckBox("Automatically apply approved advance recovery schedules")
        form.addRow("Workflow Options", self._req_approval)
        form.addRow("", self._auto_ot)
        form.addRow("", self._auto_adv)
        sl.addLayout(form)

        btn_row = QHBoxLayout()
        self._save_btn = QPushButton("Save Payroll Settings")
        self._save_btn.setProperty("variant", "primary")
        self._save_btn.clicked.connect(self._on_save_settings)
        btn_row.addWidget(self._save_btn)
        self._ro_lbl = QLabel("Only Administrators can modify payroll settings and statutory rules.")
        self._ro_lbl.setStyleSheet(f"color: {theme.TEXT_MUTED}; font-size: 12px;")
        btn_row.addWidget(self._ro_lbl)
        btn_row.addStretch()
        sl.addLayout(btn_row)
        sl.addStretch()
        self._tabs.addTab(s_card, "Payroll Policy")

        # Tab 2: Statutory rules (Employee & Employer separate)
        st_card = make_card()
        stl = QVBoxLayout(st_card)
        stl.setContentsMargins(14, 12, 14, 12)
        stl.setSpacing(10)

        note = QLabel(
            "Statutory rules start disabled at 0.00% / ₹0.00 (no hardcoded rates or ceilings). "
            "Employer contributions are tracked separately from employee deductions."
        )
        note.setWordWrap(True)
        note.setStyleSheet(
            f"background: {theme.PRIMARY_SOFT}; color: {theme.PRIMARY_PRESSED}; "
            f"border: 1px solid {theme.PRIMARY_BORDER}; border-radius: 7px; padding: 8px 12px; font-size: 12px;"
        )
        stl.addWidget(note)

        st_bar = QHBoxLayout()
        self._add_stat_btn = QPushButton("Add Effective-Dated Version")
        self._add_stat_btn.setProperty("variant", "primary")
        self._add_stat_btn.clicked.connect(self._on_add_stat)
        self._edit_stat_btn = QPushButton("Edit Selected")
        self._edit_stat_btn.clicked.connect(self._on_edit_stat)
        st_bar.addWidget(self._add_stat_btn)
        st_bar.addWidget(self._edit_stat_btn)
        st_bar.addStretch()
        stl.addLayout(st_bar)

        self._stat_table = QTableWidget(0, 10)
        self._stat_table.setHorizontalHeaderLabels([
            "Rule", "Effective From", "Basis", "Eligible Categories", "Wage Ceiling",
            "Emp Rate %", "Er Rate %", "Fixed Emp", "Fixed Er", "Status",
        ])
        self._stat_table.setAlternatingRowColors(True)
        self._stat_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._stat_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._stat_table.verticalHeader().setVisible(False)
        self._stat_table.doubleClicked.connect(self._on_edit_stat)
        sh = self._stat_table.horizontalHeader()
        for c in (0, 1, 2, 4, 5, 6, 7, 8, 9):
            sh.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        sh.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        stl.addWidget(self._stat_table, 1)
        self._tabs.addTab(st_card, "Statutory Rules (PF / ESI / PT)")

        # Tab 3: Statutory change history
        h_card = make_card()
        hl = QVBoxLayout(h_card)
        hl.setContentsMargins(14, 12, 14, 12)
        self._hist_table = QTableWidget(0, 4)
        self._hist_table.setHorizontalHeaderLabels(["Timestamp", "Rule", "Updated By", "Configuration Snapshot"])
        self._hist_table.setAlternatingRowColors(True)
        self._hist_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._hist_table.verticalHeader().setVisible(False)
        hh = self._hist_table.horizontalHeader()
        for c in (0, 1, 2):
            hh.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        hh.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        hl.addWidget(self._hist_table, 1)
        self._tabs.addTab(h_card, "Statutory History")

    def refresh(self) -> None:
        self._banner.clear()
        session = self._ctx.auth.current_session
        if session is None:
            return
        can_edit = session.has_permission(Permission.PAYROLL_SETTINGS_MANAGE)
        self._save_btn.setEnabled(can_edit)
        self._add_stat_btn.setEnabled(can_edit)
        self._edit_stat_btn.setEnabled(can_edit)
        self._ro_lbl.setVisible(not can_edit)
        for w in (
            self._month, self._year, self._method, self._std_days, self._rounding,
            self._cutoff, self._pay_mode, self._req_approval, self._auto_ot, self._auto_adv,
        ):
            w.setEnabled(can_edit)

        try:
            s = self._ctx.payroll.get_settings(session)
            modes = self._ctx.masters.list_payment_modes(session)
            self._configs = self._ctx.payroll.list_statutory_configs(session)
            hist = self._ctx.payroll.list_statutory_history(session)
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return

        self._month.setCurrentIndex(max(0, s.payroll_month - 1))
        self._year.setValue(s.payroll_year)
        self._method.setCurrentText(s.calc_method)
        self._std_days.setValue(s.standard_working_days)
        self._rounding.setCurrentText(s.rounding_mode)
        self._cutoff.setValue(s.cutoff_day)

        self._pay_mode.clear()
        self._pay_mode.addItem("(None)", None)
        for pm in modes:
            if pm.is_active:
                self._pay_mode.addItem(pm.name, pm.id)
        idx = self._pay_mode.findData(s.default_payment_mode_id)
        if idx >= 0:
            self._pay_mode.setCurrentIndex(idx)

        self._req_approval.setChecked(s.require_approval)
        self._auto_ot.setChecked(s.auto_include_approved_ot)
        self._auto_adv.setChecked(s.auto_apply_advance_schedule)

        self._stat_table.setRowCount(len(self._configs))
        for i, c in enumerate(self._configs):
            self._stat_table.setItem(i, 0, QTableWidgetItem(c.rule_code))
            self._stat_table.setItem(i, 1, QTableWidgetItem(c.effective_from))
            self._stat_table.setItem(i, 2, QTableWidgetItem(c.calc_basis))
            self._stat_table.setItem(i, 3, QTableWidgetItem(", ".join(c.eligible_categories) or "None"))
            self._stat_table.setItem(i, 4, QTableWidgetItem(format_inr(c.wage_ceiling_paise) if c.wage_ceiling_paise else "No limit"))
            self._stat_table.setItem(i, 5, QTableWidgetItem(f"{c.employee_rate_percent}%"))
            self._stat_table.setItem(i, 6, QTableWidgetItem(f"{c.employer_rate_percent}%"))
            self._stat_table.setItem(i, 7, QTableWidgetItem(format_inr(c.fixed_employee_paise)))
            self._stat_table.setItem(i, 8, QTableWidgetItem(format_inr(c.fixed_employer_paise)))
            st = QTableWidgetItem("Enabled" if c.is_enabled else "Disabled")
            st.setForeground(Qt.GlobalColor.darkGreen if c.is_enabled else Qt.GlobalColor.gray)
            self._stat_table.setItem(i, 9, st)

        self._hist_table.setRowCount(len(hist))
        for i, h in enumerate(hist):
            self._hist_table.setItem(i, 0, QTableWidgetItem(format_display_timestamp(h.created_at)))
            self._hist_table.setItem(i, 1, QTableWidgetItem(h.rule_code))
            self._hist_table.setItem(i, 2, QTableWidgetItem(h.actor_username))
            self._hist_table.setItem(i, 3, QTableWidgetItem(str(h.snapshot)))

    def _on_save_settings(self) -> None:
        self._banner.clear()
        pm_id = self._pay_mode.currentData()
        try:
            self._ctx.payroll.update_settings(
                self._ctx.auth.current_session,
                payroll_month=int(self._month.currentData()),
                payroll_year=self._year.value(),
                calc_method=self._method.currentText(),
                standard_working_days=self._std_days.value(),
                rounding_mode=self._rounding.currentText(),
                cutoff_day=self._cutoff.value(),
                default_payment_mode_id=int(pm_id) if pm_id is not None else None,
                require_approval=self._req_approval.isChecked(),
                auto_include_approved_ot=self._auto_ot.isChecked(),
                auto_apply_advance_schedule=self._auto_adv.isChecked(),
            )
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        self._banner.set_message("Payroll settings saved.", "success")
        self.refresh()

    def _on_add_stat(self) -> None:
        session = self._ctx.auth.current_session
        if session is None:
            return
        cats = self._ctx.masters.list_categories(session)
        if StatutoryConfigDialog(self._ctx, cats, parent=self).exec() == StatutoryConfigDialog.DialogCode.Accepted:
            self.refresh()
            self._banner.set_message("Statutory rule saved and logged to history.", "success")

    def _on_edit_stat(self) -> None:
        session = self._ctx.auth.current_session
        if not session or not session.has_permission(Permission.PAYROLL_SETTINGS_MANAGE):
            return
        row = self._stat_table.currentRow()
        if not (0 <= row < len(self._configs)):
            self._banner.set_message("Select a statutory rule row to edit.", "warning")
            return
        cats = self._ctx.masters.list_categories(session)
        if StatutoryConfigDialog(self._ctx, cats, cfg=self._configs[row], parent=self).exec() == StatutoryConfigDialog.DialogCode.Accepted:
            self.refresh()
            self._banner.set_message("Statutory rule updated.", "success")
