"""Tests for decimal-safe integer-paise monetary helpers."""

from __future__ import annotations

import pytest

from payroll_pro.exceptions import ValidationError
from payroll_pro.money import (
    apply_percent_to_paise,
    calc_percentage_str,
    format_inr,
    parse_decimal_string,
    to_paise,
)


def test_to_paise_and_formatting() -> None:
    assert to_paise("25000.50") == 2500050
    assert to_paise("₹1,25,000.75") == 12500075
    assert to_paise("10.005") == 1001  # ROUND_HALF_UP
    assert to_paise("") == 0
    assert format_inr(12500075) == "₹1,25,000.75"
    assert format_inr(-250000) == "-₹2,500.00"
    assert format_inr(50050, with_symbol=False) == "500.50"


def test_invalid_monetary_inputs_rejected() -> None:
    with pytest.raises(ValidationError):
        to_paise("-10")
    with pytest.raises(ValidationError):
        to_paise("0", allow_zero=False)
    with pytest.raises(ValidationError):
        to_paise("abc")
    with pytest.raises(ValidationError):
        parse_decimal_string("150")


def test_percentages_exact() -> None:
    assert calc_percentage_str(250000, 2000000) == "12.50"
    assert calc_percentage_str(10000, 0) == "0.00"
    assert apply_percent_to_paise(1500000, "12.00") == 180000
