"""Dialogs for Salary Components, Statutory Rules, Salary Structures, History, and Revisions."""

from __future__ import annotations

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDialog,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from payroll_pro.exceptions import PayrollProError
from payroll_pro.models import (
    Employee,
    SalaryComponent,
    SalaryRevision,
    SalaryStructure,
    SessionContext,
    StatutoryRule,
)
from payroll_pro.money import (
    calc_percentage_str,
    format_inr,
    paise_to_input_str,
    to_paise,
)
from payroll_pro.services.salary_service import SalaryService
from payroll_pro.time_utils import format_display_timestamp
from payroll_pro.ui import theme
from payroll_pro.ui.widgets import InfoBanner, make_badge, make_card


def _safe_parse_paise(text: str) -> int:
    try:
        return to_paise(text, allow_zero=True)
    except PayrollProError:
        return 0


class SalaryComponentDialog(QDialog):
    """Add or edit a configurable salary earning/deduction component."""

    def __init__(
        self,
        service: SalaryService,
        session: SessionContext,
        editing: SalaryComponent | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._service = service
        self._session = session
        self._editing = editing
        self.saved: SalaryComponent | None = None

        is_edit = editing is not None
        self.setWindowTitle("Edit Salary Component" if is_edit else "Add Salary Component")
        self.setModal(True)
        self.setMinimumWidth(440)

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 20)
        root.setSpacing(10)

        t = QLabel("Edit Salary Component" if is_edit else "Add Salary Component")
        t.setStyleSheet(f"font-size: 18px; font-weight: 700; color: {theme.TEXT_PRIMARY};")
        root.addWidget(t)

        self._banner = InfoBanner()
        root.addWidget(self._banner)

        lbl_code = QLabel("Component Code *")
        lbl_code.setObjectName("FormLabel")
        self._code = QLineEdit()
        self._code.setPlaceholderText("e.g., BONUS, FOOD_ALLOW")
        if editing:
            self._code.setText(editing.code)
            self._code.setEnabled(False)
        root.addWidget(lbl_code)
        root.addWidget(self._code)

        lbl_name = QLabel("Component Name *")
        lbl_name.setObjectName("FormLabel")
        self._name = QLineEdit()
        self._name.setPlaceholderText("Display name")
        if editing:
            self._name.setText(editing.name)
        root.addWidget(lbl_name)
        root.addWidget(self._name)

        lbl_type = QLabel("Component Type *")
        lbl_type.setObjectName("FormLabel")
        self._type = QComboBox()
        self._type.addItems(["EARNING", "DEDUCTION"])
        if editing:
            self._type.setCurrentText(editing.component_type)
            self._type.setEnabled(False)
        root.addWidget(lbl_type)
        root.addWidget(self._type)

        lbl_ord = QLabel("Display Order")
        lbl_ord.setObjectName("FormLabel")
        self._order = QSpinBox()
        self._order.setRange(1, 999)
        self._order.setValue(editing.display_order if editing else 100)
        root.addWidget(lbl_ord)
        root.addWidget(self._order)

        self._statutory = QCheckBox("Statutory Deduction (managed separately from manual deductions)")
        self._statutory.setChecked(editing.is_statutory if editing else False)
        root.addWidget(self._statutory)

        self._active = QCheckBox("Active")
        self._active.setChecked(editing.is_active if editing else True)
        root.addWidget(self._active)

        btns = QHBoxLayout()
        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        btns.addStretch()
        btns.addWidget(cancel_btn)
        save_btn = QPushButton("Save Changes" if is_edit else "Add Component")
        save_btn.setProperty("variant", "primary")
        save_btn.setDefault(True)
        save_btn.clicked.connect(self._on_save)
        btns.addWidget(save_btn)
        root.addLayout(btns)

    def _on_save(self) -> None:
        self._banner.clear()
        try:
            if self._editing is None:
                self.saved = self._service.create_component(
                    self._session,
                    code=self._code.text(),
                    name=self._name.text(),
                    component_type=self._type.currentText(),
                    is_statutory=self._statutory.isChecked(),
                    is_active=self._active.isChecked(),
                    display_order=self._order.value(),
                )
            else:
                self.saved = self._service.update_component(
                    self._session,
                    component_id=self._editing.id,
                    name=self._name.text(),
                    is_statutory=self._statutory.isChecked(),
                    is_active=self._active.isChecked(),
                    display_order=self._order.value(),
                )
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        self.accept()


