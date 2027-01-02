"""Phase 4 Attendance Settings page (administrator-configured, zero hardcoded hours/rates)."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QFormLayout,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from payroll_pro.exceptions import PayrollProError
from payroll_pro.money import paise_to_input_str, to_paise
from payroll_pro.security.permissions import Permission
from payroll_pro.services.attendance_service import WEEKDAY_NAMES
from payroll_pro.services.container import AppContext
from payroll_pro.ui import theme
from payroll_pro.ui.widgets import InfoBanner, PageHeader, make_card


class AttendanceSettingsPage(QWidget):
    """Configure working days, weekly offs, thresholds, duplicate window, and OT rates."""

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ctx = ctx

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        outer.addWidget(scroll)

        content = QWidget()
        root = QVBoxLayout(content)
        root.setContentsMargins(24, 20, 24, 24)
        root.setSpacing(14)
        scroll.setWidget(content)

        header = PageHeader(
            "Attendance Settings",
            "Configure company working days, weekly offs, shift thresholds, duplicate punch window, and overtime rates.",
        )
        self._save_btn = QPushButton("Save Settings")
        self._save_btn.setProperty("variant", "primary")
        self._save_btn.clicked.connect(self._on_save)
        header.actions_layout.addWidget(self._save_btn)
        root.addWidget(header)

        self._banner = InfoBanner()
        root.addWidget(self._banner)

        # Working days & Weekly off card
        days_card = make_card()
        dl = QVBoxLayout(days_card)
        dl.setContentsMargins(20, 16, 20, 16)
        dl.setSpacing(10)
        d_title = QLabel("Working Days & Weekly Off Configuration")
        d_title.setObjectName("CardTitle")
        dl.addWidget(d_title)

        grid = QGridLayout()
        grid.setSpacing(10)
        grid.addWidget(QLabel("<b>Day</b>"), 0, 0)
        grid.addWidget(QLabel("<b>Working Day</b>"), 0, 1)
        grid.addWidget(QLabel("<b>Weekly Off</b>"), 0, 2)

        self._wd_checks: dict[str, QCheckBox] = {}
        self._wo_checks: dict[str, QCheckBox] = {}
        for row_i, day in enumerate(WEEKDAY_NAMES, start=1):
            grid.addWidget(QLabel(day), row_i, 0)
            wd_c = QCheckBox()
            wo_c = QCheckBox()
            wd_c.toggled.connect(lambda checked, w=wo_c: w.setChecked(False) if checked else None)
            wo_c.toggled.connect(lambda checked, w=wd_c: w.setChecked(False) if checked else None)
            self._wd_checks[day] = wd_c
            self._wo_checks[day] = wo_c
            grid.addWidget(wd_c, row_i, 1, Qt.AlignmentFlag.AlignCenter)
            grid.addWidget(wo_c, row_i, 2, Qt.AlignmentFlag.AlignCenter)
        dl.addLayout(grid)
        root.addWidget(days_card)

        # Calculation settings card
        calc_card = make_card()
        cl = QVBoxLayout(calc_card)
        cl.setContentsMargins(20, 16, 20, 16)
        cl.setSpacing(10)
        c_title = QLabel("Attendance Calculation Thresholds")
        c_title.setObjectName("CardTitle")
        cl.addWidget(c_title)
        note = QLabel(
            "Values default to 0 until configured by an Administrator. No company working hours or statutory rates are hardcoded."
        )
        note.setStyleSheet(f"color: {theme.TEXT_MUTED}; font-size: 12px;")
        cl.addWidget(note)

        form = QFormLayout()
        form.setSpacing(10)
        self._full_day_min = QSpinBox()
        self._full_day_min.setRange(0, 1440)
        self._full_day_min.setSuffix(" min  (0 = use shift duration)")
        form.addRow("Full-Day Working Minutes", self._full_day_min)

        self._half_day_min = QSpinBox()
        self._half_day_min.setRange(0, 1440)
        self._half_day_min.setSuffix(" min")
        form.addRow("Half-Day Minimum Minutes", self._half_day_min)

        self._grace_min = QSpinBox()
        self._grace_min.setRange(0, 240)
        self._grace_min.setSuffix(" min")
        form.addRow("Default Grace Period", self._grace_min)

        self._dup_sec = QSpinBox()
        self._dup_sec.setRange(0, 3600)
        self._dup_sec.setSuffix(" seconds")
        form.addRow("Duplicate Punch Window", self._dup_sec)
        cl.addLayout(form)
        root.addWidget(calc_card)

        # Overtime eligibility & rates card
        ot_card = make_card()
        ol = QVBoxLayout(ot_card)
        ol.setContentsMargins(20, 16, 20, 16)
        ol.setSpacing(10)
        o_title = QLabel("Overtime Eligibility & Configurable Rates")
        o_title.setObjectName("CardTitle")
        ol.addWidget(o_title)

        ot_form = QFormLayout()
        ot_form.setSpacing(10)
        self._ot_enabled = QCheckBox("Enable overtime eligibility")
        ot_form.addRow("Overtime Tracking", self._ot_enabled)

        self._ot_min = QSpinBox()
        self._ot_min.setRange(0, 600)
        self._ot_min.setSuffix(" min")
        ot_form.addRow("Minimum Extra Time for OT", self._ot_min)

        self._rate_normal = QLineEdit("0.00")
        ot_form.addRow("Normal Day OT Rate (₹/hr)", self._rate_normal)

        self._rate_wo = QLineEdit("0.00")
        ot_form.addRow("Weekly Off OT Rate (₹/hr)", self._rate_wo)

        self._rate_hol = QLineEdit("0.00")
        ot_form.addRow("Holiday OT Rate (₹/hr)", self._rate_hol)
        ol.addLayout(ot_form)
        root.addWidget(ot_card)

        self._readonly_lbl = QLabel(
            "Only Administrators can modify Attendance Settings. You are viewing in read-only mode."
        )
        self._readonly_lbl.setStyleSheet(f"color: {theme.TEXT_MUTED}; font-size: 12px;")
        root.addWidget(self._readonly_lbl)
        root.addStretch()

    def refresh(self) -> None:
        self._banner.clear()
        session = self._ctx.auth.current_session
        if session is None:
            return
        can_edit = session.has_permission(Permission.ATTENDANCE_SETTINGS_MANAGE)
        self._save_btn.setEnabled(can_edit)
        self._readonly_lbl.setVisible(not can_edit)
        for w in [
            *self._wd_checks.values(),
            *self._wo_checks.values(),
            self._full_day_min,
            self._half_day_min,
            self._grace_min,
            self._dup_sec,
            self._ot_enabled,
            self._ot_min,
            self._rate_normal,
            self._rate_wo,
            self._rate_hol,
        ]:
            w.setEnabled(can_edit)

        try:
            s = self._ctx.attendance.get_settings(session)
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return

        for day in WEEKDAY_NAMES:
            self._wd_checks[day].setChecked(day in s.working_days)
            self._wo_checks[day].setChecked(day in s.weekly_off_days)
        self._full_day_min.setValue(s.full_day_minutes)
        self._half_day_min.setValue(s.half_day_minutes)
        self._grace_min.setValue(s.grace_period_minutes)
        self._dup_sec.setValue(s.duplicate_punch_window_seconds)
        self._ot_enabled.setChecked(s.ot_enabled)
        self._ot_min.setValue(s.ot_min_minutes)
        self._rate_normal.setText(paise_to_input_str(s.ot_rate_normal_paise))
        self._rate_wo.setText(paise_to_input_str(s.ot_rate_weekly_off_paise))
        self._rate_hol.setText(paise_to_input_str(s.ot_rate_holiday_paise))

    def _on_save(self) -> None:
        self._banner.clear()
        try:
            self._ctx.attendance.update_settings(
                self._ctx.auth.current_session,
                working_days=[d for d, cb in self._wd_checks.items() if cb.isChecked()],
                weekly_off_days=[d for d, cb in self._wo_checks.items() if cb.isChecked()],
                full_day_minutes=self._full_day_min.value(),
                half_day_minutes=self._half_day_min.value(),
                grace_period_minutes=self._grace_min.value(),
                duplicate_punch_window_seconds=self._dup_sec.value(),
                ot_enabled=self._ot_enabled.isChecked(),
                ot_min_minutes=self._ot_min.value(),
                ot_rate_normal_paise=to_paise(self._rate_normal.text() or "0", "Normal OT Rate"),
                ot_rate_weekly_off_paise=to_paise(self._rate_wo.text() or "0", "Weekly Off OT Rate"),
                ot_rate_holiday_paise=to_paise(self._rate_hol.text() or "0", "Holiday OT Rate"),
            )
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        self._banner.set_message("Attendance settings saved successfully.", "success")
        self.refresh()
