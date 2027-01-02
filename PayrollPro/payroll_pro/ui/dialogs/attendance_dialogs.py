"""Phase 4 dialogs for Shifts, Holidays, Attendance Entry/Bulk/History, Overtime, and Leaves."""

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
    AttendanceHistoryEntry,
    AttendanceRecord,
    Employee,
    Holiday,
    MasterItem,
    Shift,
)
from payroll_pro.money import paise_to_input_str, to_paise
from payroll_pro.services.attendance_engine import compute_shift_duration, format_minutes_hhmm
from payroll_pro.services.attendance_service import (
    ATTENDANCE_STATUSES,
    HOLIDAY_TYPES,
    LEAVE_TYPES,
    OT_TYPES,
)
from payroll_pro.services.container import AppContext
from payroll_pro.time_utils import format_display_timestamp
from payroll_pro.ui import theme
from payroll_pro.ui.widgets import InfoBanner


def _date_to_qdate(iso_str: str) -> QDate:
    try:
        d = date.fromisoformat(iso_str)
        return QDate(d.year, d.month, d.day)
    except ValueError:
        today = date.today()
        return QDate(today.year, today.month, today.day)


def _qdate_to_iso(qd: QDate) -> str:
    return qd.toString("yyyy-MM-dd")


class ShiftDialog(QDialog):
    """Create or edit a Shift Master definition (supports overnight shifts)."""

    def __init__(self, ctx: AppContext, shift: Shift | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self._shift = shift
        self.setWindowTitle("Edit Shift" if shift else "Add Shift")
        self.setMinimumWidth(440)

        root = QVBoxLayout(self)
        root.setSpacing(12)
        self._banner = InfoBanner()
        root.addWidget(self._banner)

        form = QFormLayout()
        form.setSpacing(10)

        self._name = QLineEdit(shift.name if shift else "")
        self._name.setPlaceholderText("e.g., General Shift, Night Shift")
        form.addRow("Shift Name *", self._name)

        self._start = QLineEdit(shift.start_time if shift else "09:00")
        self._start.setPlaceholderText("HH:MM (24-hour)")
        form.addRow("Start Time (HH:MM) *", self._start)

        self._end = QLineEdit(shift.end_time if shift else "18:00")
        self._end.setPlaceholderText("HH:MM (24-hour; <= start = overnight)")
        form.addRow("End Time (HH:MM) *", self._end)

        self._break = QSpinBox()
        self._break.setRange(0, 600)
        self._break.setSuffix(" min")
        self._break.setValue(shift.break_minutes if shift else 0)
        form.addRow("Break Duration", self._break)

        self._grace = QSpinBox()
        self._grace.setRange(0, 240)
        self._grace.setSuffix(" min")
        self._grace.setValue(shift.grace_period_minutes if shift else 0)
        form.addRow("Grace Period", self._grace)

        self._preview = QLabel("—")
        self._preview.setStyleSheet(f"color: {theme.PRIMARY_PRESSED}; font-weight: 600;")
        form.addRow("Calculated Duration", self._preview)

        self._active = QCheckBox("Active")
        self._active.setChecked(shift.is_active if shift else True)
        form.addRow("Status", self._active)

        root.addLayout(form)

        for w in (self._start, self._end):
            w.textChanged.connect(self._update_preview)
        self._break.valueChanged.connect(self._update_preview)
        self._update_preview()

        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        btns.accepted.connect(self._on_save)
        btns.rejected.connect(self.reject)
        root.addWidget(btns)

    def _update_preview(self) -> None:
        try:
            gross, net, overnight = compute_shift_duration(
                self._start.text(), self._end.text(), self._break.value()
            )
            tag = "  (Overnight shift)" if overnight else ""
            self._preview.setText(
                f"Gross {format_minutes_hhmm(gross)}  •  Net Working {format_minutes_hhmm(net)}{tag}"
            )
        except PayrollProError as exc:
            self._preview.setText(str(exc))

    def _on_save(self) -> None:
        self._banner.clear()
        session = self._ctx.auth.current_session
        try:
            if self._shift is None:
                self._ctx.attendance.create_shift(
                    session,
                    name=self._name.text(),
                    start_time=self._start.text(),
                    end_time=self._end.text(),
                    break_minutes=self._break.value(),
                    grace_period_minutes=self._grace.value(),
                    is_active=self._active.isChecked(),
                )
            else:
                self._ctx.attendance.update_shift(
                    session,
                    self._shift.id,
                    name=self._name.text(),
                    start_time=self._start.text(),
                    end_time=self._end.text(),
                    break_minutes=self._break.value(),
                    grace_period_minutes=self._grace.value(),
                    is_active=self._active.isChecked(),
                )
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        self.accept()


class AssignShiftDialog(QDialog):
    """Assign an active shift to one employee or an entire department."""

    def __init__(
        self,
        ctx: AppContext,
        shifts: list[Shift],
        departments: list[MasterItem],
        employees: list[Employee],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self.setWindowTitle("Assign Shift to Employee / Department")
        self.setMinimumWidth(460)
        self.assigned_count = 0

        root = QVBoxLayout(self)
        root.setSpacing(12)
        self._banner = InfoBanner()
        root.addWidget(self._banner)

        form = QFormLayout()
        form.setSpacing(10)

        self._mode = QComboBox()
        self._mode.addItem("Single Employee", "emp")
        self._mode.addItem("Entire Department (Active Employees)", "dept")
        self._mode.addItem("All Active Employees", "all")
        self._mode.currentIndexChanged.connect(self._toggle_target)
        form.addRow("Assign To", self._mode)

        self._emp = QComboBox()
        for e in employees:
            if e.is_active:
                self._emp.addItem(f"{e.emp_code} — {e.full_name}", e.id)
        form.addRow("Employee", self._emp)

        self._dept = QComboBox()
        for d in departments:
            if d.is_active:
                self._dept.addItem(d.name, d.id)
        form.addRow("Department", self._dept)

        self._shift = QComboBox()
        for s in shifts:
            if s.is_active:
                ov = " (Overnight)" if s.is_overnight else ""
                self._shift.addItem(f"{s.shift_code} — {s.name} ({s.start_time}-{s.end_time}{ov})", s.id)
        form.addRow("Shift *", self._shift)

        self._eff = QDateEdit()
        self._eff.setCalendarPopup(True)
        self._eff.setDisplayFormat("yyyy-MM-dd")
        self._eff.setDate(QDate.currentDate())
        form.addRow("Effective From *", self._eff)

        root.addLayout(form)
        self._toggle_target()

        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        btns.accepted.connect(self._on_save)
        btns.rejected.connect(self.reject)
        root.addWidget(btns)

    def _toggle_target(self) -> None:
        mode = self._mode.currentData()
        self._emp.setEnabled(mode == "emp")
        self._dept.setEnabled(mode == "dept")

    def _on_save(self) -> None:
        self._banner.clear()
        shift_id = self._shift.currentData()
        if shift_id is None:
            self._banner.set_message("Please create and activate at least one shift first.", "warning")
            return
        session = self._ctx.auth.current_session
        eff = _qdate_to_iso(self._eff.date())
        mode = self._mode.currentData()
        try:
            if mode == "emp":
                emp_id = self._emp.currentData()
                if emp_id is None:
                    self._banner.set_message("Please select an active employee.", "warning")
                    return
                self._ctx.attendance.assign_shift(
                    session, employee_id=int(emp_id), shift_id=int(shift_id), effective_from=eff
                )
                self.assigned_count = 1
            elif mode == "dept":
                dept_id = self._dept.currentData()
                if dept_id is None:
                    self._banner.set_message("Please select an active department.", "warning")
                    return
                self.assigned_count = self._ctx.attendance.assign_shift_bulk(
                    session, department_id=int(dept_id), shift_id=int(shift_id), effective_from=eff
                )
            else:
                self.assigned_count = self._ctx.attendance.assign_shift_bulk(
                    session, department_id=None, shift_id=int(shift_id), effective_from=eff
                )
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        self.accept()


class HolidayDialog(QDialog):
    """Add or edit a company holiday."""

    def __init__(self, ctx: AppContext, holiday: Holiday | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self._holiday = holiday
        self.setWindowTitle("Edit Holiday" if holiday else "Add Holiday")
        self.setMinimumWidth(420)

        root = QVBoxLayout(self)
        root.setSpacing(12)
        self._banner = InfoBanner()
        root.addWidget(self._banner)

        form = QFormLayout()
        form.setSpacing(10)

        self._name = QLineEdit(holiday.name if holiday else "")
        self._name.setPlaceholderText("e.g., Republic Day")
        form.addRow("Holiday Name *", self._name)

        self._date = QDateEdit()
        self._date.setCalendarPopup(True)
        self._date.setDisplayFormat("yyyy-MM-dd")
        self._date.setDate(_date_to_qdate(holiday.holiday_date) if holiday else QDate.currentDate())
        form.addRow("Holiday Date *", self._date)

        self._type = QComboBox()
        self._type.addItems(list(HOLIDAY_TYPES))
        if holiday and holiday.holiday_type in HOLIDAY_TYPES:
            self._type.setCurrentText(holiday.holiday_type)
        form.addRow("Holiday Type *", self._type)

        self._remarks = QLineEdit(holiday.remarks if holiday else "")
        form.addRow("Remarks", self._remarks)

        self._active = QCheckBox("Active")
        self._active.setChecked(holiday.is_active if holiday else True)
        form.addRow("Status", self._active)

        root.addLayout(form)
        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        btns.accepted.connect(self._on_save)
        btns.rejected.connect(self.reject)
        root.addWidget(btns)

    def _on_save(self) -> None:
        self._banner.clear()
        session = self._ctx.auth.current_session
        try:
            if self._holiday is None:
                self._ctx.attendance.create_holiday(
                    session,
                    name=self._name.text(),
                    holiday_date=_qdate_to_iso(self._date.date()),
                    holiday_type=self._type.currentText(),
                    remarks=self._remarks.text(),
                    is_active=self._active.isChecked(),
                )
            else:
                self._ctx.attendance.update_holiday(
                    session,
                    self._holiday.id,
                    name=self._name.text(),
                    holiday_date=_qdate_to_iso(self._date.date()),
                    holiday_type=self._type.currentText(),
                    remarks=self._remarks.text(),
                    is_active=self._active.isChecked(),
                )
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        self.accept()


class AttendanceEntryDialog(QDialog):
    """Create or manually correct a single attendance entry."""

    def __init__(
        self,
        ctx: AppContext,
        shifts: list[Shift],
        employees: list[Employee],
        record: AttendanceRecord | None = None,
        default_date: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self._record = record
        self.setWindowTitle("Edit Attendance Entry" if record else "Add Attendance Entry")
        self.setMinimumWidth(460)

        root = QVBoxLayout(self)
        root.setSpacing(12)
        self._banner = InfoBanner()
        root.addWidget(self._banner)

        form = QFormLayout()
        form.setSpacing(10)

        self._emp = QComboBox()
        for e in employees:
            self._emp.addItem(f"{e.emp_code} — {e.full_name} ({e.department_name})", e.id)
        if record:
            idx = self._emp.findData(record.employee_id)
            if idx >= 0:
                self._emp.setCurrentIndex(idx)
            self._emp.setEnabled(False)
        form.addRow("Employee *", self._emp)

        self._date = QDateEdit()
        self._date.setCalendarPopup(True)
        self._date.setDisplayFormat("yyyy-MM-dd")
        self._date.setDate(
            _date_to_qdate(record.attendance_date)
            if record
            else (_date_to_qdate(default_date) if default_date else QDate.currentDate())
        )
        if record:
            self._date.setEnabled(False)
        form.addRow("Date *", self._date)

        self._shift = QComboBox()
        for s in shifts:
            if s.is_active or (record and s.id == record.shift_id):
                self._shift.addItem(f"{s.shift_code} — {s.name} ({s.start_time}-{s.end_time})", s.id)
        if record:
            s_idx = self._shift.findData(record.shift_id)
            if s_idx >= 0:
                self._shift.setCurrentIndex(s_idx)
            self._shift.setEnabled(False)
        form.addRow("Shift *", self._shift)

        self._in = QLineEdit(record.in_time if record else "")
        self._in.setPlaceholderText("HH:MM (optional for Absent/Leave/Holiday/WO)")
        form.addRow("In Time (HH:MM)", self._in)

        self._out = QLineEdit(record.out_time if record else "")
        self._out.setPlaceholderText("HH:MM")
        form.addRow("Out Time (HH:MM)", self._out)

        self._break = QSpinBox()
        self._break.setRange(0, 600)
        self._break.setSpecialValueText("Use Shift Break")
        self._break.setSuffix(" min")
        self._break.setValue(record.break_minutes if record else 0)
        form.addRow("Break Override", self._break)

        self._status = QComboBox()
        self._status.addItem("Auto-calculate from Punches / Day", "")
        for st in ATTENDANCE_STATUSES:
            self._status.addItem(st, st)
        if record:
            st_i = self._status.findData(record.status)
            if st_i >= 0:
                self._status.setCurrentIndex(st_i)
        form.addRow("Status", self._status)

        self._remarks = QLineEdit(record.remarks if record else "")
        self._remarks.setPlaceholderText("Optional remarks / correction reason")
        form.addRow("Remarks", self._remarks)

        root.addLayout(form)
        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        btns.accepted.connect(self._on_save)
        btns.rejected.connect(self.reject)
        root.addWidget(btns)

    def _on_save(self) -> None:
        self._banner.clear()
        session = self._ctx.auth.current_session
        st_val = self._status.currentData() or None
        brk = self._break.value() if self._break.value() > 0 else None
        try:
            if self._record is None:
                emp_id = self._emp.currentData()
                shift_id = self._shift.currentData()
                if emp_id is None or shift_id is None:
                    self._banner.set_message("Please select an employee and an active shift.", "warning")
                    return
                self._ctx.attendance.record_attendance(
                    session,
                    employee_id=int(emp_id),
                    attendance_date=_qdate_to_iso(self._date.date()),
                    shift_id=int(shift_id),
                    in_time=self._in.text(),
                    out_time=self._out.text(),
                    break_minutes=brk,
                    status=st_val,
                    remarks=self._remarks.text(),
                )
            else:
                self._ctx.attendance.update_attendance(
                    session,
                    self._record.id,
                    in_time=self._in.text(),
                    out_time=self._out.text(),
                    break_minutes=brk,
                    status=st_val,
                    remarks=self._remarks.text(),
                )
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        self.accept()


class BulkAttendanceDialog(QDialog):
    """Bulk / department-wise attendance entry dialog."""

    def __init__(
        self,
        ctx: AppContext,
        shifts: list[Shift],
        departments: list[MasterItem],
        default_date: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self.result_counts = (0, 0)
        self.setWindowTitle("Bulk / Department-wise Attendance Entry")
        self.setMinimumWidth(460)

        root = QVBoxLayout(self)
        root.setSpacing(12)
        self._banner = InfoBanner()
        root.addWidget(self._banner)

        form = QFormLayout()
        form.setSpacing(10)

        self._date = QDateEdit()
        self._date.setCalendarPopup(True)
        self._date.setDisplayFormat("yyyy-MM-dd")
        self._date.setDate(_date_to_qdate(default_date) if default_date else QDate.currentDate())
        form.addRow("Attendance Date *", self._date)

        self._dept = QComboBox()
        self._dept.addItem("All Active Employees", None)
        for d in departments:
            if d.is_active:
                self._dept.addItem(d.name, d.id)
        form.addRow("Department", self._dept)

        self._shift = QComboBox()
        for s in shifts:
            if s.is_active:
                self._shift.addItem(f"{s.shift_code} — {s.name} ({s.start_time}-{s.end_time})", s.id)
        form.addRow("Shift *", self._shift)

        self._status = QComboBox()
        self._status.addItems(list(ATTENDANCE_STATUSES))
        form.addRow("Status *", self._status)

        self._in = QLineEdit()
        self._in.setPlaceholderText("HH:MM (optional)")
        form.addRow("In Time (optional)", self._in)

        self._out = QLineEdit()
        self._out.setPlaceholderText("HH:MM (optional)")
        form.addRow("Out Time (optional)", self._out)

        self._remarks = QLineEdit()
        self._remarks.setPlaceholderText("e.g., Bulk department entry")
        form.addRow("Remarks", self._remarks)

        root.addLayout(form)
        hint = QLabel("Duplicate entries for the same employee, date, and shift are skipped safely.")
        hint.setStyleSheet(f"color: {theme.TEXT_MUTED}; font-size: 11.5px;")
        root.addWidget(hint)

        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        btns.accepted.connect(self._on_save)
        btns.rejected.connect(self.reject)
        root.addWidget(btns)

    def _on_save(self) -> None:
        self._banner.clear()
        shift_id = self._shift.currentData()
        if shift_id is None:
            self._banner.set_message("Please create and activate a shift first.", "warning")
            return
        dept_id = self._dept.currentData()
        try:
            self.result_counts = self._ctx.attendance.record_bulk_attendance(
                self._ctx.auth.current_session,
                attendance_date=_qdate_to_iso(self._date.date()),
                shift_id=int(shift_id),
                status=self._status.currentText(),
                department_id=int(dept_id) if dept_id is not None else None,
                in_time=self._in.text(),
                out_time=self._out.text(),
                remarks=self._remarks.text(),
            )
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        self.accept()


class AttendanceHistoryDialog(QDialog):
    """Read-only audit history timeline for an attendance record."""

    def __init__(self, record: AttendanceRecord, history: list[AttendanceHistoryEntry], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Attendance History — {record.emp_code} ({record.attendance_date})")
        self.resize(740, 420)

        root = QVBoxLayout(self)
        root.setSpacing(10)
        hdr = QLabel(
            f"<b>{record.emp_code} — {record.employee_name}</b>  •  {record.attendance_date}  •  "
            f"Shift: {record.shift_code}  •  Current: {record.status} ({record.approval_status})"
        )
        root.addWidget(hdr)

        table = QTableWidget(len(history), 4)
        table.setHorizontalHeaderLabels(["Timestamp", "Event", "User", "Summary / Changes"])
        table.setAlternatingRowColors(True)
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        table.verticalHeader().setVisible(False)
        for i, h in enumerate(history):
            table.setItem(i, 0, QTableWidgetItem(format_display_timestamp(h.created_at)))
            table.setItem(i, 1, QTableWidgetItem(h.event_type))
            table.setItem(i, 2, QTableWidgetItem(h.actor_username))
            detail = h.summary
            if h.changes:
                detail += f"  [{h.changes}]"
            table.setItem(i, 3, QTableWidgetItem(detail))
        th = table.horizontalHeader()
        th.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        th.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        th.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        th.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        root.addWidget(table, 1)

        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        btns.rejected.connect(self.reject)
        btns.accepted.connect(self.accept)
        root.addWidget(btns)


class OvertimeDialog(QDialog):
    """Submit a new Overtime entry using configurable rates."""

    def __init__(self, ctx: AppContext, employees: list[Employee], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self.setWindowTitle("Record Overtime Entry")
        self.setMinimumWidth(460)

        root = QVBoxLayout(self)
        root.setSpacing(12)
        self._banner = InfoBanner()
        root.addWidget(self._banner)

        settings = None
        try:
            settings = ctx.attendance.get_settings(ctx.auth.current_session)
        except PayrollProError:
            pass
        self._settings = settings

        form = QFormLayout()
        form.setSpacing(10)

        self._emp = QComboBox()
        for e in employees:
            if e.is_active:
                self._emp.addItem(f"{e.emp_code} — {e.full_name}", e.id)
        form.addRow("Employee *", self._emp)

        self._date = QDateEdit()
        self._date.setCalendarPopup(True)
        self._date.setDisplayFormat("yyyy-MM-dd")
        self._date.setDate(QDate.currentDate())
        form.addRow("Overtime Date *", self._date)

        self._type = QComboBox()
        self._type.addItems(list(OT_TYPES))
        self._type.currentTextChanged.connect(self._apply_default_rate)
        form.addRow("OT Type *", self._type)

        self._reg_min = QSpinBox()
        self._reg_min.setRange(0, 1440)
        self._reg_min.setSuffix(" min")
        form.addRow("Regular Working Mins", self._reg_min)

        self._ot_min = QSpinBox()
        self._ot_min.setRange(1, 1440)
        self._ot_min.setValue(60)
        self._ot_min.setSuffix(" min")
        form.addRow("Overtime Duration *", self._ot_min)

        self._rate = QLineEdit()
        self._rate.setPlaceholderText("₹ per hour (leave blank for settings default)")
        form.addRow("OT Rate (₹/hr)", self._rate)

        self._reason = QLineEdit()
        self._reason.setPlaceholderText("e.g., Urgent production batch")
        form.addRow("Reason *", self._reason)

        self._remarks = QLineEdit()
        form.addRow("Remarks", self._remarks)

        root.addLayout(form)
        self._apply_default_rate(self._type.currentText())

        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        btns.accepted.connect(self._on_save)
        btns.rejected.connect(self.reject)
        root.addWidget(btns)

    def _apply_default_rate(self, ot_type: str) -> None:
        if self._settings is None:
            return
        if ot_type == "Weekly Off":
            p = self._settings.ot_rate_weekly_off_paise
        elif ot_type == "Holiday":
            p = self._settings.ot_rate_holiday_paise
        else:
            p = self._settings.ot_rate_normal_paise
        self._rate.setText(paise_to_input_str(p) if p > 0 else "")

    def _on_save(self) -> None:
        self._banner.clear()
        emp_id = self._emp.currentData()
        if emp_id is None:
            self._banner.set_message("Please select an active employee.", "warning")
            return
        raw_rate = self._rate.text().strip()
        rate_paise: int | None = None
        try:
            if raw_rate:
                rate_paise = to_paise(raw_rate, "OT Rate")
            self._ctx.attendance.record_overtime(
                self._ctx.auth.current_session,
                employee_id=int(emp_id),
                ot_date=_qdate_to_iso(self._date.date()),
                ot_type=self._type.currentText(),
                regular_minutes=self._reg_min.value(),
                ot_minutes=self._ot_min.value(),
                reason=self._reason.text(),
                rate_paise_per_hr=rate_paise,
                remarks=self._remarks.text(),
            )
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        self.accept()


class LeaveDialog(QDialog):
    """Record a basic leave request."""

    def __init__(self, ctx: AppContext, employees: list[Employee], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self.setWindowTitle("Record Leave Entry")
        self.setMinimumWidth(440)

        root = QVBoxLayout(self)
        root.setSpacing(12)
        self._banner = InfoBanner()
        root.addWidget(self._banner)

        form = QFormLayout()
        form.setSpacing(10)

        self._emp = QComboBox()
        for e in employees:
            if e.is_active:
                self._emp.addItem(f"{e.emp_code} — {e.full_name}", e.id)
        form.addRow("Employee *", self._emp)

        self._date = QDateEdit()
        self._date.setCalendarPopup(True)
        self._date.setDisplayFormat("yyyy-MM-dd")
        self._date.setDate(QDate.currentDate())
        form.addRow("Leave Date *", self._date)

        self._type = QComboBox()
        self._type.addItems(list(LEAVE_TYPES))
        form.addRow("Leave Type *", self._type)

        self._days = QLineEdit("1")
        self._days.setPlaceholderText("e.g., 0.5, 1, 2")
        form.addRow("Number of Days *", self._days)

        self._reason = QLineEdit()
        self._reason.setPlaceholderText("Reason for leave")
        form.addRow("Reason *", self._reason)

        root.addLayout(form)
        btns = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        btns.accepted.connect(self._on_save)
        btns.rejected.connect(self.reject)
        root.addWidget(btns)

    def _on_save(self) -> None:
        self._banner.clear()
        emp_id = self._emp.currentData()
        if emp_id is None:
            self._banner.set_message("Please select an active employee.", "warning")
            return
        try:
            self._ctx.attendance.record_leave(
                self._ctx.auth.current_session,
                employee_id=int(emp_id),
                leave_date=_qdate_to_iso(self._date.date()),
                leave_type=self._type.currentText(),
                num_days=self._days.text(),
                reason=self._reason.text(),
            )
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        self.accept()