class StatutoryRuleDialog(QDialog):
    """Configure a statutory deduction rule without hardcoding rates."""

    def __init__(
        self,
        service: SalaryService,
        session: SessionContext,
        rule: StatutoryRule,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._service = service
        self._session = session
        self._rule = rule
        self.saved: StatutoryRule | None = None

        self.setWindowTitle(f"Configure Statutory Rule — {rule.code}")
        self.setModal(True)
        self.setMinimumWidth(460)

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 20)
        root.setSpacing(10)

        t = QLabel(f"{rule.name} ({rule.code})")
        t.setStyleSheet(f"font-size: 18px; font-weight: 700; color: {theme.TEXT_PRIMARY};")
        root.addWidget(t)

        desc = QLabel(rule.description)
        desc.setWordWrap(True)
        desc.setStyleSheet(f"font-size: 12px; color: {theme.TEXT_SECONDARY};")
        root.addWidget(desc)

        self._banner = InfoBanner()
        root.addWidget(self._banner)

        self._enabled = QCheckBox("Enable this statutory deduction rule")
        self._enabled.setChecked(rule.is_enabled)
        root.addWidget(self._enabled)

        lb = QLabel("Calculation Basis")
        lb.setObjectName("FormLabel")
        self._basis = QComboBox()
        self._basis.addItems(["BASIC", "GROSS", "FIXED"])
        self._basis.setCurrentText(rule.calculation_basis)
        root.addWidget(lb)
        root.addWidget(self._basis)

        lr = QLabel("Rate (%) — used for BASIC or GROSS basis")
        lr.setObjectName("FormLabel")
        self._rate = QLineEdit(rule.rate_percent)
        root.addWidget(lr)
        root.addWidget(self._rate)

        lc = QLabel("Wage Ceiling (₹) — 0 means no cap")
        lc.setObjectName("FormLabel")
        self._ceiling = QLineEdit(paise_to_input_str(rule.wage_ceiling_paise))
        root.addWidget(lc)
        root.addWidget(self._ceiling)

        lf = QLabel("Fixed Amount (₹) — used for FIXED basis")
        lf.setObjectName("FormLabel")
        self._fixed = QLineEdit(paise_to_input_str(rule.fixed_amount_paise))
        root.addWidget(lf)
        root.addWidget(self._fixed)

        btns = QHBoxLayout()
        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        btns.addStretch()
        btns.addWidget(cancel_btn)
        save_btn = QPushButton("Save Rule")
        save_btn.setProperty("variant", "primary")
        save_btn.setDefault(True)
        save_btn.clicked.connect(self._on_save)
        btns.addWidget(save_btn)
        root.addLayout(btns)

    def _on_save(self) -> None:
        self._banner.clear()
        try:
            self.saved = self._service.update_statutory_rule(
                self._session,
                rule_id=self._rule.id,
                calculation_basis=self._basis.currentText(),
                rate_percent=self._rate.text(),
                wage_ceiling_rupees=self._ceiling.text(),
                fixed_amount_rupees=self._fixed.text(),
                is_enabled=self._enabled.isChecked(),
            )
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        self.accept()


