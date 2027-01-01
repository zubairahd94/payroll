"""Shared time helpers (UTC ISO-8601 and local display formatting)."""

from __future__ import annotations

from datetime import datetime, timezone


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format (seconds precision)."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def utc_now() -> datetime:
    """Return timezone-aware current UTC datetime."""
    return datetime.now(timezone.utc)


def parse_iso_utc(value: str | None) -> datetime | None:
    """Parse an ISO-8601 timestamp string into a timezone-aware UTC datetime."""
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value)
    except ValueError:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def format_display_timestamp(value: str | None) -> str:
    """Format an ISO timestamp for readable local display in the desktop UI."""
    dt = parse_iso_utc(value)
    if dt is None:
        return "—"
    local_dt = dt.astimezone()
    return local_dt.strftime("%d %b %Y, %I:%M %p")


def current_salary_period_label() -> str:
    """Return the current calendar-month salary period label, e.g. 'January 2027'."""
    return datetime.now().strftime("%B %Y")
