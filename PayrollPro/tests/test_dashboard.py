"""Tests for DashboardService metrics aggregation."""

from __future__ import annotations

from payroll_pro.security.permissions import RoleCode
from payroll_pro.services.container import AppContext
from tests.conftest import USER_PWD


def test_dashboard_summary_reflects_live_data(ctx: AppContext, admin_session, role_ids) -> None:
    ctx.users.create_user(
        admin_session,
        username="active_u",
        full_name="Active User",
        password=USER_PWD,
        confirm_password=USER_PWD,
        role_id=role_ids[RoleCode.DATA_ENTRY],
        is_active=True,
    )
    ctx.users.create_user(
        admin_session,
        username="inactive_u",
        full_name="Inactive User",
        password=USER_PWD,
        confirm_password=USER_PWD,
        role_id=role_ids[RoleCode.VIEWER],
        is_active=False,
    )
    ctx.backups.create_backup(admin_session)

    summary = ctx.dashboard.get_summary(admin_session)
    assert summary.company_name == "Reliance Poly Pack"
    assert summary.max_employees == 500
    assert summary.total_users == 3
    assert summary.active_users == 2
    assert summary.inactive_users == 1
    assert summary.active_admins == 1
    assert summary.db_integrity == "Healthy"
    assert summary.last_backup_at is not None
    assert summary.total_backups == 1
    assert len(summary.recent_logs) >= 1
