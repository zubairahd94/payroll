"""Tests for audit log recording, filtering, and pagination."""

from __future__ import annotations

from payroll_pro.exceptions import AuthenticationError
from payroll_pro.models import AuditFilter
from payroll_pro.security.permissions import RoleCode
from payroll_pro.services.container import AppContext


def test_audit_log_records_events_and_filters(ctx: AppContext, admin_session, role_ids) -> None:
    ctx.users.create_user(
        admin_session,
        username="auditee",
        full_name="Auditee User",
        password="StrongPassword@1!",
        confirm_password="StrongPassword@1!",
        role_id=role_ids[RoleCode.VIEWER],
    )
    try:
        ctx.auth.login("auditee", "WrongPassword@1!")
    except AuthenticationError:
        pass

    all_entries, total = ctx.audit.query_logs(admin_session, AuditFilter(limit=100))
    assert total >= 3
    actions = {e.action for e in all_entries}
    assert "INITIAL_ADMIN_CREATED" in actions
    assert "USER_CREATED" in actions
    assert "LOGIN_FAILED" in actions

    # Filter by status FAILED
    failed_entries, failed_total = ctx.audit.query_logs(
        admin_session, AuditFilter(status="FAILED")
    )
    assert failed_total == 1
    assert failed_entries[0].actor_username == "auditee"

    # Pagination
    page1, _ = ctx.audit.query_logs(admin_session, AuditFilter(limit=2, offset=0))
    page2, _ = ctx.audit.query_logs(admin_session, AuditFilter(limit=2, offset=2))
    assert len(page1) == 2
    assert len(page2) >= 1
    assert page1[0].id != page2[0].id

    # Distinct actions helper
    distinct = ctx.audit.list_actions(admin_session)
    assert "USER_CREATED" in distinct
