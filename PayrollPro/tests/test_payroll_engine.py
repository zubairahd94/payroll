"""Unit tests for the pure Phase 5 payroll & statutory calculation engine."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from payroll_pro.models import PayrollStatutoryConfig
from payroll_pro.services.payroll_engine import (
    apply_rounding,
    calc_lop_deduction_paise,
    compute_active_window,
    compute_divisor,
    compute_statutory,
    period_bounds,
)


def test_period_bounds_and_active_window_joiner_leaver() -> None:
    start, end, days = period_bounds(2027, 1)
    assert (start, end, days) == (date(2027, 1, 1), date(2027, 1, 31), 31)

    # Full month
    _, _, active = compute_active_window(start, end, "2024-01-01", None)
    assert active == 31

    # Mid-month joiner on Jan 16 -> Jan 16..31 = 16 days
    _, _, active_j = compute_active_window(start, end, "2027-01-16", None)
    assert active_j == 16

    # Mid-month leaver on Jan 10 -> Jan 1..10 = 10 days
    _, _, active_l = compute_active_window(start, end, "2024-01-01", "2027-01-10T10:00:00+00:00")
    assert active_l == 10

    # Joined after period end -> 0 days
    _, _, active_none = compute_active_window(start, end, "2027-02-01", None)
    assert active_none == 0


def test_divisor_lop_and_rounding_modes() -> None:
    assert compute_divisor(calc_method="CALENDAR_DAYS", calendar_days=31, scheduled_working_days=26, standard_working_days=25) == Decimal("31")
    assert compute_divisor(calc_method="FIXED_DAYS", calendar_days=31, scheduled_working_days=26, standard_working_days=25) == Decimal("25")
    assert compute_divisor(calc_method="WORKING_DAYS", calendar_days=31, scheduled_working_days=26, standard_working_days=25) == Decimal("26")

    # ₹30,000 (3,000,000 paise) over 30 days with 2.5 LOP days -> ₹2,500 (250,000 paise)
    assert calc_lop_deduction_paise(3_000_000, Decimal("2.5"), Decimal("30")) == 250_000

    # Rounding modes on ₹100.40 (10040 paise) & ₹100.60 (10060 paise)
    assert apply_rounding(10040, "NONE") == (10040, 0)
    assert apply_rounding(10040, "NEAREST_RUPEE") == (10000, -40)
    assert apply_rounding(10060, "NEAREST_RUPEE") == (10100, 40)
    assert apply_rounding(10010, "ROUND_UP") == (10100, 90)
    assert apply_rounding(10090, "ROUND_DOWN") == (10000, -90)


def test_statutory_employee_and_employer_separation_with_ceilings() -> None:
    cfgs = [
        PayrollStatutoryConfig(
            id=1, rule_code="PF", name="PF", effective_from="2026-01-01", calc_basis="BASIC",
            eligible_categories=("PF", "ESI + PF"), wage_ceiling_paise=1_500_000,
            employee_rate_percent="12.00", employer_rate_percent="12.00",
            fixed_employee_paise=0, fixed_employer_paise=0, is_enabled=True, updated_by=1, updated_at="",
        ),
        PayrollStatutoryConfig(
            id=2, rule_code="ESI", name="ESI", effective_from="2026-01-01", calc_basis="GROSS",
            eligible_categories=("ESI", "ESI + PF"), wage_ceiling_paise=2_100_000,
            employee_rate_percent="0.75", employer_rate_percent="3.25",
            fixed_employee_paise=0, fixed_employer_paise=0, is_enabled=True, updated_by=1, updated_at="",
        ),
        PayrollStatutoryConfig(
            id=3, rule_code="PT", name="PT", effective_from="2026-01-01", calc_basis="FIXED",
            eligible_categories=("PF", "ESI + PF", "Non"), wage_ceiling_paise=0,
            employee_rate_percent="0.00", employer_rate_percent="0.00",
            fixed_employee_paise=20_000, fixed_employer_paise=0, is_enabled=True, updated_by=1, updated_at="",
        ),
    ]

    # Eligible for PF (capped at ₹15,000), NOT eligible for ESI (gross ₹25,000 > ₹21,000 limit), PT fixed ₹200
    r = compute_statutory(
        configs=cfgs, period_end_iso="2027-01-31", category_name="ESI + PF",
        payable_basic_paise=2_000_000, payable_gross_paise=2_500_000,
    )
    assert r.employee_pf_paise == 180_000  # 12% of ₹15,000
    assert r.employer_pf_paise == 180_000
    assert r.employee_esi_paise == 0
    assert r.employer_esi_paise == 0
    assert r.employee_pt_paise == 20_000

    # 'Non' category gets neither PF nor ESI, only PT
    r_non = compute_statutory(
        configs=cfgs, period_end_iso="2027-01-31", category_name="Non",
        payable_basic_paise=1_000_000, payable_gross_paise=1_500_000,
    )
    assert (r_non.employee_pf_paise, r_non.employee_esi_paise, r_non.employee_pt_paise) == (0, 0, 20_000)
