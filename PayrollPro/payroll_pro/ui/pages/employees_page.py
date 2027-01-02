"""Employee Master page with search, multi-filter, pagination, profile & history."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from payroll_pro.exceptions import PayrollProError
from payroll_pro.models import Employee, EmployeeFilter, MasterItem
from payroll_pro.security.permissions import Permission
from payroll_pro.services.container import AppContext
from payroll_pro.ui import theme
from payroll_pro.ui.dialogs.employee_dialog import EmployeeDialog
from payroll_pro.ui.dialogs.employee_profile_dialog import EmployeeProfileDialog
from payroll_pro.ui.widgets import InfoBanner, PageHeader, make_card

PAGE_SIZE = 50


class EmployeesPage(QWidget):
    """Full Employee Master management workspace supporting 500+ employees smoothly."""

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self._employees: list[Employee] = []
        self._departments: list[MasterItem] = []
        self._categories: list[MasterItem] = []
        self._offset = 0
        self._total = 0

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        header = PageHeader(
            "Employee Master",
            "Register, search, filter, view profiles & history, and manage employee status.",
        )
        self._add_btn = QPushButton("+ Register Employee")
        self._add_btn.setProperty("variant", "primary")
        self._add_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._add_btn.clicked.connect(self._on_register)
        header.actions_layout.addWidget(self._add_btn)
        root.addWidget(header)

        self._banner = InfoBanner()
        root.addWidget(self._banner)

        # Toolbar card
        toolbar = make_card()
        tb = QHBoxLayout(toolbar)
        tb.setContentsMargins(14, 10, 14, 10)
        tb.setSpacing(8)

        self._search = QLineEdit()
        self._search.setPlaceholderText("Search by Employee ID or Name...")
        self._search.setClearButtonEnabled(True)
        self._search.returnPressed.connect(self._on_filter_changed)
        tb.addWidget(self._search, 2)

        self._dept_filter = QComboBox()
        self._dept_filter.addItem("All Departments", None)
        self._dept_filter.currentIndexChanged.connect(self._on_filter_changed)
        tb.addWidget(self._dept_filter, 1)

        self._cat_filter = QComboBox()
        self._cat_filter.addItem("All Categories", None)
        self._cat_filter.currentIndexChanged.connect(self._on_filter_changed)
        tb.addWidget(self._cat_filter, 1)

        self._status_filter = QComboBox()
        self._status_filter.addItems(["All Statuses", "Active", "Inactive"])
        self._status_filter.currentIndexChanged.connect(self._on_filter_changed)
        tb.addWidget(self._status_filter)

        search_btn = QPushButton("Search")
        search_btn.setProperty("variant", "primary")
        search_btn.clicked.connect(self._on_filter_changed)
        tb.addWidget(search_btn)

        reset_btn = QPushButton("Reset")
        reset_btn.clicked.connect(self._on_reset)
        tb.addWidget(reset_btn)
        root.addWidget(toolbar)

        # Table card
        card = make_card()
        cl = QVBoxLayout(card)
        cl.setContentsMargins(14, 12, 14, 12)
        cl.setSpacing(10)

        self._table = QTableWidget(0, 8)
        self._table.setHorizontalHeaderLabels(
            ["Emp ID", "Employee Name", "Department", "Designation", "Category", "Joining Date", "Mobile", "Status"]
        )
        self._table.setAlternatingRowColors(True)
        self._table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self._table.verticalHeader().setVisible(False)
        self._table.itemSelectionChanged.connect(self._update_buttons)
        self._table.doubleClicked.connect(self._on_view_profile)

        hdr = self._table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(5, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(6, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(7, QHeaderView.ResizeMode.ResizeToContents)
        cl.addWidget(self._table, 1)

        # Pagination + Action bar
        bar = QHBoxLayout()
        bar.setSpacing(8)
        self._page_info = QLabel("0 employees")
        self._page_info.setStyleSheet(f"font-size: 12px; color: {theme.TEXT_MUTED};")
        bar.addWidget(self._page_info)

        self._prev_btn = QPushButton("← Prev")
        self._prev_btn.clicked.connect(self._on_prev)
        self._next_btn = QPushButton("Next →")
        self._next_btn.clicked.connect(self._on_next)
        bar.addWidget(self._prev_btn)
        bar.addWidget(self._next_btn)

        bar.addStretch()

        self._profile_btn = QPushButton("View Profile && History")
        self._profile_btn.clicked.connect(self._on_view_profile)
        self._edit_btn = QPushButton("Edit")
        self._edit_btn.clicked.connect(self._on_edit)
        self._toggle_btn = QPushButton("Deactivate")
        self._edit_name_btn = QPushButton("Edit Name")
        self._edit_name_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._edit_name_btn.clicked.connect(self._on_rename)

        self._toggle_btn.setProperty("variant", "danger")
        self._toggle_btn.clicked.connect(self._on_toggle_active)

        bar.addWidget(self._profile_btn)
        bar.addWidget(self._edit_name_btn)
        bar.addWidget(self._edit_btn)
        bar.addWidget(self._toggle_btn)
        cl.addLayout(bar)
        root.addWidget(card, 1)

    def _can_manage(self) -> bool:
        session = self._ctx.auth.current_session
        return session is not None and session.has_permission(Permission.EMPLOYEES_MANAGE)

    def _selected_employee(self) -> Employee | None:
        row = self._table.currentRow()
        if 0 <= row < len(self._employees):
            return self._employees[row]
        return None

    def _on_filter_changed(self) -> None:
        self._offset = 0
        self._load_employees()

    def _on_reset(self) -> None:
        self._search.clear()
        self._dept_filter.blockSignals(True)
        self._cat_filter.blockSignals(True)
        self._status_filter.blockSignals(True)
        self._dept_filter.setCurrentIndex(0)
        self._cat_filter.setCurrentIndex(0)
        self._status_filter.setCurrentIndex(0)
        self._dept_filter.blockSignals(False)
        self._cat_filter.blockSignals(False)
        self._status_filter.blockSignals(False)
        self._offset = 0
        self._load_employees()

    def _on_prev(self) -> None:
        self._offset = max(0, self._offset - PAGE_SIZE)
        self._load_employees()

    def _on_next(self) -> None:
        if self._offset + PAGE_SIZE < self._total:
            self._offset += PAGE_SIZE
            self._load_employees()

    def refresh(self) -> None:
        self._banner.clear()
        session = self._ctx.auth.current_session
        if session is None:
            return
        can_manage = self._can_manage()
        self._add_btn.setVisible(can_manage)
        if not can_manage:
            self._banner.set_message(
                "Read-only view: only Administrators and Payroll Managers can register, edit, or deactivate employees.",
                "info",
            )

        try:
            self._departments = self._ctx.masters.list_departments(session)
            self._categories = self._ctx.masters.list_categories(session)
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return

        cur_dept = self._dept_filter.currentData()
        self._dept_filter.blockSignals(True)
        self._dept_filter.clear()
        self._dept_filter.addItem("All Departments", None)
        for d in self._departments:
            self._dept_filter.addItem(d.name, d.id)
        d_idx = self._dept_filter.findData(cur_dept)
        self._dept_filter.setCurrentIndex(max(0, d_idx))
        self._dept_filter.blockSignals(False)

        cur_cat = self._cat_filter.currentData()
        self._cat_filter.blockSignals(True)
        self._cat_filter.clear()
        self._cat_filter.addItem("All Categories", None)
        for c in self._categories:
            self._cat_filter.addItem(c.name, c.id)
        c_idx = self._cat_filter.findData(cur_cat)
        self._cat_filter.setCurrentIndex(max(0, c_idx))
        self._cat_filter.blockSignals(False)

        self._load_employees()

    def _load_employees(self) -> None:
        session = self._ctx.auth.current_session
        if session is None:
            return
        status_text = self._status_filter.currentText()
        dept_val = self._dept_filter.currentData()
        cat_val = self._cat_filter.currentData()
        flt = EmployeeFilter(
            search=self._search.text().strip(),
            department_id=int(dept_val) if dept_val is not None else None,
            category_id=int(cat_val) if cat_val is not None else None,
            status="" if status_text == "All Statuses" else status_text,
            limit=PAGE_SIZE,
            offset=self._offset,
        )
        try:
            rows, total = self._ctx.employees.query_employees(session, flt)
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return

        self._employees = rows
        self._total = total
        self._table.setRowCount(0)
        for row_idx, emp in enumerate(rows):
            self._table.insertRow(row_idx)
            self._table.setItem(row_idx, 0, QTableWidgetItem(emp.emp_code))
            self._table.setItem(row_idx, 1, QTableWidgetItem(emp.full_name))
            self._table.setItem(row_idx, 2, QTableWidgetItem(emp.department_name))
            self._table.setItem(row_idx, 3, QTableWidgetItem(emp.designation))
            cat_item = QTableWidgetItem(emp.category_name)
            cat_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self._table.setItem(row_idx, 4, cat_item)
            self._table.setItem(row_idx, 5, QTableWidgetItem(emp.date_of_joining))
            self._table.setItem(row_idx, 6, QTableWidgetItem(emp.mobile_number or "—"))

            st_item = QTableWidgetItem(emp.status_label)
            st_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            st_item.setForeground(Qt.GlobalColor.darkGreen if emp.is_active else Qt.GlobalColor.red)
            self._table.setItem(row_idx, 7, st_item)

        if total == 0:
            self._page_info.setText("No matching employee records.")
        else:
            start = self._offset + 1
            end = min(self._offset + len(rows), total)
            page_no = (self._offset // PAGE_SIZE) + 1
            page_cnt = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
            self._page_info.setText(f"Showing {start}–{end} of {total}  (Page {page_no} of {page_cnt})")

        self._prev_btn.setEnabled(self._offset > 0)
        self._next_btn.setEnabled(self._offset + PAGE_SIZE < total)
        self._update_buttons()

    def _update_buttons(self) -> None:
        can_manage = self._can_manage()
        selected = self._selected_employee()
        has_sel = selected is not None

        self._profile_btn.setEnabled(has_sel)
        self._edit_name_btn.setVisible(can_manage)
        self._edit_btn.setVisible(can_manage)
        self._toggle_btn.setVisible(can_manage)
        self._edit_name_btn.setEnabled(can_manage and has_sel)
        self._edit_btn.setEnabled(can_manage and has_sel)
        self._toggle_btn.setEnabled(can_manage and has_sel)

        if selected and not selected.is_active:
            self._toggle_btn.setText("Reactivate")
            self._toggle_btn.setProperty("variant", "primary")
        else:
            self._toggle_btn.setText("Deactivate")
            self._toggle_btn.setProperty("variant", "danger")
        self._toggle_btn.style().unpolish(self._toggle_btn)
        self._toggle_btn.style().polish(self._toggle_btn)

    def _on_register(self) -> None:
        session = self._ctx.auth.current_session
        if session is None or not self._can_manage():
            return
        active_depts = [d for d in self._departments if d.is_active]
        if not active_depts:
            self._banner.set_message(
                "Please add at least one active Department under Masters before registering employees.",
                "warning",
            )
            return
        dlg = EmployeeDialog(
            self._ctx.employees,
            session,
            self._departments,
            self._categories,
            parent=self,
        )
        if dlg.exec():
            self.refresh()
            if dlg.saved_employee:
                self._banner.set_message(
                    f"Employee '{dlg.saved_employee.full_name}' registered with ID {dlg.saved_employee.emp_code}.",
                    "success",
                )

    def _on_view_profile(self) -> None:
        session = self._ctx.auth.current_session
        emp = self._selected_employee()
        if session is None or emp is None:
            return
        dlg = EmployeeProfileDialog(self._ctx.employees, session, emp, parent=self)
        dlg.exec()

    def _on_edit(self) -> None:
        session = self._ctx.auth.current_session
        emp = self._selected_employee()
        if session is None or emp is None or not self._can_manage():
            return
        dlg = EmployeeDialog(
            self._ctx.employees,
            session,
            self._departments,
            self._categories,
            editing_employee=emp,
            parent=self,
        )
        if dlg.exec():
            self.refresh()
            if dlg.saved_employee:
                self._banner.set_message(
                    f"Employee '{dlg.saved_employee.emp_code}' updated successfully.", "success"
                )

    def _on_rename(self) -> None:
        session = self._ctx.auth.current_session
        emp = self._selected_employee()
        if session is None or emp is None or not self._can_manage():
            return
        new_name, ok = QInputDialog.getText(
            self,
            f"Edit Employee Name — {emp.emp_code}",
            "Employee Name:",
            text=emp.full_name,
        )
        if not ok:
            return
        try:
            updated = self._ctx.employees.update_employee(
                session,
                employee_id=emp.id,
                full_name=new_name,
                gender=emp.gender,
                date_of_birth=emp.date_of_birth,
                date_of_joining=emp.date_of_joining,
                department_id=emp.department_id,
                designation=emp.designation,
                category_id=emp.category_id,
                mobile_number=emp.mobile_number,
                address=emp.address,
            )
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        self.refresh()
        self._banner.set_message(
            f"Employee '{updated.emp_code}' renamed to '{updated.full_name}'.",
            "success",
        )

    def _on_toggle_active(self) -> None:
        session = self._ctx.auth.current_session
        emp = self._selected_employee()
        if session is None or emp is None or not self._can_manage():
            return
        new_state = not emp.is_active
        verb = "reactivate" if new_state else "deactivate"
        reply = QMessageBox.question(
            self,
            f"Confirm {verb.title()}",
            f"Are you sure you want to {verb} employee {emp.emp_code} ({emp.full_name})?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        reason = ""
        if not new_state:
            text, ok = QInputDialog.getText(
                self,
                "Deactivation Reason (Optional)",
                f"Enter a reason for deactivating {emp.emp_code} ({emp.full_name}):",
            )
            if ok:
                reason = text
        try:
            self._ctx.employees.set_employee_active(session, emp.id, new_state, reason=reason)
            self.refresh()
            self._banner.set_message(
                f"Employee {emp.emp_code} is now {'Active' if new_state else 'Inactive'}.",
                "success",
            )
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
