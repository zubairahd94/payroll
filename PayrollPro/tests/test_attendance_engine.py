"""Unit tests for the pure attendance, shift, and overtime calculation engine."""

from __future__ import annotations

from datetime import datetime

import pytest

from payroll_pro.exceptions import ValidationError
from payroll_pro.services.attendance_engine import (
    calc_ot_amount_paise,
    calculate_attendance,
    compute_shift_duration,
    deduplicate_punches,
    format_minutes_decimal,
    format_minutes_hhmm,
)


def test_shift_duration_regular_and_overnight() -> None:
    gross, net, overnight = compute_shift_duration("09:00", "18:00", 60)
    assert (gross, net, overnight) == (540, 480, False)

    gross_n, net_n, overnight_n = compute_shift_duration("22:00", "06:00", 30)
    assert (gross_n, net_n, overnight_n) == (480, 450, True)

    with pytest.raises(ValidationError):
        compute_shift_duration("09:00", "10:00", 90)


def test_deduplicate_punches_window() -> None:
    punches = [
        datetime(2027, 1, 5, 9, 0, 0),
        datetime(2027, 1, 5, 9, 0, 30),  # dup within 60s
        datetime(2027, 1, 5, 13, 0, 0),
        datetime(2027, 1, 5, 18, 5, 0),
        datetime(2027, 1, 5, 18, 5, 50),  # dup within 60s
    ]
    unique, dups = deduplicate_punches(punches, window_seconds=60)
    assert len(unique) == 3
    assert len(dups) == 2


def test_regular_shift_late_early_shortage_extra() -> None:
    res_late_early = calculate_attendance(
        attendance_date_str="2027-01-04",
        shift_start_str="09:00",
        shift_end_str="18:00",
        shift_break_minutes=60,
        shift_expected_net_minutes=480,
        shift_grace_minutes=10,
        is_overnight=False,
        in_time_str="09:25",
        out_time_str="17:40",
    )
    assert res_late_early.late_minutes == 25
    assert res_late_early.early_departure_minutes == 20
    assert res_late_early.gross_minutes == 495
    assert res_late_early.net_minutes == 435
    assert res_late_early.shortage_minutes == 45
    assert res_late_early.extra_minutes == 0
    assert res_late_early.is_missing_punch is False
    assert res_late_early.suggested_status == "Half Day"

    res_extra = calculate_attendance(
        attendance_date_str="2027-01-04",
        shift_start_str="09:00",
        shift_end_str="18:00",
        shift_break_minutes=60,
        shift_expected_net_minutes=480,
        shift_grace_minutes=10,
        is_overnight=False,
        in_time_str="09:08",  # within 10 min grace
        out_time_str="19:30",
    )
    assert res_extra.late_minutes == 0
    assert res_extra.early_departure_minutes == 0
    assert res_extra.extra_minutes == 82
    assert res_extra.suggested_status == "Present"


def test_overnight_shift_and_missing_punch() -> None:
    res = calculate_attendance(
        attendance_date_str="2027-01-04",
        shift_start_str="22:00",
        shift_end_str="06:00",
        shift_break_minutes=30,
        shift_expected_net_minutes=450,
        shift_grace_minutes=10,
        is_overnight=True,
        in_time_str="22:00",
        out_time_str="06:30",
    )
    assert res.gross_minutes == 510
    assert res.net_minutes == 480
    assert res.extra_minutes == 30
    assert res.suggested_status == "Present"

    miss = calculate_attendance(
        attendance_date_str="2027-01-04",
        shift_start_str="09:00",
        shift_end_str="18:00",
        shift_break_minutes=60,
        shift_expected_net_minutes=480,
        shift_grace_minutes=10,
        is_overnight=False,
        in_time_str="09:20",
        out_time_str="",
    )
    assert miss.is_missing_punch is True
    assert miss.late_minutes == 20
    assert miss.net_minutes == 0


def test_holiday_weekly_off_and_ot_calc() -> None:
    hol = calculate_attendance(
        attendance_date_str="2027-01-26",
        shift_start_str="09:00",
        shift_end_str="18:00",
        shift_break_minutes=60,
        shift_expected_net_minutes=480,
        shift_grace_minutes=0,
        is_overnight=False,
        in_time_str="",
        out_time_str="",
        is_holiday=True,
    )
    assert hol.suggested_status == "Holiday"
    assert hol.shortage_minutes == 0

    wo = calculate_attendance(
        attendance_date_str="2027-01-10",
        shift_start_str="09:00",
        shift_end_str="18:00",
        shift_break_minutes=60,
        shift_expected_net_minutes=480,
        shift_grace_minutes=0,
        is_overnight=False,
        in_time_str="",
        out_time_str="",
        is_weekly_off=True,
    )
    assert wo.suggested_status == "Weekly Off"

    # 90 minutes at ₹150.00/hr (15000 paise) -> ₹225.00 (22500 paise)
    assert calc_ot_amount_paise(90, 15000) == 22500
    assert format_minutes_hhmm(90) == "01:30"
    assert format_minutes_decimal(90) == "1.50"