class SalaryStructureDialog(QDialog):
    """Assign or create a new version of an employee's salary structure."""

    def __init__(
        self,
        service: SalaryService,
        session: SessionContext,
        employees: list[Employee],
        components: list[SalaryComponent],
        *,
        preselected_employee_id: int | None = None,
        existing_structure: SalaryStructure | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._service = service
        self._session = session
        self._components = [c for c in components if c.is_active]
        self._existing = existing_structure
        self._inputs: dict[int, QLineEdit] = {}
        self._modes: dict[int, str] = {}
        self.saved: SalaryStructure | None = None

        is_edit = existing_structure is not None
        self.setWindowTitle(
            f"Edit Salary Structure — {existing_structure.emp_code}"
            if existing_structure
            else "Assign Salary Structure"
        )
        self.setModal(True)
        self.resize(740, 680)

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 18)
        root.setSpacing(10)

        hdr = QHBoxLayout()
        t = QLabel("Edit Salary Structure (Creates New Version)" if is_edit else "Assign Salary Structure")
        t.setStyleSheet(f"font-size: 18px; font-weight: 700; color: {theme.TEXT_PRIMARY};")
        hdr.addWidget(t)
        hdr.addStretch()
        if existing_structure:
            hdr.addWidget(make_badge(existing_structure.structure_code, "info"))
        root.addLayout(hdr)

        self._banner = InfoBanner()
        root.addWidget(self._banner)

        top_grid = QGridLayout()
        top_grid.setHorizontalSpacing(14)
        le = QLabel("Employee *")
        le.setObjectName("FormLabel")
        self._emp_combo = QComboBox()
        for emp in employees:
            self._emp_combo.addItem(f"{emp.emp_code} — {emp.full_name} ({emp.department_name})", emp.id)
        if existing_structure:
            idx = self._emp_combo.findData(existing_structure.employee_id)
            self._emp_combo.setCurrentIndex(max(0, idx))
            self._emp_combo.setEnabled(False)
        elif preselected_employee_id is not None:
            idx = self._emp_combo.findData(preselected_employee_id)
            if idx >= 0:
                self._emp_combo.setCurrentIndex(idx)
        top_grid.addWidget(le, 0, 0)
        top_grid.addWidget(self._emp_combo, 1, 0)

        ld = QLabel("Effective Date (YYYY-MM-DD) *")
        ld.setObjectName("FormLabel")
        self._eff_date = QDateEdit(QDate.currentDate())
        self._eff_date.setCalendarPopup(True)
        self._eff_date.setDisplayFormat("yyyy-MM-dd")
        top_grid.addWidget(ld, 0, 1)
        top_grid.addWidget(self._eff_date, 1, 1)
        top_grid.setColumnStretch(0, 2)
        top_grid.setColumnStretch(1, 1)
        root.addLayout(top_grid)

        # Scrollable component grid split into Earnings & Deductions
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        holder = QWidget()
        hl = QVBoxLayout(holder)
        hl.setContentsMargins(2, 2, 6, 2)
        hl.setSpacing(12)

        existing_map = (
            {i.component_id: i for i in existing_structure.items}
            if existing_structure
            else {}
        )

        earn_card = make_card()
        el = QGridLayout(earn_card)
        el.setContentsMargins(16, 12, 16, 12)
        el.setHorizontalSpacing(14)
        el.setVerticalSpacing(8)
        eh = QLabel("EARNINGS (₹ per month)")
        eh.setStyleSheet(f"font-size: 12px; font-weight: 700; color: {theme.SUCCESS_TEXT};")
        el.addWidget(eh, 0, 0, 1, 2)
        r = 1
        for comp in self._components:
            if comp.component_type != "EARNING":
                continue
            lbl = QLabel(comp.name)
            inp = QLineEdit()
            inp.setAlignment(Qt.AlignmentFlag.AlignRight)
            inp.setPlaceholderText("0.00")
            if comp.id in existing_map:
                inp.setText(paise_to_input_str(existing_map[comp.id].amount_paise))
            inp.textChanged.connect(self._recalc)
            self._inputs[comp.id] = inp
            self._modes[comp.id] = "MANUAL"
            el.addWidget(lbl, r, 0)
            el.addWidget(inp, r, 1)
            r += 1
        el.setColumnStretch(0, 2)
        el.setColumnStretch(1, 1)
        hl.addWidget(earn_card)

        ded_card = make_card()
        dl = QGridLayout(ded_card)
        dl.setContentsMargins(16, 12, 16, 12)
        dl.setHorizontalSpacing(14)
        dl.setVerticalSpacing(8)
        dh_row = QHBoxLayout()
        dh = QLabel("DEDUCTIONS (₹ per month)")
        dh.setStyleSheet(f"font-size: 12px; font-weight: 700; color: {theme.DANGER_TEXT};")
        dh_row.addWidget(dh)
        dh_row.addStretch()
        stat_btn = QPushButton("Apply Configured Statutory Rules")
        stat_btn.setProperty("variant", "ghost")
        stat_btn.clicked.connect(self._apply_statutory_rules)
        dh_row.addWidget(stat_btn)
        dl.addLayout(dh_row, 0, 0, 1, 2)
        r = 1
        for comp in self._components:
            if comp.component_type != "DEDUCTION":
                continue
            tag = " [Statutory]" if comp.is_statutory else " [Manual]"
            lbl = QLabel(f"{comp.name}{tag}")
            inp = QLineEdit()
            inp.setAlignment(Qt.AlignmentFlag.AlignRight)
            inp.setPlaceholderText("0.00")
            if comp.id in existing_map:
                inp.setText(paise_to_input_str(existing_map[comp.id].amount_paise))
                self._modes[comp.id] = existing_map[comp.id].entry_mode
            else:
                self._modes[comp.id] = "MANUAL"
            inp.textChanged.connect(lambda _t, cid=comp.id: self._on_ded_changed(cid))
            self._inputs[comp.id] = inp
            dl.addWidget(lbl, r, 0)
            dl.addWidget(inp, r, 1)
            r += 1
        dl.setColumnStretch(0, 2)
        dl.setColumnStretch(1, 1)
        hl.addWidget(ded_card)

        scroll.setWidget(holder)
        root.addWidget(scroll, 1)

        # Live Summary Bar
        sum_card = make_card(subtle=True)
        sl = QHBoxLayout(sum_card)
        sl.setContentsMargins(16, 10, 16, 10)
        self._gross_lbl = QLabel("Gross: ₹0.00")
        self._gross_lbl.setStyleSheet(f"font-size: 13px; font-weight: 700; color: {theme.TEXT_PRIMARY};")
        self._ded_lbl = QLabel("Deductions: ₹0.00")
        self._ded_lbl.setStyleSheet(f"font-size: 13px; font-weight: 700; color: {theme.DANGER_TEXT};")
        self._net_lbl = QLabel("Net Salary: ₹0.00")
        self._net_lbl.setStyleSheet(f"font-size: 14px; font-weight: 800; color: {theme.SUCCESS_TEXT};")
        sl.addWidget(self._gross_lbl)
        sl.addStretch()
        sl.addWidget(self._ded_lbl)
        sl.addStretch()
        sl.addWidget(self._net_lbl)
        root.addWidget(sum_card)

        lr = QLabel("Remarks (Optional)")
        lr.setObjectName("FormLabel")
        self._remarks = QPlainTextEdit()
        self._remarks.setFixedHeight(52)
        self._remarks.setPlaceholderText("Notes for this salary structure version...")
        root.addWidget(lr)
        root.addWidget(self._remarks)

        btns = QHBoxLayout()
        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        btns.addStretch()
        btns.addWidget(cancel_btn)
        save_btn = QPushButton("Save New Version" if is_edit else "Assign Salary Structure")
        save_btn.setProperty("variant", "primary")
        save_btn.setDefault(True)
        save_btn.clicked.connect(self._on_save)
        btns.addWidget(save_btn)
        root.addLayout(btns)

        self._recalc()

    def _on_ded_changed(self, cid: int) -> None:
        self._modes[cid] = "MANUAL"
        self._recalc()

    def _apply_statutory_rules(self) -> None:
        basic_paise = 0
        gross_paise = 0
        for comp in self._components:
            if comp.component_type == "EARNING":
                val = _safe_parse_paise(self._inputs[comp.id].text())
                gross_paise += val
                if comp.code.upper() == "BASIC":
                    basic_paise = val
        try:
            suggestions = self._service.compute_statutory_suggestions(
                self._session, basic_paise=basic_paise, gross_paise=gross_paise
            )
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        if not suggestions:
            self._banner.set_message(
                "No statutory rules are currently enabled. Configure them in the 'Statutory Rules' tab first.",
                "warning",
            )
            return
        applied = 0
        for comp in self._components:
            code_u = comp.code.upper()
            if comp.component_type == "DEDUCTION" and code_u in suggestions:
                inp = self._inputs[comp.id]
                inp.blockSignals(True)
                inp.setText(paise_to_input_str(suggestions[code_u]))
                inp.blockSignals(False)
                self._modes[comp.id] = "STATUTORY"
                applied += 1
        self._recalc()
        self._banner.set_message(
            f"Applied {applied} configured statutory rule(s). Review before saving.",
            "info",
        )

    def _recalc(self) -> None:
        gross = 0
        ded = 0
        for comp in self._components:
            amt = _safe_parse_paise(self._inputs[comp.id].text())
            if comp.component_type == "EARNING":
                gross += amt
            else:
                ded += amt
        self._gross_lbl.setText(f"Gross: {format_inr(gross)}")
        self._ded_lbl.setText(f"Deductions: {format_inr(ded)}")
        self._net_lbl.setText(f"Net Salary: {format_inr(gross - ded)}")

    def _on_save(self) -> None:
        self._banner.clear()
        emp_id = self._emp_combo.currentData()
        if emp_id is None:
            self._banner.set_message("Please select an employee.", "danger")
            return
        try:
            amounts: dict[int, int] = {}
            for comp in self._components:
                amounts[comp.id] = to_paise(self._inputs[comp.id].text(), field_label=comp.name)
            self.saved = self._service.assign_salary_structure(
                self._session,
                employee_id=int(emp_id),
                effective_date=self._eff_date.date().toString("yyyy-MM-dd"),
                amounts_paise=amounts,
                entry_modes=self._modes,
                remarks=self._remarks.toPlainText(),
            )
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        self.accept()


