"""Excel-style Employee-wise Monthly Attendance & Overtime Overview Grid (P / A / H / O)."""

from __future__ import annotations

import calendar
from datetime import date

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from payroll_pro.company_info import get_display_company_name
from payroll_pro.exceptions import PayrollProError
from payroll_pro.models import Employee, Shift
from payroll_pro.security.permissions import Permission
from payroll_pro.services.container import AppContext
from payroll_pro.ui import theme
from payroll_pro.ui.widgets import InfoBanner, PageHeader, make_card

_STATUS_TO_CODE: dict[str, str] = {
    "Present": "P",
    "Absent": "A",
    "Half Day": "H",
    "Weekly Off": "WO",
    "Holiday": "HD",
    "Leave": "L",
    "Work From Home": "W",
}

_CODE_COLORS: dict[str, tuple[str, str]] = {
    "P": ("#DCFCE7", "#166534"),   # Green
    "A": ("#FEE2E2", "#991B1B"),   # Red
    "H": ("#FEF3C7", "#92400E"),   # Amber
    "O": ("#DBEAFE", "#1E40AF"),   # Royal Blue
    "WO": ("#F1F5F9", "#475569"),  # Cool Gray
    "HD": ("#E2E8F0", "#334155"),  # Slate
    "L": ("#F3E8FF", "#6B21A8"),   # Purple
    "W": ("#E0F2FE", "#075985"),   # Sky
}

_SUMMARY_CODES: tuple[str, ...] = ("P", "A", "H", "O", "WO", "HD", "L")


