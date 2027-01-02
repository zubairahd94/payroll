"""Decimal-safe monetary utilities (all database amounts stored as integer paise)."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from payroll_pro.exceptions import ValidationError

_TWO_PLACES = Decimal("0.01")
_HUNDRED = Decimal("100")


def to_paise(
    value: str | int | float | Decimal,
    *,
    field_label: str = "Amount",
    allow_zero: bool = True,
    allow_negative: bool = False,
) -> int:
    """Parse a rupee value into exact integer paise using Decimal ROUND_HALF_UP."""
    if isinstance(value, bool):
        raise ValidationError(f"{field_label} must be a valid number.")
    raw = str(value).strip().replace(",", "").replace("₹", "").strip()
    if raw == "":
        if allow_zero:
            return 0
        raise ValidationError(f"{field_label} is required.")
    try:
        dec = Decimal(raw)
    except InvalidOperation as exc:
        raise ValidationError(f"{field_label} must be a valid numeric amount.") from exc
    if not dec.is_finite():
        raise ValidationError(f"{field_label} must be a finite number.")
    paise = int((dec * _HUNDRED).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    if not allow_negative and paise < 0:
        raise ValidationError(f"{field_label} cannot be negative.")
    if not allow_zero and paise == 0:
        raise ValidationError(f"{field_label} must be greater than zero.")
    return paise


def parse_decimal_string(
    value: str | int | float | Decimal,
    *,
    field_label: str = "Rate",
    min_value: Decimal = Decimal("0"),
    max_value: Decimal = Decimal("100"),
) -> str:
    """Validate and normalize a decimal percentage string (e.g., '12.50')."""
    if isinstance(value, bool):
        raise ValidationError(f"{field_label} must be a valid number.")
    raw = str(value).strip().replace("%", "").strip()
    if not raw:
        raw = "0"
    try:
        dec = Decimal(raw)
    except InvalidOperation as exc:
        raise ValidationError(f"{field_label} must be a valid decimal number.") from exc
    if not dec.is_finite():
        raise ValidationError(f"{field_label} must be finite.")
    if dec < min_value or dec > max_value:
        raise ValidationError(
            f"{field_label} must be between {min_value} and {max_value}."
        )
    return str(dec.quantize(_TWO_PLACES, rounding=ROUND_HALF_UP))


def paise_to_decimal(paise: int) -> Decimal:
    return (Decimal(int(paise)) / _HUNDRED).quantize(_TWO_PLACES, rounding=ROUND_HALF_UP)


def paise_to_rupees_float(paise: int) -> float:
    return float(paise_to_decimal(paise))


def paise_to_input_str(paise: int) -> str:
    return f"{paise_to_decimal(paise):.2f}"


def _format_indian_integer(n: int) -> str:
    s = str(abs(n))
    if len(s) <= 3:
        return s
    last3 = s[-3:]
    rest = s[:-3]
    groups: list[str] = []
    while len(rest) > 2:
        groups.insert(0, rest[-2:])
        rest = rest[:-2]
    if rest:
        groups.insert(0, rest)
    return ",".join(groups) + "," + last3


def format_inr(paise: int, *, with_symbol: bool = True) -> str:
    """Format integer paise using Indian numbering style, e.g., ₹1,25,000.00."""
    negative = paise < 0
    abs_paise = abs(int(paise))
    rupees, frac = divmod(abs_paise, 100)
    formatted = f"{_format_indian_integer(rupees)}.{frac:02d}"
    prefix = "₹" if with_symbol else ""
    return f"-{prefix}{formatted}" if negative else f"{prefix}{formatted}"


def calc_percentage_str(numerator_paise: int, denominator_paise: int) -> str:
    """Compute (numerator / denominator) * 100 rounded cleanly to 2 decimal places."""
    if denominator_paise == 0:
        return "0.00"
    pct = (Decimal(int(numerator_paise)) * _HUNDRED) / Decimal(int(denominator_paise))
    return f"{pct.quantize(_TWO_PLACES, rounding=ROUND_HALF_UP):.2f}"


def apply_percent_to_paise(base_paise: int, rate_percent: str) -> int:
    """Compute base_paise * (rate_percent / 100) rounded half-up to nearest paisa."""
    if base_paise <= 0:
        return 0
    try:
        rate = Decimal(str(rate_percent).strip() or "0")
    except InvalidOperation:
        return 0
    if rate <= 0:
        return 0
    return int(
        (Decimal(int(base_paise)) * rate / _HUNDRED).quantize(
            Decimal("1"), rounding=ROUND_HALF_UP
        )
    )
