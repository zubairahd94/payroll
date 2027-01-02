"""Salary Structure Master page: Employee Salaries, Configurable Components & Statutory Rules."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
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
    SalaryComponent,
    SalaryStructure,
    StatutoryRule,
)
from payroll_pro.money import format_inr
from payroll_pro.security.permissions import Permission
from payroll_pro.services.container import AppContext
from payroll_pro.ui import theme
from payroll_pro.ui.dialogs.salary_dialogs import (
    SalaryComponentDialog,
    SalaryHistoryDialog,
    SalaryStructureDialog,
    StatutoryRuleDialog,
)
from payroll_pro.ui.widgets import InfoBanner, PageHeader


class SalaryStructurePage(QWidget):
    """Tabbed page for Employee Salary Structures, Salary Components, and Statutory Rules."""

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self._structures: list[SalaryStructure] = []
        self._components: list[SalaryComponent] = []
        self._rules: list[StatutoryRule] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        root.addWidget(
            PageHeader(
                "Salary Structure Master",
                "Assign versioned employee salary breakdowns, configure components, and manage statutory rules separately.",
            )
        )

        self._banner = InfoBanner()
        root.addWidget(self._banner)

        self._tabs = QTabWidget()
        self._tabs.addTab(self._build_salaries_tab(), "Employee Salaries")
        self._tabs.addTab(self._build_components_tab(), "Salary Components")
        self._tabs.addTab(self._build_rules_tab(), "Statutory Rules (Configurable)")
        self._tabs.currentChanged.connect(lambda _i: self.refresh())
        root.addWidget(self._tabs, 1)

    def _can_manage(self) -> bool:
        s = self._ctx.auth.current_session
        return s is not None and s.has_permission(Permission.SALARY_MANAGE)

    # ---- Tab 1: Employee Salaries ----
    def _build_salaries_tab(self) -> QWidget:
        w = QWidget()
        vl = QVBoxLayout(w)
        vl.setContentsMargins(16, 14, 16, 14)
        vl.setSpacing(10)

        tb = QHBoxLayout()
        tb.setSpacing(8)
        self._search = QLineEdit()
        self._search.setPlaceholderText("Search employee ID, name, or structure ID...")
        self._search.setClearButtonEnabled(True)
        self._search.returnPressed.connect(self._load_structures)
        tb.addWidget(self._search, 2)

        self._dept_filter = QComboBox()
        self._dept_filter.addItem("All Departments", None)
        self._dept_filter.currentIndexChanged.connect(self._load_structures)
        tb.addWidget(self._dept_filter, 1)

        ref_btn = QPushButton("Refresh")
        ref_btn.clicked.connect(self.refresh)
        tb.addWidget(ref_btn)

        self._assign_btn = QPushButton("+ Assign Salary")
        self._assign_btn.setProperty("variant", "primary")
        self._assign_btn.clicked.connect(self._on_assign)
        tb.addWidget(self._assign_btn)
        vl.addLayout(tb)

        self._sal_table = QTableWidget(0, 8)
        self._sal_table.setHorizontalHeaderLabels(
            ["Structure ID", "Emp ID", "Employee Name", "Department", "Effective Date", "Gross (₹)", "Deductions (₹)", "Net (₹)"]
        )
        self._sal_table.setAlternatingRowColors(True)
        self._sal_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._sal_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._sal_table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self._sal_table.verticalHeader().setVisible(False)
        self._sal_table.itemSelectionChanged.connect(self._update_sal_buttons)
        self._sal_table.doubleClicked.connect(self._on_history)
        hdr = self._sal_table.horizontalHeader()
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        for c in (0, 1, 3, 4, 5, 6, 7):
            hdr.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        vl.addWidget(self._sal_table, 1)

        foot = QHBoxLayout()
        self._sal_count = QLabel("0 structures")
        self._sal_count.setStyleSheet(f"font-size: 12px; color: {theme.TEXT_MUTED};")
        foot.addWidget(self._sal_count)
        foot.addStretch()
        self._hist_btn = QPushButton("View Breakdown && History")
        self._hist_btn.clicked.connect(self._on_history)
        self._edit_sal_btn = QPushButton("Edit (New Version)")
        self._edit_sal_btn.clicked.connect(self._on_edit_structure)
        foot.addWidget(self._hist_btn)
        foot.addWidget(self._edit_sal_btn)
        vl.addLayout(foot)
        return w

    # ---- Tab 2: Configurable Salary Components ----
    def _build_components_tab(self) -> QWidget:
        w = QWidget()
        vl = QVBoxLayout(w)
        vl.setContentsMargins(16, 14, 16, 14)
        vl.setSpacing(10)

        tb = QHBoxLayout()
        note = QLabel("Configure Earnings and Deductions available in salary structures and revisions.")
        note.setStyleSheet(f"font-size: 12px; color: {theme.TEXT_SECONDARY};")
        tb.addWidget(note, 1)
        self._add_comp_btn = QPushButton("+ Add Component")
        self._add_comp_btn.setProperty("variant", "primary")
        self._add_comp_btn.clicked.connect(self._on_add_component)
        tb.addWidget(self._add_comp_btn)
        vl.addLayout(tb)

        self._comp_table = QTableWidget(0, 6)
        self._comp_table.setHorizontalHeaderLabels(
            ["Code", "Component Name", "Type", "Category", "Order", "Status"]
        )
        self._comp_table.setAlternatingRowColors(True)
        self._comp_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._comp_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._comp_table.verticalHeader().setVisible(False)
        self._comp_table.itemSelectionChanged.connect(self._update_comp_buttons)
        hdr = self._comp_table.horizontalHeader()
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        for c in (0, 2, 3, 4, 5):
            hdr.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        vl.addWidget(self._comp_table, 1)

        foot = QHBoxLayout()
        foot.addStretch()
        self._edit_comp_btn = QPushButton("Edit Component")
        self._edit_comp_btn.clicked.connect(self._on_edit_component)
        foot.addWidget(self._edit_comp_btn)
        vl.addLayout(foot)
        return w

    # ---- Tab 3: Configurable Statutory Rules ----
    def _build_rules_tab(self) -> QWidget:
        w = QWidget()
        vl = QVBoxLayout(w)
        vl.setContentsMargins(16, 14, 16, 14)
        vl.setSpacing(10)

        note = QLabel(
            "Statutory deduction rules are NOT hardcoded. All rules start disabled at 0.00% until explicitly "
            "configured by an Administrator or Payroll Manager, and are stored separately from manual deductions."
        )
        note.setWordWrap(True)
        note.setStyleSheet(f"font-size: 12px; color: {theme.TEXT_SECONDARY};")
        vl.addWidget(note)

        self._rule_table = QTableWidget(0, 6)
        self._rule_table.setHorizontalHeaderLabels(
            ["Code", "Rule Name", "Basis", "Rate (%)", "Wage Ceiling / Fixed (₹)", "Enabled"]
        )
        self._rule_table.setAlternatingRowColors(True)
        self._rule_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._rule_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._rule_table.verticalHeader().setVisible(False)
        self._rule_table.itemSelectionChanged.connect(self._update_rule_buttons)
        hdr = self._rule_table.horizontalHeader()
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        for c in (0, 2, 3, 4, 5):
            hdr.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        vl.addWidget(self._rule_table, 1)

        foot = QHBoxLayout()
        foot.addStretch()
        self._edit_rule_btn = QPushButton("Configure Selected Rule")
        self._edit_rule_btn.setProperty("variant", "primary")
        self._edit_rule_btn.clicked.connect(self._on_edit_rule)
        foot.addWidget(self._edit_rule_btn)
        vl.addLayout(foot)
        return w

    def refresh(self) -> None:
        self._banner.clear()
        session = self._ctx.auth.current_session
        if session is None:
            return
        can_manage = self._can_manage()
        self._assign_btn.setVisible(can_manage)
        self._add_comp_btn.setVisible(can_manage)
        self._edit_sal_btn.setVisible(can_manage)
        self._edit_comp_btn.setVisible(can_manage)
        self._edit_rule_btn.setVisible(can_manage)

        try:
            depts = self._ctx.masters.list_departments(session)
            cur_d = self._dept_filter.currentData()
            self._dept_filter.blockSignals(True)
            self._dept_filter.clear()
            self._dept_filter.addItem("All Departments", None)
            for d in depts:
                self._dept_filter.addItem(d.name, d.id)
            self._dept_filter.setCurrentIndex(max(0, self._dept_filter.findData(cur_d)))
            self._dept_filter.blockSignals(False)

            self._components = self._ctx.salary.list_components(session)
            self._rules = self._ctx.salary.list_statutory_rules(session)
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return

        self._load_structures()
        self._load_components()
        self._load_rules()

    def _load_structures(self) -> None:
        session = self._ctx.auth.current_session
        if session is None:
            return
        dept_val = self._dept_filter.currentData()
        try:
            self._structures = self._ctx.salary.list_current_structures(
                session,
                search=self._search.text().strip(),
                department_id=int(dept_val) if dept_val is not None else None,
            )
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return

        self._sal_table.setRowCount(0)
        for i, s in enumerate(self._structures):
            self._sal_table.insertRow(i)
            self._sal_table.setItem(i, 0, QTableWidgetItem(s.structure_code))
            self._sal_table.setItem(i, 1, QTableWidgetItem(s.emp_code))
            self._sal_table.setItem(i, 2, QTableWidgetItem(s.employee_name))
            self._sal_table.setItem(i, 3, QTableWidgetItem(s.department_name))
            self._sal_table.setItem(i, 4, QTableWidgetItem(s.effective_date))
            for col_i, val in ((5, s.gross_paise), (6, s.total_deductions_paise), (7, s.net_paise)):
                it = QTableWidgetItem(format_inr(val, with_symbol=False))
                it.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                self._sal_table.setItem(i, col_i, it)
        self._sal_count.setText(f"{len(self._structures)} employee salary structure(s)")
        self._update_sal_buttons()

    def _load_components(self) -> None:
        self._comp_table.setRowCount(0)
        for i, c in enumerate(self._components):
            self._comp_table.insertRow(i)
            self._comp_table.setItem(i, 0, QTableWidgetItem(c.code))
            self._comp_table.setItem(i, 1, QTableWidgetItem(c.name))
            self._comp_table.setItem(i, 2, QTableWidgetItem(c.component_type))
            self._comp_table.setItem(i, 3, QTableWidgetItem("Statutory" if c.is_statutory else "Manual"))
            ord_it = QTableWidgetItem(str(c.display_order))
            ord_it.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self._comp_table.setItem(i, 4, ord_it)
            st = QTableWidgetItem("Active" if c.is_active else "Inactive")
            st.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            st.setForeground(Qt.GlobalColor.darkGreen if c.is_active else Qt.GlobalColor.red)
            self._comp_table.setItem(i, 5, st)
        self._update_comp_buttons()

    def _load_rules(self) -> None:
        self._rule_table.setRowCount(0)
        for i, r in enumerate(self._rules):
            self._rule_table.insertRow(i)
            self._rule_table.setItem(i, 0, QTableWidgetItem(r.code))
            self._rule_table.setItem(i, 1, QTableWidgetItem(r.name))
            self._rule_table.setItem(i, 2, QTableWidgetItem(r.calculation_basis))
            self._rule_table.setItem(i, 3, QTableWidgetItem(f"{r.rate_percent}%"))
            cap_txt = (
                format_inr(r.fixed_amount_paise)
                if r.calculation_basis == "FIXED"
                else (format_inr(r.wage_ceiling_paise) if r.wage_ceiling_paise > 0 else "No Cap")
            )
            self._rule_table.setItem(i, 4, QTableWidgetItem(cap_txt))
            en = QTableWidgetItem("Enabled" if r.is_enabled else "Disabled")
            en.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            en.setForeground(Qt.GlobalColor.darkGreen if r.is_enabled else Qt.GlobalColor.gray)
            self._rule_table.setItem(i, 5, en)
        self._update_rule_buttons()

    def _update_sal_buttons(self) -> None:
        has_sel = 0 <= self._sal_table.currentRow() < len(self._structures)
        self._hist_btn.setEnabled(has_sel)
        self._edit_sal_btn.setEnabled(self._can_manage() and has_sel)

    def _update_comp_buttons(self) -> None:
        has_sel = 0 <= self._comp_table.currentRow() < len(self._components)
        self._edit_comp_btn.setEnabled(self._can_manage() and has_sel)

    def _update_rule_buttons(self) -> None:
        has_sel = 0 <= self._rule_table.currentRow() < len(self._rules)
        self._edit_rule_btn.setEnabled(self._can_manage() and has_sel)

    def _on_assign(self) -> None:
        session = self._ctx.auth.current_session
        if session is None:
            return
        emps, _ = self._ctx.employees.query_employees(session, EmployeeFilter(status="Active", limit=10000))
        if not emps:
            self._banner.set_message("Register at least one active employee first.", "warning")
            return
        dlg = SalaryStructureDialog(self._ctx.salary, session, emps, self._components, parent=self)
        if dlg.exec():
            self.refresh()
            if dlg.saved:
                self._banner.set_message(
                    f"Assigned salary structure {dlg.saved.structure_code} to {dlg.saved.emp_code}.",
                    "success",
                )

    def _on_edit_structure(self) -> None:
        session = self._ctx.auth.current_session
        row = self._sal_table.currentRow()
        if session is None or not (0 <= row < len(self._structures)):
            return
        existing = self._structures[row]
        emps, _ = self._ctx.employees.query_employees(session, EmployeeFilter(limit=10000))
        dlg = SalaryStructureDialog(
            self._ctx.salary,
            session,
            emps,
            self._components,
            existing_structure=existing,
            parent=self,
        )
        if dlg.exec():
            self.refresh()
            if dlg.saved:
                self._banner.set_message(
                    f"Saved new salary version {dlg.saved.structure_code} for {dlg.saved.emp_code}.",
                    "success",
                )

    def _on_history(self) -> None:
        session = self._ctx.auth.current_session
        row = self._sal_table.currentRow()
        if session is None or not (0 <= row < len(self._structures)):
            return
        s = self._structures[row]
        dlg = SalaryHistoryDialog(
            self._ctx.salary,
            session,
            s.employee_id,
            f"{s.emp_code} ({s.employee_name})",
            parent=self,
        )
        dlg.exec()

    def _on_add_component(self) -> None:
        session = self._ctx.auth.current_session
        if session is None:
            return
        dlg = SalaryComponentDialog(self._ctx.salary, session, parent=self)
        if dlg.exec():
            self.refresh()
            if dlg.saved:
                self._banner.set_message(f"Added component '{dlg.saved.name}'.", "success")

    def _on_edit_component(self) -> None:
        session = self._ctx.auth.current_session
        row = self._comp_table.currentRow()
        if session is None or not (0 <= row < len(self._components)):
            return
        dlg = SalaryComponentDialog(self._ctx.salary, session, editing=self._components[row], parent=self)
        if dlg.exec():
            self.refresh()
            if dlg.saved:
                self._banner.set_message(f"Updated component '{dlg.saved.name}'.", "success")

    def _on_edit_rule(self) -> None:
        session = self._ctx.auth.current_session
        row = self._rule_table.currentRow()
        if session is None or not (0 <= row < len(self._rules)):
            return
        dlg = StatutoryRuleDialog(self._ctx.salary, session, self._rules[row], parent=self)
        if dlg.exec():
            self.refresh()
            if dlg.saved:
                self._banner.set_message(f"Updated statutory rule '{dlg.saved.code}'.", "success")