class AttendanceOverviewPage(QWidget):
    """Spreadsheet-like monthly attendance matrix supporting direct P / A / H / O entry."""

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self._employees: list[Employee] = []
        self._shifts: list[Shift] = []
        self._days_in_month: int = 31
        self._year: int = date.today().year
        self._month: int = date.today().month
        self._loading: bool = False
        self._att_map: dict[tuple[int, int], tuple[str, str]] = {}
        self._ot_map: dict[tuple[int, int], int] = {}

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(10)

        header = PageHeader(
            "Attendance Overview (Excel View)",
            "Type directly in any day cell: P = Present, A = Absent, H = Half Day, O = Overtime, WO = Weekly Off, HD = Holiday, L = Leave.",
        )
        self._export_btn = QPushButton("Export Excel (.xlsx)")
        self._export_btn.clicked.connect(self._on_export_excel)
        header.actions_layout.addWidget(self._export_btn)
        root.addWidget(header)

        self._banner = InfoBanner()
        root.addWidget(self._banner)

        # Controls card
        ctrl = make_card()
        cl = QVBoxLayout(ctrl)
        cl.setContentsMargins(12, 10, 12, 10)
        cl.setSpacing(8)

        r1 = QHBoxLayout()
        r1.setSpacing(8)
        self._month_cb = QComboBox()
        for m in range(1, 13):
            self._month_cb.addItem(date(2000, m, 1).strftime("%B"), m)
        self._month_cb.setCurrentIndex(date.today().month - 1)
        self._year_sb = QSpinBox()
        self._year_sb.setRange(2000, 2100)
        self._year_sb.setValue(date.today().year)
        self._dept_cb = QComboBox()
        self._dept_cb.addItem("All Departments", None)
        self._search = QLineEdit()
        self._search.setPlaceholderText("Search Emp ID or name...")
        self._search.returnPressed.connect(self._load_grid)
        load_btn = QPushButton("Load Grid")
        load_btn.setProperty("variant", "primary")
        load_btn.clicked.connect(self._load_grid)
        r1.addWidget(QLabel("Month"))
        r1.addWidget(self._month_cb)
        r1.addWidget(QLabel("Year"))
        r1.addWidget(self._year_sb)
        r1.addWidget(self._dept_cb, 1)
        r1.addWidget(self._search, 1)
        r1.addWidget(load_btn)
        cl.addLayout(r1)

        r2 = QHBoxLayout()
        r2.setSpacing(10)
        self._shift_cb = QComboBox()
        self._shift_cb.setMinimumWidth(195)
        self._ot_hours = QDoubleSpinBox()
        self._ot_hours.setRange(0.5, 16.0)
        self._ot_hours.setSingleStep(0.5)
        self._ot_hours.setValue(2.0)
        self._ot_hours.setSuffix(" hrs")
        self._auto_approve_ot = QCheckBox("Auto-approve 'O' Overtime")
        r2.addWidget(QLabel("Default Shift:"))
        r2.addWidget(self._shift_cb)
        r2.addWidget(QLabel("OT Hours for 'O':"))
        r2.addWidget(self._ot_hours)
        r2.addWidget(self._auto_approve_ot)
        r2.addStretch()
        cl.addLayout(r2)

        legend = QLabel(
            "<b>Codes:</b>  P = Present  •  A = Absent  •  H = Half Day  •  O = Overtime  •  "
            "WO = Weekly Off  •  HD = Holiday  •  L = Leave  •  W = Work From Home"
        )
        legend.setStyleSheet(f"font-size: 11.5px; color: {theme.TEXT_SECONDARY};")
        cl.addWidget(legend)
        root.addWidget(ctrl)

        # Excel-style Grid
        card = make_card()
        tl = QVBoxLayout(card)
        tl.setContentsMargins(10, 10, 10, 10)
        self._table = QTableWidget(0, 0)
        self._table.setAlternatingRowColors(False)
        self._table.setStyleSheet("QTableWidget::item { padding: 0px 2px; }")
        self._table.verticalHeader().setVisible(False)
        self._table.verticalHeader().setDefaultSectionSize(30)
        self._table.itemChanged.connect(self._on_cell_changed)
        tl.addWidget(self._table, 1)
        root.addWidget(card, 1)

    def refresh(self) -> None:
        self._banner.clear()
        session = self._ctx.auth.current_session
        if session is None:
            return
        can_approve = session.has_permission(Permission.OVERTIME_APPROVE)
        self._auto_approve_ot.setEnabled(can_approve)
        if not can_approve:
            self._auto_approve_ot.setChecked(False)
        try:
            depts = self._ctx.masters.list_departments(session)
            self._shifts = [s for s in self._ctx.attendance.list_shifts(session) if s.is_active]
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return

        cur_d = self._dept_cb.currentData()
        self._dept_cb.blockSignals(True)
        self._dept_cb.clear()
        self._dept_cb.addItem("All Departments", None)
        for d in depts:
            self._dept_cb.addItem(d.name, d.id)
        self._dept_cb.setCurrentIndex(max(0, self._dept_cb.findData(cur_d)))
        self._dept_cb.blockSignals(False)

        cur_s = self._shift_cb.currentData()
        self._shift_cb.clear()
        if not self._shifts:
            self._shift_cb.addItem("(Create a shift first)", None)
        else:
            for sh in self._shifts:
                self._shift_cb.addItem(f"{sh.shift_code} — {sh.name}", sh.id)
            if cur_s is not None:
                self._shift_cb.setCurrentIndex(max(0, self._shift_cb.findData(cur_s)))

        self._load_grid()

    def _display_code(self, emp_id: int, day: int) -> tuple[str, str]:
        ot_min = self._ot_map.get((emp_id, day), 0)
        att_entry = self._att_map.get((emp_id, day))
        if ot_min > 0:
            hrs = ot_min / 60.0
            base = att_entry[0] if att_entry else "Present"
            return "O", f"{base} + Overtime ({hrs:.1f} hrs)"
        if att_entry:
            status, rem = att_entry
            return _STATUS_TO_CODE.get(status, ""), rem or status
        return "", ""

    def _style_cell(self, item: QTableWidgetItem, code: str, is_sunday: bool) -> None:
        item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        f = item.font()
        f.setBold(bool(code))
        item.setFont(f)
        if code in _CODE_COLORS:
            bg, fg = _CODE_COLORS[code]
            item.setBackground(QColor(bg))
            item.setForeground(QColor(fg))
        elif is_sunday:
            item.setBackground(QColor("#F8FAFC"))
            item.setForeground(QColor(theme.TEXT_MUTED))
        else:
            item.setBackground(QColor("#FFFFFF"))
            item.setForeground(QColor(theme.TEXT_PRIMARY))

    def _update_row_summary(self, row_idx: int, emp_id: int) -> None:
        counts = {k: 0 for k in _SUMMARY_CODES}
        for d in range(1, self._days_in_month + 1):
            code, _tip = self._display_code(emp_id, d)
            if code in counts:
                counts[code] += 1
        base_col = 3 + self._days_in_month
        for off, key in enumerate(_SUMMARY_CODES):
            it = self._table.item(row_idx, base_col + off)
            if it is None:
                it = QTableWidgetItem()
                it.setFlags(Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled)
                it.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self._table.setItem(row_idx, base_col + off, it)
            val = counts[key]
            it.setText(str(val) if val else "")
            if val and key in _CODE_COLORS:
                bg, fg = _CODE_COLORS[key]
                it.setBackground(QColor(bg))
                it.setForeground(QColor(fg))
            else:
                it.setBackground(QColor("#F8FAFC"))
                it.setForeground(QColor(theme.TEXT_MUTED))

    def _load_grid(self) -> None:
        session = self._ctx.auth.current_session
        if session is None:
            return
        self._year = self._year_sb.value()
        self._month = int(self._month_cb.currentData())
        self._days_in_month = calendar.monthrange(self._year, self._month)[1]
        dept_id = self._dept_cb.currentData()
        can_edit = session.has_permission(Permission.ATTENDANCE_MANAGE)

        try:
            self._employees, self._att_map, self._ot_map = self._ctx.attendance.get_monthly_grid(
                session,
                year=self._year,
                month=self._month,
                department_id=int(dept_id) if dept_id is not None else None,
                search=self._search.text(),
            )
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return

        headers = ["Emp ID", "Employee Name", "Dept"]
        sundays: set[int] = set()
        for d in range(1, self._days_in_month + 1):
            dt = date(self._year, self._month, d)
            headers.append(f"{d}\n{dt.strftime('%a')[0]}")
            if dt.weekday() == 6:
                sundays.add(d)
        headers.extend(list(_SUMMARY_CODES))

        self._loading = True
        try:
            self._table.clear()
            self._table.setColumnCount(len(headers))
            self._table.setHorizontalHeaderLabels(headers)
            self._table.setRowCount(len(self._employees))

            th = self._table.horizontalHeader()
            th.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
            th.setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
            th.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
            self._table.setColumnWidth(1, 185)
            for d in range(1, self._days_in_month + 1):
                c = 2 + d
                th.setSectionResizeMode(c, QHeaderView.ResizeMode.Fixed)
                self._table.setColumnWidth(c, 44)
            for off in range(len(_SUMMARY_CODES)):
                c = 3 + self._days_in_month + off
                th.setSectionResizeMode(c, QHeaderView.ResizeMode.Fixed)
                self._table.setColumnWidth(c, 42)

            ro_flags = Qt.ItemFlag.ItemIsSelectable | Qt.ItemFlag.ItemIsEnabled
            rw_flags = ro_flags | Qt.ItemFlag.ItemIsEditable

            for r_i, emp in enumerate(self._employees):
                c_id = QTableWidgetItem(emp.emp_code)
                c_id.setFlags(ro_flags)
                c_name = QTableWidgetItem(emp.full_name)
                c_name.setFlags(ro_flags)
                c_dept = QTableWidgetItem(emp.department_name)
                c_dept.setFlags(ro_flags)
                self._table.setItem(r_i, 0, c_id)
                self._table.setItem(r_i, 1, c_name)
                self._table.setItem(r_i, 2, c_dept)

                for d in range(1, self._days_in_month + 1):
                    code, tip = self._display_code(emp.id, d)
                    cell = QTableWidgetItem(code)
                    cell.setFlags(rw_flags if can_edit else ro_flags)
                    if tip:
                        cell.setToolTip(f"{emp.emp_code} • {self._year:04d}-{self._month:02d}-{d:02d}\n{tip}")
                    self._style_cell(cell, code, d in sundays)
                    self._table.setItem(r_i, 2 + d, cell)

                self._update_row_summary(r_i, emp.id)
        finally:
            self._loading = False

        if not self._shifts and can_edit:
            self._banner.set_message(
                "Create at least one active Shift under Shift Master before marking attendance in this grid.",
                "warning",
            )

    def _on_cell_changed(self, item: QTableWidgetItem) -> None:
        if self._loading:
            return
        row = item.row()
        col = item.column()
        if not (0 <= row < len(self._employees)):
            return
        if not (3 <= col < 3 + self._days_in_month):
            return

        emp = self._employees[row]
        day = col - 2
        iso_date = f"{self._year:04d}-{self._month:02d}-{day:02d}"
        raw_text = item.text().strip().upper()
        is_sunday = date(self._year, self._month, day).weekday() == 6

        if not raw_text:
            # Revert empty clear to saved code cleanly (never delete attendance silently)
            prev_code, _ = self._display_code(emp.id, day)
            self._loading = True
            item.setText(prev_code)
            self._style_cell(item, prev_code, is_sunday)
            self._loading = False
            return

        session = self._ctx.auth.current_session
        sh_id = self._shift_cb.currentData()
        try:
            saved_code = self._ctx.attendance.apply_grid_code(
                session,
                employee_id=emp.id,
                attendance_date=iso_date,
                code=raw_text,
                shift_id=int(sh_id) if sh_id is not None else None,
                ot_hours=self._ot_hours.value(),
                auto_approve_ot=self._auto_approve_ot.isChecked(),
            )
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            prev_code, _ = self._display_code(emp.id, day)
            self._loading = True
            item.setText(prev_code)
            self._style_cell(item, prev_code, is_sunday)
            self._loading = False
            return

        # Update local cache & UI immediately
        if saved_code == "O":
            if (emp.id, day) not in self._att_map or self._att_map[(emp.id, day)][0] == "Absent":
                self._att_map[(emp.id, day)] = ("Present", "Marked via Attendance Overview (O)")
            ot_min = int(round(self._ot_hours.value() * 60))
            if (emp.id, day) not in self._ot_map:
                self._ot_map[(emp.id, day)] = ot_min
        else:
            status_map = {
                "P": "Present", "A": "Absent", "H": "Half Day",
                "WO": "Weekly Off", "HD": "Holiday", "L": "Leave", "W": "Work From Home",
            }
            self._att_map[(emp.id, day)] = (status_map[saved_code], f"Grid entry ({saved_code})")

        self._loading = True
        item.setText(saved_code)
        code, tip = self._display_code(emp.id, day)
        item.setToolTip(f"{emp.emp_code} • {iso_date}\n{tip}")
        self._style_cell(item, code, is_sunday)
        self._update_row_summary(row, emp.id)
        self._loading = False
        self._banner.set_message(f"Saved {emp.emp_code} ({iso_date}) = {code}.", "success")

    def _on_export_excel(self) -> None:
        if not self._employees:
            self._banner.set_message("No employee rows to export.", "warning")
            return
        period_lbl = date(self._year, self._month, 1).strftime("%B_%Y")
        dest, _ = QFileDialog.getSaveFileName(
            self, "Export Attendance Overview Excel", f"Attendance_Overview_{period_lbl}.xlsx", "Excel Files (*.xlsx)"
        )
        if not dest:
            return
        wb = Workbook()
        ws = wb.active
        ws.title = f"{date(self._year, self._month, 1).strftime('%b %Y')}"[:31]
        co = get_display_company_name(self._ctx.db)
        ncols = 3 + self._days_in_month + len(_SUMMARY_CODES)
        ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=ncols)
        ws.cell(1, 1, f"{co} — Monthly Attendance Overview ({date(self._year, self._month, 1).strftime('%B %Y')})").font = Font(bold=True, size=13, color="FFFFFF")
        ws.cell(1, 1).fill = PatternFill("solid", fgColor="0F172A")

        headers = ["Emp ID", "Employee Name", "Department"] + [str(d) for d in range(1, self._days_in_month + 1)] + list(_SUMMARY_CODES)
        thin = Side(style="thin", color="CBD5E1")
        border = Border(left=thin, right=thin, top=thin, bottom=thin)
        for ci, h in enumerate(headers, start=1):
            c = ws.cell(3, ci, h)
            c.font = Font(bold=True, color="FFFFFF", size=9)
            c.fill = PatternFill("solid", fgColor="1E293B")
            c.alignment = Alignment(horizontal="center")
            c.border = border

        for r_i, emp in enumerate(self._employees, start=4):
            ws.cell(r_i, 1, emp.emp_code).border = border
            ws.cell(r_i, 2, emp.full_name).border = border
            ws.cell(r_i, 3, emp.department_name).border = border
            counts = {k: 0 for k in _SUMMARY_CODES}
            for d in range(1, self._days_in_month + 1):
                code, _ = self._display_code(emp.id, d)
                if code in counts:
                    counts[code] += 1
                cc = ws.cell(r_i, 3 + d, code)
                cc.alignment = Alignment(horizontal="center")
                cc.border = border
                if code in _CODE_COLORS:
                    bg, fg = _CODE_COLORS[code]
                    cc.fill = PatternFill("solid", fgColor=bg.lstrip("#"))
                    cc.font = Font(bold=True, color=fg.lstrip("#"), size=9)
            for off, key in enumerate(_SUMMARY_CODES):
                sc = ws.cell(r_i, 4 + self._days_in_month + off, counts[key])
                sc.alignment = Alignment(horizontal="center")
                sc.border = border

        ws.column_dimensions["A"].width = 12
        ws.column_dimensions["B"].width = 24
        ws.column_dimensions["C"].width = 16
        for ci in range(4, ncols + 1):
            ws.column_dimensions[get_column_letter(ci)].width = 5
        wb.save(dest)
        self._banner.set_message(f"Exported Attendance Overview to {dest}", "success")
