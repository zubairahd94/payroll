"""Tests verifying RBAC permissions are strictly enforced in service logic."""

from __future__ import annotations

import pytest

from payroll_pro.exceptions import AuthorizationError
from payroll_pro.security.permissions import Permission, RoleCode
from payroll_pro.services.container import AppContext


def test_unauthenticated_calls_denied(ctx: AppContext) -> None:
    with pytest.raises(AuthorizationError):
        ctx.users.list_users(None)
    with pytest.raises(AuthorizationError):
        ctx.audit.query_logs(None)
    with pytest.raises(AuthorizationError):
        ctx.backups.create_backup(None)
    with pytest.raises(AuthorizationError):
        ctx.dashboard.get_summary(None)


def test_payroll_manager_permissions(ctx: AppContext, make_user_session, role_ids) -> None:
    mgr = make_user_session("manager1", RoleCode.PAYROLL_MANAGER, "Payroll Manager")
    assert mgr.has_permission(Permission.USERS_VIEW)
    assert mgr.has_permission(Permission.AUDIT_VIEW)
    assert mgr.has_permission(Permission.BACKUP_CREATE)
    assert not mgr.has_permission(Permission.USERS_MANAGE)
    assert not mgr.has_permission(Permission.BACKUP_RESTORE)

    # Allowed actions succeed
    assert len(ctx.users.list_users(mgr)) >= 2
    entries, total = ctx.audit.query_logs(mgr)
    assert total >= 1 and entries
    backup = ctx.backups.create_backup(mgr)

    # Restricted actions raise AuthorizationError
    with pytest.raises(AuthorizationError):
        ctx.users.create_user(
            mgr,
            username="blocked",
            full_name="Blocked User",
            password="StrongPassword@1!",
            confirm_password="StrongPassword@1!",
            role_id=role_ids[RoleCode.VIEWER],
        )
    with pytest.raises(AuthorizationError):
        ctx.backups.restore_backup(mgr, backup.file_path)


def test_data_entry_and_viewer_permissions(ctx: AppContext, make_user_session) -> None:
    entry = make_user_session("entry1", RoleCode.DATA_ENTRY, "Data Entry Clerk")
    viewer = make_user_session("viewer1", RoleCode.VIEWER, "Read Only Viewer")

    # Both can view dashboard
    assert ctx.dashboard.get_summary(entry).company_name == "Reliance Poly Pack"
    assert ctx.dashboard.get_summary(viewer).company_name == "Reliance Poly Pack"

    # Viewer can view roles matrix, Data Entry cannot
    assert len(ctx.users.list_roles(viewer)) == 4
    with pytest.raises(AuthorizationError):
        ctx.users.list_roles(entry)

    # Neither can view users, audit logs, or manage backups
    for sess in (entry, viewer):
        with pytest.raises(AuthorizationError):
            ctx.users.list_users(sess)
        with pytest.raises(AuthorizationError):
            ctx.audit.query_logs(sess)
        with pytest.raises(AuthorizationError):
            ctx.backups.create_backup(sess)
