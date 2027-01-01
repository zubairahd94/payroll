"""Tests for scrypt password hashing and password strength policy."""

from __future__ import annotations

import pytest

from payroll_pro.exceptions import ValidationError
from payroll_pro.security.passwords import (
    hash_password,
    validate_password_strength,
    verify_password,
)


def test_scrypt_hash_is_salted_and_verifiable() -> None:
    h1 = hash_password("Reliance@123")
    h2 = hash_password("Reliance@123")
    assert h1 != h2
    assert h1.startswith("scrypt$n=")
    assert verify_password("Reliance@123", h1) is True
    assert verify_password("Reliance@123", h2) is True
    assert verify_password("Wrong@123", h1) is False
    assert verify_password("", h1) is False
    assert verify_password("Reliance@123", "not-a-valid-hash") is False


@pytest.mark.parametrize(
    "weak",
    [
        "",
        "short1!",
        "alllowercase1!",
        "ALLUPPERCASE1!",
        "NoDigitsHere!",
        "NoSpecialChar1",
        "Has Space@123",
    ],
)
def test_weak_passwords_rejected(weak: str) -> None:
    with pytest.raises(ValidationError):
        validate_password_strength(weak)


def test_strong_password_accepted() -> None:
    validate_password_strength("PayrollPro#2027")
