"""Tests for first-run admin setup, login, lockout, logout, and password change."""

from __future__ import annotations

import pytest

from payroll_pro.config import MAX_FAILED_LOGIN_ATTEMPTS
from payroll_pro.exceptions import (
    AccountLockedError,
    AuthenticationError,
    ConflictError,
    ValidationError,
)
from payroll_pro.security.permissions import RoleCode
from payroll_pro.services.container import AppContext
from tests.conftest import ADMIN_PWD


def test_first_run_setup_and_repeat_rejected(ctx: AppContext) -> None:
    assert ctx.auth.is_first_run() is True
    session = ctx.auth.setup_initial_admin(
        username="admin",
        full_name="Rajesh Patel",
        password=ADMIN_PWD,
        confirm_password=ADMIN_PWD,
    )
    assert ctx.auth.is_first_run() is False
    assert session.user.role_code == RoleCode.ADMIN
    assert session.user.is_active is True

    with pytest.raises(ConflictError):
        ctx.auth.setup_initial_admin(
            username="admin2",
            full_name="Second Admin",
            password=ADMIN_PWD,
            confirm_password=ADMIN_PWD,
        )


def test_login_success_and_logout(ctx: AppContext, admin_session) -> None:
    ctx.auth.logout(admin_session)
    assert ctx.auth.current_session is None

    session = ctx.auth.login("ADMIN", ADMIN_PWD)  # case-insensitive username
    assert session.user.username == "admin"
    assert ctx.auth.current_session is not None


def test_login_lockout_after_failed_attempts_and_admin_unlock(ctx: AppContext, admin_session, role_ids) -> None:
    ctx.users.create_user(
        admin_session,
        username="operator1",
        full_name="Operator One",
        password="ValidUser@1!",
        confirm_password="ValidUser@1!",
        role_id=role_ids[RoleCode.DATA_ENTRY],
        is_active=True,
        must_change_password=False,
    )

    for _ in range(MAX_FAILED_LOGIN_ATTEMPTS - 1):
        with pytest.raises(AuthenticationError):
            ctx.auth.login("operator1", "WrongPwd@1!")

    with pytest.raises(AccountLockedError):
        ctx.auth.login("operator1", "WrongPwd@1!")

    # Even the correct password is blocked while locked
    with pytest.raises(AccountLockedError):
        ctx.auth.login("operator1", "ValidUser@1!")

    # Admin unlocks the account
    users = {u.username: u for u in ctx.users.list_users(admin_session)}
    ctx.users.unlock_user(admin_session, users["operator1"].id)

    # Now login succeeds cleanly
    session = ctx.auth.login("operator1", "ValidUser@1!")
    assert session.user.failed_login_attempts == 0


def test_inactive_user_cannot_login(ctx: AppContext, admin_session, role_ids) -> None:
    ctx.users.create_user(
        admin_session,
        username="inactive_u",
        full_name="Inactive User",
        password="ValidUser@1!",
        confirm_password="ValidUser@1!",
        role_id=role_ids[RoleCode.VIEWER],
        is_active=False,
        must_change_password=False,
    )
    with pytest.raises(AuthenticationError, match="inactive"):
        ctx.auth.login("inactive_u", "ValidUser@1!")


def test_change_own_password_updates_credentials(ctx: AppContext, admin_session) -> None:
    with pytest.raises(ValidationError):
        ctx.auth.change_own_password(
            admin_session,
            current_password=ADMIN_PWD,
            new_password=ADMIN_PWD,
            confirm_password=ADMIN_PWD,
        )

    with pytest.raises(AuthenticationError):
        ctx.auth.change_own_password(
            admin_session,
            current_password="WrongPassword@1!",
            new_password="NewStrong@2027!",
            confirm_password="NewStrong@2027!",
        )

    updated = ctx.auth.change_own_password(
        admin_session,
        current_password=ADMIN_PWD,
        new_password="NewStrong@2027!",
        confirm_password="NewStrong@2027!",
    )
    assert updated.user.must_change_password is False

    with pytest.raises(AuthenticationError):
        ctx.auth.login("admin", ADMIN_PWD)
    relogin = ctx.auth.login("admin", "NewStrong@2027!")
    assert relogin.user.username == "admin"
