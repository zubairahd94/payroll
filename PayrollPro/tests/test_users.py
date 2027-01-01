"""Tests for user CRUD, duplicates, reset password, and last-admin protection."""

from __future__ import annotations

import pytest

from payroll_pro.exceptions import (
    ConflictError,
    LastAdminProtectionError,
    ValidationError,
)
from payroll_pro.security.permissions import RoleCode
from payroll_pro.services.container import AppContext
from tests.conftest import USER_PWD


def test_create_update_and_duplicate_user(ctx: AppContext, admin_session, role_ids) -> None:
    created = ctx.users.create_user(
        admin_session,
        username="priya.k",
        full_name="Priya Kulkarni",
        password=USER_PWD,
        confirm_password=USER_PWD,
        role_id=role_ids[RoleCode.PAYROLL_MANAGER],
        is_active=True,
        must_change_password=False,
    )
    assert created.username == "priya.k"
    assert created.role_code == RoleCode.PAYROLL_MANAGER

    with pytest.raises(ConflictError):
        ctx.users.create_user(
            admin_session,
            username="PRIYA.K",
            full_name="Duplicate",
            password=USER_PWD,
            confirm_password=USER_PWD,
            role_id=role_ids[RoleCode.VIEWER],
        )

    updated = ctx.users.update_user(
        admin_session,
        user_id=created.id,
        full_name="Priya S. Kulkarni",
        role_id=role_ids[RoleCode.DATA_ENTRY],
        is_active=False,
    )
    assert updated.full_name == "Priya S. Kulkarni"
    assert updated.role_code == RoleCode.DATA_ENTRY
    assert updated.is_active is False


def test_last_active_admin_protection(ctx: AppContext, admin_session, role_ids) -> None:
    # Cannot deactivate self
    with pytest.raises(ValidationError):
        ctx.users.set_user_active(admin_session, admin_session.user.id, False)

    # Cannot downgrade the sole active admin to Viewer
    with pytest.raises(LastAdminProtectionError):
        ctx.users.update_user(
            admin_session,
            user_id=admin_session.user.id,
            full_name=admin_session.user.full_name,
            role_id=role_ids[RoleCode.VIEWER],
            is_active=True,
        )

    # Adding a second active admin allows downgrading the first
    second = ctx.users.create_user(
        admin_session,
        username="admin2",
        full_name="Second Admin",
        password=USER_PWD,
        confirm_password=USER_PWD,
        role_id=role_ids[RoleCode.ADMIN],
        is_active=True,
        must_change_password=False,
    )
    demoted = ctx.users.update_user(
        admin_session,
        user_id=admin_session.user.id,
        full_name=admin_session.user.full_name,
        role_id=role_ids[RoleCode.VIEWER],
        is_active=True,
    )
    assert demoted.role_code == RoleCode.VIEWER

    # Now second is the LAST active admin — cannot deactivate or demote second
    second_session = ctx.auth.login("admin2", USER_PWD)
    with pytest.raises(LastAdminProtectionError):
        ctx.users.update_user(
            second_session,
            user_id=second.id,
            full_name=second.full_name,
            role_id=role_ids[RoleCode.PAYROLL_MANAGER],
            is_active=True,
        )


def test_admin_reset_password_sets_force_change_flag(ctx: AppContext, admin_session, role_ids) -> None:
    user = ctx.users.create_user(
        admin_session,
        username="clerk1",
        full_name="Clerk One",
        password=USER_PWD,
        confirm_password=USER_PWD,
        role_id=role_ids[RoleCode.DATA_ENTRY],
        is_active=True,
        must_change_password=False,
    )
    reset_u = ctx.users.reset_user_password(
        admin_session,
        user_id=user.id,
        new_password="TempReset@2027!",
        confirm_password="TempReset@2027!",
        must_change_password=True,
    )
    assert reset_u.must_change_password is True
    sess = ctx.auth.login("clerk1", "TempReset@2027!")
    assert sess.user.must_change_password is True