class SalaryHistoryDialog(QDialog):
    """Read-only modal showing full versioned salary history and breakdown for an employee."""

    def __init__(
        self,
        service: SalaryService,
        session: SessionContext,
        employee_id: int,
        emp_label: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Salary History — {emp_label}")
        self.setModal(True)
        self.resize(820, 560)
        self._history: list[SalaryStructure] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 18)
        root.setSpacing(12)

        t = QLabel(f"Salary Structure History — {emp_label}")
        t.setStyleSheet(f"font-size: 18px; font-weight: 700; color: {theme.TEXT_PRIMARY};")
        root.addWidget(t)

        banner = InfoBanner()
        root.addWidget(banner)

        self._table = QTableWidget(0, 7)
        self._table.setHorizontalHeaderLabels(
            ["Structure ID", "Effective Date", "Source", "Gross", "Deductions", "Net", "Status"]
        )
        self._table.setAlternatingRowColors(True)
        self._table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._table.verticalHeader().setVisible(False)
        self._table.itemSelectionChanged.connect(self._on_select)
        hdr = self._table.horizontalHeader()
        for c in range(7):
            hdr.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        root.addWidget(self._table, 1)

        self._items_table = QTableWidget(0, 4)
        self._items_table.setHorizontalHeaderLabels(["Component", "Type", "Entry Mode", "Amount (₹)"])
        self._items_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._items_table.verticalHeader().setVisible(False)
        self._items_table.setMinimumHeight(180)
        ih = self._items_table.horizontalHeader()
        ih.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for c in range(1, 4):
            ih.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        root.addWidget(self._items_table, 1)

        btns = QHBoxLayout()
        btns.addStretch()
        close_btn = QPushButton("Close")
        close_btn.setProperty("variant", "primary")
        close_btn.clicked.connect(self.accept)
        btns.addWidget(close_btn)
        root.addLayout(btns)

        try:
            self._history = service.list_structure_history(session, employee_id)
        except PayrollProError as exc:
            banner.set_message(str(exc), "danger")
            return

        for idx, s in enumerate(self._history):
            self._table.insertRow(idx)
            self._table.setItem(idx, 0, QTableWidgetItem(s.structure_code))
            self._table.setItem(idx, 1, QTableWidgetItem(s.effective_date))
            self._table.setItem(idx, 2, QTableWidgetItem(s.source_type))
            self._table.setItem(idx, 3, QTableWidgetItem(format_inr(s.gross_paise)))
            self._table.setItem(idx, 4, QTableWidgetItem(format_inr(s.total_deductions_paise)))
            self._table.setItem(idx, 5, QTableWidgetItem(format_inr(s.net_paise)))
            st = QTableWidgetItem("Current" if s.is_current else "Historical")
            st.setForeground(Qt.GlobalColor.darkGreen if s.is_current else Qt.GlobalColor.gray)
            self._table.setItem(idx, 6, st)

        if self._history:
            self._table.selectRow(0)

    def _on_select(self) -> None:
        row = self._table.currentRow()
        if not (0 <= row < len(self._history)):
            return
        s = self._history[row]
        self._items_table.setRowCount(0)
        for i, item in enumerate(s.items):
            self._items_table.insertRow(i)
            self._items_table.setItem(i, 0, QTableWidgetItem(item.component_name))
            self._items_table.setItem(i, 1, QTableWidgetItem(item.component_type))
            self._items_table.setItem(i, 2, QTableWidgetItem(item.entry_mode))
            amt = QTableWidgetItem(format_inr(item.amount_paise))
            amt.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self._items_table.setItem(i, 3, amt)


