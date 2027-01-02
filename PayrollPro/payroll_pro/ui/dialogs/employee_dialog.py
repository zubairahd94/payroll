"""Employee Registration & Edit modal dialog (Phase 2 scope only)."""

from __future__ import annotations

from PySide6.QtCore import QDate, Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDateEdit,
    QDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from payroll_pro.exceptions import PayrollProError
from payroll_pro.models import Employee, MasterItem, SessionContext
from payroll_pro.services.employee_service import VALID_GENDERS, EmployeeService
from payroll_pro.ui import theme
from payroll_pro.ui.widgets import InfoBanner, make_badge


class EmployeeDialog(QDialog):
    """Form dialog to register a new employee or edit basic employee details."""

    def __init__(
        self,
        employee_service: EmployeeService,
        session: SessionContext,
        departments: list[MasterItem],
        categories: list[MasterItem],
        editing_employee: Employee | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._service = employee_service
        self._session = session
        self._editing = editing_employee
        self.saved_employee: Employee | None = None

        is_edit = editing_employee is not None
        self.setWindowTitle(
            f"Edit Employee — {editing_employee.emp_code}" if is_edit and editing_employee else "Register New Employee"
        )
        self.setModal(True)
        self.setMinimumWidth(640)

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 20)
        root.setSpacing(12)

        hdr = QHBoxLayout()
        title = QLabel("Edit Employee Details" if is_edit else "Register New Employee")
        title.setStyleSheet(f"font-size: 18px; font-weight: 700; color: {theme.TEXT_PRIMARY};")
        hdr.addWidget(title)
        hdr.addStretch()

        if is_edit and editing_employee:
            hdr.addWidget(make_badge(f"ID: {editing_employee.emp_code}", "info"))
        else:
            try:
                next_code = employee_service.preview_next_emp_code(session)
            except PayrollProError:
                next_code = "Auto"
            hdr.addWidget(make_badge(f"Next ID: {next_code}", "info"))
        root.addLayout(hdr)

        self._banner = InfoBanner()
        root.addWidget(self._banner)

        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(10)

        def _lbl(text: str) -> QLabel:
            l = QLabel(text)
            l.setObjectName("FormLabel")
            return l

        # Row 0: Full Name & Gender
        self._name = QLineEdit()
        self._name.setPlaceholderText("Full legal name")
        self._name.setMaxLength(100)
        grid.addWidget(_lbl("Employee Name *"), 0, 0)
        grid.addWidget(self._name, 1, 0)

        self._gender = QComboBox()
        self._gender.addItems(list(VALID_GENDERS))
        grid.addWidget(_lbl("Gender *"), 0, 1)
        grid.addWidget(self._gender, 1, 1)

        # Row 2: DOB & DOJ
        self._dob = QDateEdit(QDate.currentDate().addYears(-25))
        self._dob.setCalendarPopup(True)
        self._dob.setDisplayFormat("yyyy-MM-dd")
        self._dob.setMaximumDate(QDate.currentDate().addDays(-1))
        grid.addWidget(_lbl("Date of Birth (YYYY-MM-DD) *"), 2, 0)
        grid.addWidget(self._dob, 3, 0)

        self._doj = QDateEdit(QDate.currentDate())
        self._doj.setCalendarPopup(True)
        self._doj.setDisplayFormat("yyyy-MM-dd")
        grid.addWidget(_lbl("Date of Joining (YYYY-MM-DD) *"), 2, 1)
        grid.addWidget(self._doj, 3, 1)

        # Row 4: Department & Designation
        self._dept = QComboBox()
        for d in departments:
            if d.is_active or (editing_employee and d.id == editing_employee.department_id):
                label = d.name if d.is_active else f"{d.name} (Inactive)"
                self._dept.addItem(label, d.id)
        grid.addWidget(_lbl("Department *"), 4, 0)
        grid.addWidget(self._dept, 5, 0)

        self._designation = QLineEdit()
        self._designation.setPlaceholderText("e.g., Machine Operator, Accountant")
        self._designation.setMaxLength(80)
        grid.addWidget(_lbl("Designation *"), 4, 1)
        grid.addWidget(self._designation, 5, 1)

        # Row 6: Category & Mobile
        self._category = QComboBox()
        for c in categories:
            if c.is_active or (editing_employee and c.id == editing_employee.category_id):
                label = c.name if c.is_active else f"{c.name} (Inactive)"
                self._category.addItem(label, c.id)
        grid.addWidget(_lbl("Employee Category *"), 6, 0)
        grid.addWidget(self._category, 7, 0)

        self._mobile = QLineEdit()
        self._mobile.setPlaceholderText("e.g., 9876543210")
        self._mobile.setMaxLength(20)
        grid.addWidget(_lbl("Mobile Number"), 6, 1)
        grid.addWidget(self._mobile, 7, 1)

        # Row 8: Address (spans both columns)
        self._address = QPlainTextEdit()
        self._address.setPlaceholderText("Residential address (optional, max 300 characters)")
        self._address.setFixedHeight(74)
        grid.addWidget(_lbl("Address"), 8, 0, 1, 2)
        grid.addWidget(self._address, 9, 0, 1, 2)

        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        root.addLayout(grid)

        if editing_employee is not None:
            self._name.setText(editing_employee.full_name)
            g_idx = self._gender.findText(editing_employee.gender)
            if g_idx >= 0:
                self._gender.setCurrentIndex(g_idx)
            dob_q = QDate.fromString(editing_employee.date_of_birth, "yyyy-MM-dd")
            if dob_q.isValid():
                self._dob.setDate(dob_q)
            doj_q = QDate.fromString(editing_employee.date_of_joining, "yyyy-MM-dd")
            if doj_q.isValid():
                self._doj.setDate(doj_q)
            d_idx = self._dept.findData(editing_employee.department_id)
            if d_idx >= 0:
                self._dept.setCurrentIndex(d_idx)
            self._designation.setText(editing_employee.designation)
            c_idx = self._category.findData(editing_employee.category_id)
            if c_idx >= 0:
                self._category.setCurrentIndex(c_idx)
            self._mobile.setText(editing_employee.mobile_number)
            self._address.setPlainText(editing_employee.address)

        note = QLabel(
            "Tip: Employee Name and all profile details can be updated anytime. Every change is recorded in employee history."
        )
        note.setWordWrap(True)
        note.setStyleSheet(f"font-size: 11px; color: {theme.TEXT_MUTED};")
        root.addWidget(note)

        btns = QHBoxLayout()
        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        btns.addStretch()
        btns.addWidget(cancel_btn)

        save_btn = QPushButton("Save Changes" if is_edit else "Register Employee")
        save_btn.setProperty("variant", "primary")
        save_btn.setDefault(True)
        save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        save_btn.clicked.connect(self._on_save)
        btns.addWidget(save_btn)
        root.addLayout(btns)

        self._name.setFocus()

    def _on_save(self) -> None:
        self._banner.clear()
        dept_id = self._dept.currentData()
        cat_id = self._category.currentData()
        if dept_id is None:
            self._banner.set_message(
                "No active department is available. Create an active department under Masters first.",
                "danger",
            )
            return
        if cat_id is None:
            self._banner.set_message(
                "No active employee category is available. Enable a category under Masters first.",
                "danger",
            )
            return
        try:
            if self._editing is None:
                self.saved_employee = self._service.register_employee(
                    self._session,
                    full_name=self._name.text(),
                    gender=self._gender.currentText(),
                    date_of_birth=self._dob.date().toString("yyyy-MM-dd"),
                    date_of_joining=self._doj.date().toString("yyyy-MM-dd"),
                    department_id=int(dept_id),
                    designation=self._designation.text(),
                    category_id=int(cat_id),
                    mobile_number=self._mobile.text(),
                    address=self._address.toPlainText(),
                    is_active=True,
                )
            else:
                self.saved_employee = self._service.update_employee(
                    self._session,
                    employee_id=self._editing.id,
                    full_name=self._name.text(),
                    gender=self._gender.currentText(),
                    date_of_birth=self._dob.date().toString("yyyy-MM-dd"),
                    date_of_joining=self._doj.date().toString("yyyy-MM-dd"),
                    department_id=int(dept_id),
                    designation=self._designation.text(),
                    category_id=int(cat_id),
                    mobile_number=self._mobile.text(),
                    address=self._address.toPlainText(),
                )
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        except Exception as exc:
            self._banner.set_message(f"Unexpected error: {exc}", "danger")
            return
        self.accept()
