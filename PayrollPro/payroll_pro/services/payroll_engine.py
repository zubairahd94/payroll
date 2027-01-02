"""Pure, decimal-safe Phase 5 salary & statutory calculation engine (integer paise)."""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP
from typing import Iterable

from payroll_pro.models import PayrollStatutoryConfig
from payroll_pro.money import apply_percent_to_paise

_ONE = Decimal("1")
_HUNDRED = Decimal("100")


def period_bounds(year: int, month: int) -> tuple[date, date, int]:
    """Return (first_day, last_day, calendar_days) for a calendar month."""
    days = calendar.monthrange(int(year), int(month))[1]
    return date(int(year), int(month), 1), date(int(year), int(month), days), days


def apply_rounding(net_paise: int, rounding_mode: str) -> tuple[int, int]:
    """Apply configured rupee rounding to net_paise. Returns (rounded_net, diff_paise)."""
    mode = (rounding_mode or "NONE").upper()
    if mode == "NONE":
        return int(net_paise), 0
    rupees = Decimal(int(net_paise)) / _HUNDRED
    if mode == "NEAREST_RUPEE":
        rounded_r = rupees.quantize(_ONE, rounding=ROUND_HALF_UP)
    elif mode == "ROUND_UP":
        rounded_r = rupees.quantize(_ONE, rounding=ROUND_CEILING)
    elif mode == "ROUND_DOWN":
        rounded_r = rupees.quantize(_ONE, rounding=ROUND_FLOOR)
    else:
        return int(net_paise), 0
    rounded_paise = int(rounded_r * _HUNDRED)
    return rounded_paise, rounded_paise - int(net_paise)


def compute_active_window(
    period_start: date,
    period_end: date,
    date_of_joining_str: str,
    deactivated_at_str: str | None,
) -> tuple[date | None, date | None, int]:
    """Clamp an employee's employment window to [period_start, period_end].

    Returns (active_start, active_end, active_calendar_days). Returns (None, None, 0)
    if the employee was not active during any day of the period.
    """
    try:
        doj = date.fromisoformat(date_of_joining_str.strip()[:10])
    except (ValueError, AttributeError):
        doj = period_start

    exit_date: date | None = None
    if deactivated_at_str:
        try:
            exit_date = date.fromisoformat(deactivated_at_str.strip()[:10])
        except ValueError:
            exit_date = None

    eff_start = max(period_start, doj)
    eff_end = min(period_end, exit_date) if exit_date is not None else period_end
    if eff_end < eff_start:
        return None, None, 0
    return eff_start, eff_end, (eff_end - eff_start).days + 1


def compute_divisor(
    *,
    calc_method: str,
    calendar_days: int,
    scheduled_working_days: int,
    standard_working_days: int,
) -> Decimal:
    """Resolve the salary proration divisor according to Payroll Settings."""
    method = (calc_method or "CALENDAR_DAYS").upper()
    if method == "FIXED_DAYS" and standard_working_days > 0:
        return Decimal(int(standard_working_days))
    if method == "WORKING_DAYS" and scheduled_working_days > 0:
        return Decimal(int(scheduled_working_days))
    return Decimal(max(1, int(calendar_days)))


def calc_lop_deduction_paise(
    monthly_fixed_gross_paise: int,
    deduction_days: Decimal,
    divisor_days: Decimal,
) -> int:
    """Compute exact LOP / proration deduction in integer paise (capped at monthly gross)."""
    if monthly_fixed_gross_paise <= 0 or deduction_days <= 0 or divisor_days <= 0:
        return 0
    clamped = min(deduction_days, divisor_days)
    amt = (Decimal(int(monthly_fixed_gross_paise)) * clamped / divisor_days).quantize(
        _ONE, rounding=ROUND_HALF_UP
    )
    return min(int(monthly_fixed_gross_paise), max(0, int(amt)))


@dataclass(frozen=True)
class StatutoryCalcResult:
    employee_pf_paise: int
    employer_pf_paise: int
    employee_esi_paise: int
    employer_esi_paise: int
    employee_pt_paise: int
    employer_pt_paise: int
    applied_rules: tuple[str, ...]
    missing_enabled_rules: bool


def compute_statutory(
    *,
    configs: Iterable[PayrollStatutoryConfig],
    period_end_iso: str,
    category_name: str,
    payable_basic_paise: int,
    payable_gross_paise: int,
) -> StatutoryCalcResult:
    """Compute Employee & Employer statutory contributions strictly from DB configs.

    - Zero hardcoded percentages or wage ceilings.
    - Respects effective_from <= period_end (latest applicable row per rule_code).
    - Respects eligible_categories.
    - Keeps employer contributions strictly separate from employee deductions.
    """
    chosen: dict[str, PayrollStatutoryConfig] = {}
    for cfg in configs:
        if cfg.effective_from <= period_end_iso:
            prev = chosen.get(cfg.rule_code)
            if prev is None or cfg.effective_from >= prev.effective_from:
                chosen[cfg.rule_code] = cfg

    emp_pf = er_pf = emp_esi = er_esi = emp_pt = er_pt = 0
    applied: list[str] = []
    any_enabled = False

    for code in ("PF", "ESI", "PT"):
        cfg = chosen.get(code)
        if cfg is None or not cfg.is_enabled:
            continue
        any_enabled = True
        if cfg.eligible_categories and category_name not in cfg.eligible_categories:
            continue

        if cfg.calc_basis == "FIXED":
            e_amt = max(0, int(cfg.fixed_employee_paise))
            r_amt = max(0, int(cfg.fixed_employer_paise))
        else:
            raw_base = payable_basic_paise if cfg.calc_basis == "BASIC" else payable_gross_paise
            raw_base = max(0, int(raw_base))
            if code == "ESI" and cfg.wage_ceiling_paise > 0 and raw_base > cfg.wage_ceiling_paise:
                # ESI wage ceiling acts as eligibility threshold
                continue
            if code == "PF" and cfg.wage_ceiling_paise > 0:
                base = min(raw_base, cfg.wage_ceiling_paise)
            else:
                base = raw_base
            e_amt = apply_percent_to_paise(base, cfg.employee_rate_percent)
            r_amt = apply_percent_to_paise(base, cfg.employer_rate_percent)

        if code == "PF":
            emp_pf, er_pf = e_amt, r_amt
        elif code == "ESI":
            emp_esi, er_esi = e_amt, r_amt
        elif code == "PT":
            emp_pt, er_pt = e_amt, r_amt
        applied.append(f"{code} ({cfg.calc_basis}, eff {cfg.effective_from})")

    return StatutoryCalcResult(
        employee_pf_paise=emp_pf,
        employer_pf_paise=er_pf,
        employee_esi_paise=emp_esi,
        employer_esi_paise=er_esi,
        employee_pt_paise=emp_pt,
        employer_pt_paise=er_pt,
        applied_rules=tuple(applied),
        missing_enabled_rules=not any_enabled,
    )


def format_days(val: Decimal | str) -> str:
    """Format day counts cleanly (e.g., 26 -> '26', 25.5 -> '25.5')."""
    d = val if isinstance(val, Decimal) else Decimal(str(val))
    normalized = d.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP).normalize()
    text = f"{normalized:f}"
    return text if text != "-0" else "0"
