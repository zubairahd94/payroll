"""Shared pytest fixtures creating isolated payroll_pro.db instances."""

from __future__ import annotations

from pathlib import Path

import pytest

from payroll_pro.config import AppPaths, DB_FILENAME
from payroll_pro.models import SessionContext
from payroll_pro.security.permissions import RoleCode
from payroll_pro.services.container import AppContext

ADMIN_PWD = "Admin@2027!"
USER_PWD = "Staff@2027!"


@pytest.fixture()
def app_paths(tmp_path: Path) -> AppPaths:
    data_dir = tmp_path / "data"
    backup_dir = tmp_path / "backups"
    paths = AppPaths(
        base_dir=tmp_path,
        data_dir=data_dir,
        db_path=data_dir / DB_FILENAME,
        backup_dir=backup_dir,
    )
    paths.ensure_directories()
    return paths


@pytest.fixture()
def ctx(app_paths: AppPaths) -> AppContext:
    return AppContext(app_paths)


@pytest.fixture()
def admin_session(ctx: AppContext) -> SessionContext:
    return ctx.auth.setup_initial_admin(
        username="admin",
        full_name="System Administrator",
        password=ADMIN_PWD,
        confirm_password=ADMIN_PWD,
    )


@pytest.fixture()
def role_ids(ctx: AppContext, admin_session: SessionContext) -> dict[str, int]:
    roles = ctx.users.list_roles(admin_session)
    return {r.code: r.id for r in roles}


@pytest.fixture()
def make_user_session(ctx: AppContext, admin_session: SessionContext, role_ids: dict[str, int]):
    def _factory(username: str, role_code: str, full_name: str = "Test User") -> SessionContext:
        ctx.users.create_user(
            admin_session,
            username=username,
            full_name=full_name,
            password=USER_PWD,
            confirm_password=USER_PWD,
            role_id=role_ids[role_code],
            is_active=True,
            must_change_password=False,
        )
        return ctx.auth.login(username, USER_PWD)

    return _factory
