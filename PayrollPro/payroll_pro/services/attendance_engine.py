"""Pure attendance, shift, and overtime calculation engine (zero hardcoded hours/rates)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal, ROUND_HALF_UP

from payroll_pro.exceptions import ValidationError


def parse_hhmm(raw: str, label: str = "Time") -> time:
    """Parse an HH:MM (24-hour) string strictly."""
    text = raw.strip()
    parts = text.split(":")
    if len(parts) not in (2, 3):
        raise ValidationError(f"{label} must use HH:MM format (24-hour clock).")
    try:
        hour = int(parts[0])
        minute = int(parts[1])
        second = int(parts[2]) if len(parts) == 3 else 0
    except ValueError as exc:
        raise ValidationError(f"{label} must use HH:MM format (24-hour clock).") from exc
    if not (0 <= hour <= 23 and 0 <= minute <= 59 and 0 <= second <= 59):
        raise ValidationError(f"{label} is out of range (expected 00:00–23:59).")
    return time(hour=hour, minute=minute, second=second)


def format_minutes_hhmm(minutes: int) -> str:
    """Format integer minutes as 'HH:MM', e.g., 510 -> '08:30'."""
    m = max(0, int(minutes))
    hours, mins = divmod(m, 60)
    return f"{hours:02d}:{mins:02d}"


def format_minutes_decimal(minutes: int) -> str:
    """Format integer minutes as decimal hours with 2 dp, e.g., 510 -> '8.50'."""
    hrs = (Decimal(max(0, int(minutes))) / Decimal("60")).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )
    return f"{hrs:.2f}"


def compute_shift_duration(
    start_time_str: str,
    end_time_str: str,
    break_minutes: int,
) -> tuple[int, int, bool]:
    """Return (gross_minutes, net_working_minutes, is_overnight) for a shift."""
    start_t = parse_hhmm(start_time_str, "Start Time")
    end_t = parse_hhmm(end_time_str, "End Time")
    if break_minutes < 0:
        raise ValidationError("Break duration cannot be negative.")
    anchor = date(2000, 1, 1)
    start_dt = datetime.combine(anchor, start_t)
    end_dt = datetime.combine(anchor, end_t)
    is_overnight = end_dt <= start_dt
    if is_overnight:
        end_dt += timedelta(days=1)
    gross = int((end_dt - start_dt).total_seconds() // 60)
    net = gross - int(break_minutes)
    if net <= 0:
        raise ValidationError("Shift working hours after break must be greater than zero.")
    return gross, net, is_overnight


def calc_ot_amount_paise(ot_minutes: int, rate_paise_per_hr: int) -> int:
    """Compute exact overtime payout in integer paise using Decimal ROUND_HALF_UP."""
    if ot_minutes <= 0 or rate_paise_per_hr <= 0:
        return 0
    return int(
        (Decimal(int(ot_minutes)) * Decimal(int(rate_paise_per_hr)) / Decimal("60")).quantize(
            Decimal("1"), rounding=ROUND_HALF_UP
        )
    )


def deduplicate_punches(
    punches: list[datetime],
    window_seconds: int = 60,
) -> tuple[list[datetime], list[datetime]]:
    """Split sorted punch datetimes into (unique_punches, duplicate_punches)."""
    if not punches:
        return [], []
    ordered = sorted(punches)
    unique: list[datetime] = [ordered[0]]
    dups: list[datetime] = []
    window = max(0, int(window_seconds))
    for p in ordered[1:]:
        delta = (p - unique[-1]).total_seconds()
        if delta <= window:
            dups.append(p)
        else:
            unique.append(p)
    return unique, dups


@dataclass(frozen=True)
class AttendanceCalcResult:
    in_time: str
    out_time: str
    break_minutes: int
    gross_minutes: int
    net_minutes: int
    late_minutes: int
    early_departure_minutes: int
    shortage_minutes: int
    extra_minutes: int
    is_missing_punch: bool
    suggested_status: str


def calculate_attendance(
    *,
    attendance_date_str: str,
    shift_start_str: str,
    shift_end_str: str,
    shift_break_minutes: int,
    shift_expected_net_minutes: int,
    shift_grace_minutes: int,
    is_overnight: bool,
    in_time_str: str,
    out_time_str: str,
    break_override_minutes: int | None = None,
    settings_full_day_minutes: int = 0,
    settings_half_day_minutes: int = 0,
    is_holiday: bool = False,
    is_weekly_off: bool = False,
    explicit_status: str | None = None,
) -> AttendanceCalcResult:
    """Compute working hours, late arrival, early departure, shortage, extra hours, and status."""
    att_date = date.fromisoformat(attendance_date_str)
    s_start = datetime.combine(att_date, parse_hhmm(shift_start_str, "Shift Start"))
    s_end = datetime.combine(
        att_date + (timedelta(days=1) if is_overnight else timedelta(days=0)),
        parse_hhmm(shift_end_str, "Shift End"),
    )
    break_min = int(shift_break_minutes if break_override_minutes is None else break_override_minutes)
    if break_min < 0:
        raise ValidationError("Break duration cannot be negative.")

    expected_net = shift_expected_net_minutes if shift_expected_net_minutes > 0 else settings_full_day_minutes
    half_threshold = settings_half_day_minutes if settings_half_day_minutes > 0 else (expected_net // 2 if expected_net > 0 else 0)

    clean_in = in_time_str.strip()
    clean_out = out_time_str.strip()

    # Non-punch statuses (Holiday / Weekly Off / Leave / Absent) with no punches
    if not clean_in and not clean_out:
        if explicit_status:
            st = explicit_status
        elif is_holiday:
            st = "Holiday"
        elif is_weekly_off:
            st = "Weekly Off"
        else:
            st = "Absent"
        return AttendanceCalcResult(
            in_time="",
            out_time="",
            break_minutes=0,
            gross_minutes=0,
            net_minutes=0,
            late_minutes=0,
            early_departure_minutes=0,
            shortage_minutes=expected_net if st == "Absent" else 0,
            extra_minutes=0,
            is_missing_punch=False,
            suggested_status=st,
        )

    # Single punch -> Missing Punch!
    if bool(clean_in) != bool(clean_out):
        norm_in = parse_hhmm(clean_in, "In Time").strftime("%H:%M") if clean_in else ""
        norm_out = parse_hhmm(clean_out, "Out Time").strftime("%H:%M") if clean_out else ""
        st = explicit_status or ("Holiday" if is_holiday else ("Weekly Off" if is_weekly_off else "Present"))
        late_min = 0
        if clean_in:
            in_dt = datetime.combine(att_date, parse_hhmm(clean_in, "In Time"))
            grace_end = s_start + timedelta(minutes=max(0, int(shift_grace_minutes)))
            if in_dt > grace_end:
                late_min = int((in_dt - s_start).total_seconds() // 60)
        return AttendanceCalcResult(
            in_time=norm_in,
            out_time=norm_out,
            break_minutes=break_min,
            gross_minutes=0,
            net_minutes=0,
            late_minutes=late_min,
            early_departure_minutes=0,
            shortage_minutes=0,
            extra_minutes=0,
            is_missing_punch=True,
            suggested_status=st,
        )

    # Both In and Out provided
    in_t = parse_hhmm(clean_in, "In Time")
    out_t = parse_hhmm(clean_out, "Out Time")
    in_dt = datetime.combine(att_date, in_t)
    out_dt = datetime.combine(att_date, out_t)
    if out_dt <= in_dt:
        if is_overnight:
            out_dt += timedelta(days=1)
        else:
            raise ValidationError("Out Time must be later than In Time for a non-overnight shift.")

    gross = int((out_dt - in_dt).total_seconds() // 60)
    net = max(0, gross - break_min)

    grace_end = s_start + timedelta(minutes=max(0, int(shift_grace_minutes)))
    late_min = int((in_dt - s_start).total_seconds() // 60) if in_dt > grace_end else 0
    early_min = int((s_end - out_dt).total_seconds() // 60) if out_dt < s_end else 0
    shortage = max(0, expected_net - net) if (expected_net > 0 and not is_holiday and not is_weekly_off) else 0
    extra = max(0, net - expected_net) if expected_net > 0 else 0

    if explicit_status:
        st = explicit_status
    elif is_holiday:
        st = "Holiday"
    elif is_weekly_off:
        st = "Weekly Off"
    elif expected_net > 0 and net < expected_net and half_threshold > 0 and net >= half_threshold:
        st = "Half Day"
    else:
        st = "Present"

    return AttendanceCalcResult(
        in_time=in_t.strftime("%H:%M"),
        out_time=out_t.strftime("%H:%M"),
        break_minutes=break_min,
        gross_minutes=gross,
        net_minutes=net,
        late_minutes=max(0, late_min),
        early_departure_minutes=max(0, early_min),
        shortage_minutes=shortage,
        extra_minutes=extra,
        is_missing_punch=False,
        suggested_status=st,
    )
