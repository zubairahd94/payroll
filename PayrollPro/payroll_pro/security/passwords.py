"""Secure password hashing (scrypt) and password policy validation."""

from __future__ import annotations

import base64
import hashlib
import hmac
import re
import secrets

from payroll_pro.config import (
    PASSWORD_MIN_LENGTH,
    SCRYPT_DKLEN,
    SCRYPT_N,
    SCRYPT_P,
    SCRYPT_R,
    SCRYPT_SALT_BYTES,
)
from payroll_pro.exceptions import ValidationError

_UPPER_RE = re.compile(r"[A-Z]")
_LOWER_RE = re.compile(r"[a-z]")
_DIGIT_RE = re.compile(r"\d")
_SPECIAL_RE = re.compile(r"[^A-Za-z0-9\s]")


def evaluate_password_rules(password: str) -> list[tuple[str, bool]]:
    """Return each password policy rule with its pass/fail state."""
    return [
        (f"At least {PASSWORD_MIN_LENGTH} characters", len(password) >= PASSWORD_MIN_LENGTH),
        ("Contains an uppercase letter (A-Z)", bool(_UPPER_RE.search(password))),
        ("Contains a lowercase letter (a-z)", bool(_LOWER_RE.search(password))),
        ("Contains a digit (0-9)", bool(_DIGIT_RE.search(password))),
        ("Contains a special character (!@#$...)", bool(_SPECIAL_RE.search(password))),
    ]


def validate_password_strength(password: str) -> None:
    """Validate that a password meets the application security policy."""
    if not isinstance(password, str) or not password:
        raise ValidationError("Password cannot be empty.")
    if any(ch.isspace() for ch in password):
        raise ValidationError("Password must not contain spaces or whitespace.")
    failed = [label for label, passed in evaluate_password_rules(password) if not passed]
    if failed:
        raise ValidationError("Password does not meet security rules: " + "; ".join(failed) + ".")


def hash_password(password: str) -> str:
    """Hash a password using stdlib scrypt with a random per-password salt."""
    if not password:
        raise ValidationError("Password cannot be empty.")
    salt = secrets.token_bytes(SCRYPT_SALT_BYTES)
    derived = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=SCRYPT_N,
        r=SCRYPT_R,
        p=SCRYPT_P,
        dklen=SCRYPT_DKLEN,
        maxmem=64 * 1024 * 1024,
    )
    salt_b64 = base64.b64encode(salt).decode("ascii")
    hash_b64 = base64.b64encode(derived).decode("ascii")
    return f"scrypt$n={SCRYPT_N}$r={SCRYPT_R}$p={SCRYPT_P}${salt_b64}${hash_b64}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a plaintext password against a stored scrypt hash in constant time."""
    if not password or not stored_hash:
        return False
    try:
        parts = stored_hash.split("$")
        if len(parts) != 6 or parts[0] != "scrypt":
            return False
        n = int(parts[1].split("=", 1)[1])
        r = int(parts[2].split("=", 1)[1])
        p = int(parts[3].split("=", 1)[1])
        salt = base64.b64decode(parts[4].encode("ascii"), validate=True)
        expected = base64.b64decode(parts[5].encode("ascii"), validate=True)
        derived = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=n,
            r=r,
            p=p,
            dklen=len(expected),
            maxmem=64 * 1024 * 1024,
        )
        return hmac.compare_digest(derived, expected)
    except (ValueError, IndexError, TypeError):
        return False