class SalaryRevisionDialog(QDialog):
    """Create a pending salary revision with live increment amount and percentage calculation."""

    def __init__(
        self,
        service: SalaryService,
        session: SessionContext,
        current_structures: list[SalaryStructure],
        components: list[SalaryComponent],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._service = service
        self._session = session
        self._structures = {s.employee_id: s for s in current_structures}
        self._components = [c for c in components if c.is_active]
        self._inputs: dict[int, QLineEdit] = {}
        self.saved: SalaryRevision | None = None

        self.setWindowTitle("New Salary Revision Request")
        self.setModal(True)
        self.resize(760, 680)

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 18)
        root.setSpacing(10)

        t = QLabel("Propose Employee Salary Revision")
        t.setStyleSheet(f"font-size: 18px; font-weight: 700; color: {theme.TEXT_PRIMARY};")
        root.addWidget(t)

        self._banner = InfoBanner()
        root.addWidget(self._banner)

        top = QGridLayout()
        top.setHorizontalSpacing(14)
        le = QLabel("Employee (with assigned salary) *")
        le.setObjectName("FormLabel")
        self._emp_combo = QComboBox()
        for s in current_structures:
            self._emp_combo.addItem(
                f"{s.emp_code} — {s.employee_name} (Current Gross: {format_inr(s.gross_paise)})",
                s.employee_id,
            )
        self._emp_combo.currentIndexChanged.connect(self._on_employee_changed)
        top.addWidget(le, 0, 0)
        top.addWidget(self._emp_combo, 1, 0)

        ld = QLabel("Effective Date (YYYY-MM-DD) *")
        ld.setObjectName("FormLabel")
        self._eff_date = QDateEdit(QDate.currentDate())
        self._eff_date.setCalendarPopup(True)
        self._eff_date.setDisplayFormat("yyyy-MM-dd")
        top.addWidget(ld, 0, 1)
        top.addWidget(self._eff_date, 1, 1)
        top.setColumnStretch(0, 2)
        top.setColumnStretch(1, 1)
        root.addLayout(top)

        # Component scroll grid
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        holder = QWidget()
        hl = QVBoxLayout(holder)
        hl.setContentsMargins(2, 2, 6, 2)
        hl.setSpacing(10)

        card = make_card()
        grid = QGridLayout(card)
        grid.setContentsMargins(16, 12, 16, 12)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(7)
        for c_i, h_txt in enumerate(("Component", "Type", "Current (₹)", "Revised (₹)")):
            lbl = QLabel(h_txt)
            lbl.setStyleSheet(f"font-size: 11px; font-weight: 700; color: {theme.TEXT_MUTED};")
            grid.addWidget(lbl, 0, c_i)

        self._cur_labels: dict[int, QLabel] = {}
        for r_idx, comp in enumerate(self._components, start=1):
            grid.addWidget(QLabel(comp.name), r_idx, 0)
            grid.addWidget(QLabel(comp.component_type), r_idx, 1)
            cl = QLabel("0.00")
            cl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self._cur_labels[comp.id] = cl
            grid.addWidget(cl, r_idx, 2)
            inp = QLineEdit("0.00")
            inp.setAlignment(Qt.AlignmentFlag.AlignRight)
            inp.textChanged.connect(self._recalc)
            self._inputs[comp.id] = inp
            grid.addWidget(inp, r_idx, 3)
        grid.setColumnStretch(0, 2)
        grid.setColumnStretch(3, 1)
        hl.addWidget(card)
        scroll.setWidget(holder)
        root.addWidget(scroll, 1)

        # Increment readout
        sum_card = make_card(subtle=True)
        sl = QHBoxLayout(sum_card)
        sl.setContentsMargins(16, 10, 16, 10)
        self._prev_lbl = QLabel("Current Gross: ₹0.00")
        self._new_lbl = QLabel("Revised Gross: ₹0.00")
        self._inc_lbl = QLabel("Increment: ₹0.00 (0.00%)")
        self._inc_lbl.setStyleSheet(f"font-size: 13.5px; font-weight: 800; color: {theme.PRIMARY_PRESSED};")
        sl.addWidget(self._prev_lbl)
        sl.addStretch()
        sl.addWidget(self._new_lbl)
        sl.addStretch()
        sl.addWidget(self._inc_lbl)
        root.addWidget(sum_card)

        lr = QLabel("Revision Reason *")
        lr.setObjectName("FormLabel")
        self._reason = QLineEdit()
        self._reason.setPlaceholderText("e.g., Annual performance appraisal, promotion")
        root.addWidget(lr)
        root.addWidget(self._reason)

        btns = QHBoxLayout()
        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        btns.addStretch()
        btns.addWidget(cancel_btn)
        save_btn = QPushButton("Submit Revision (Pending Approval)")
        save_btn.setProperty("variant", "primary")
        save_btn.setDefault(True)
        save_btn.clicked.connect(self._on_save)
        btns.addWidget(save_btn)
        root.addLayout(btns)

        self._on_employee_changed()

    def _on_employee_changed(self) -> None:
        emp_id = self._emp_combo.currentData()
        struct = self._structures.get(int(emp_id)) if emp_id is not None else None
        cur_map = {i.component_id: i.amount_paise for i in struct.items} if struct else {}
        for comp in self._components:
            paise = cur_map.get(comp.id, 0)
            self._cur_labels[comp.id].setText(format_inr(paise, with_symbol=False))
            inp = self._inputs[comp.id]
            inp.blockSignals(True)
            inp.setText(paise_to_input_str(paise))
            inp.blockSignals(False)
        self._recalc()

    def _recalc(self) -> None:
        emp_id = self._emp_combo.currentData()
        struct = self._structures.get(int(emp_id)) if emp_id is not None else None
        prev_gross = struct.gross_paise if struct else 0
        new_gross = sum(
            _safe_parse_paise(self._inputs[c.id].text())
            for c in self._components
            if c.component_type == "EARNING"
        )
        inc = new_gross - prev_gross
        pct = calc_percentage_str(inc, prev_gross)
        sign = "+" if inc >= 0 else ""
        self._prev_lbl.setText(f"Current Gross: {format_inr(prev_gross)}")
        self._new_lbl.setText(f"Revised Gross: {format_inr(new_gross)}")
        self._inc_lbl.setText(f"Increment: {sign}{format_inr(inc)} ({sign}{pct}%)")

    def _on_save(self) -> None:
        self._banner.clear()
        emp_id = self._emp_combo.currentData()
        if emp_id is None:
            self._banner.set_message("No employee with an assigned salary structure is available.", "danger")
            return
        try:
            amounts = {
                c.id: to_paise(self._inputs[c.id].text(), field_label=c.name)
                for c in self._components
            }
            self.saved = self._service.create_revision(
                self._session,
                employee_id=int(emp_id),
                effective_date=self._eff_date.date().toString("yyyy-MM-dd"),
                proposed_amounts_paise=amounts,
                reason=self._reason.text(),
            )
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        self.accept()
