"""Live database company name helper (no hardcoded default company name)."""

from __future__ import annotations

from payroll_pro.config import APP_NAME
from payroll_pro.database.connection import DatabaseManager


def get_display_company_name(db: DatabaseManager, *, fallback: str = APP_NAME) -> str:
    """Return user-configured company name from DB, or fallback when not configured yet."""
    try:
        with db.connection() as conn:
            row = conn.execute("SELECT value FROM app_settings WHERE key = 'company_name'").fetchone()
            if row and str(row[0]).strip():
                return str(row[0]).strip()
            row2 = conn.execute(
                "SELECT company_name FROM payslip_settings WHERE id = 1"
            ).fetchone()
            if row2 and str(row2[0]).strip():
                return str(row2[0]).strip()
    except Exception:
        pass
    return fallback
