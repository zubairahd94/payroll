"""Indian Rupee amount-in-words converter and financial-year helper."""

from __future__ import annotations

_ONES = (
    "", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine",
    "Ten", "Eleven", "Twelve", "Thirteen", "Fourteen", "Fifteen", "Sixteen",
    "Seventeen", "Eighteen", "Nineteen",
)
_TENS = (
    "", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety",
)


def _two_digits(n: int) -> str:
    if n < 20:
        return _ONES[n]
    q, r = divmod(n, 10)
    return _TENS[q] + (f" {_ONES[r]}" if r else "")


def _int_to_indian_words(n: int) -> str:
    if n == 0:
        return "Zero"
    parts: list[str] = []
    crore, n = divmod(n, 10_000_000)
    lakh, n = divmod(n, 100_000)
    thousand, n = divmod(n, 1_000)
    hundred, rem = divmod(n, 100)

    if crore:
        parts.append(f"{_int_to_indian_words(crore)} Crore")
    if lakh:
        parts.append(f"{_two_digits(lakh)} Lakh")
    if thousand:
        parts.append(f"{_two_digits(thousand)} Thousand")
    if hundred:
        parts.append(f"{_ONES[hundred]} Hundred")
    if rem:
        parts.append(_two_digits(rem))
    return " ".join(parts)


def paise_to_words(paise: int) -> str:
    """Convert exact integer paise into Indian Rupee wording."""
    val = int(paise)
    prefix = "Minus " if val < 0 else ""
    rupees, frac = divmod(abs(val), 100)
    words = f"{prefix}Rupees {_int_to_indian_words(rupees)}"
    if frac:
        words += f" and {_two_digits(frac)} Paise"
    return words + " Only"


def indian_financial_year(year: int, month: int) -> str:
    """Return Indian FY label (Apr–Mar), e.g., (2027, 1) -> 'FY2026-27', (2027, 4) -> 'FY2027-28'."""
    y = int(year)
    m = int(month)
    start = y if m >= 4 else y - 1
    end_short = (start + 1) % 100
    return f"FY{start}-{end_short:02d}"
