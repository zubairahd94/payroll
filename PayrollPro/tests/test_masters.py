"""Tests for Department, Employee Category, and Payment Mode master management."""

from __future__ import annotations

import pytest

from payroll_pro.exceptions import AuthorizationError, ConflictError, ValidationError
from payroll_pro.security.permissions import RoleCode
from payroll_pro.services.container import AppContext
from payroll_pro.services.master_service import MasterKind


def test_predefined_categories_and_payment_modes_exist(ctx: AppContext, admin_session) -> None:
    cats = ctx.masters.list_categories(admin_session)
    assert {c.name for c in cats} == {"ESI", "PF", "ESI + PF", "Non"}
    assert all(c.is_system and c.is_active for c in cats)

    modes = ctx.masters.list_payment_modes(admin_session)
    assert {m.name for m in modes} == {"Cash", "Bank"}
    assert all(m.is_system and m.is_active for m in modes)


def test_department_crud_duplicate_and_filter(ctx: AppContext, admin_session) -> None:
    dept = ctx.masters.create_item(
        admin_session,
        MasterKind.DEPARTMENT,
        name="Production",
        description="Extrusion and blow molding line",
    )
    assert dept.is_active is True

    # Case-insensitive duplicate rejected
    with pytest.raises(ConflictError):
        ctx.masters.create_item(admin_session, MasterKind.DEPARTMENT, name="production")

    # Blank / too short rejected
    with pytest.raises(ValidationError):
        ctx.masters.create_item(admin_session, MasterKind.DEPARTMENT, name="A")

    packing = ctx.masters.create_item(
        admin_session, MasterKind.DEPARTMENT, name="Packing", description="Final packing"
    )
    # Rename to duplicate rejected
    with pytest.raises(ConflictError):
        ctx.masters.update_item(
            admin_session,
            MasterKind.DEPARTMENT,
            item_id=packing.id,
            name="PRODUCTION",
            description="Dup",
            is_active=True,
        )

    updated = ctx.masters.update_item(
        admin_session,
        MasterKind.DEPARTMENT,
        item_id=dept.id,
        name="Production & Extrusion",
        description="Updated line",
        is_active=True,
    )
    assert updated.name == "Production & Extrusion"

    ctx.masters.set_item_active(admin_session, MasterKind.DEPARTMENT, packing.id, False)
    active = ctx.masters.list_departments(admin_session, active_only=True)
    inactive = ctx.masters.list_departments(admin_session, active_only=False)
    assert [d.name for d in active] == ["Production & Extrusion"]
    assert [d.name for d in inactive] == ["Packing"]

    found = ctx.masters.list_departments(admin_session, search="extrusion")
    assert len(found) == 1 and found[0].id == dept.id


def test_category_and_payment_mode_crud_and_duplicates(ctx: AppContext, admin_session) -> None:
    cat = ctx.masters.create_item(
        admin_session, MasterKind.CATEGORY, name="Trainee", description="Apprentice category"
    )
    with pytest.raises(ConflictError):
        ctx.masters.create_item(admin_session, MasterKind.CATEGORY, name="esi")
    ctx.masters.set_item_active(admin_session, MasterKind.CATEGORY, cat.id, False)
    assert not any(c.name == "Trainee" for c in ctx.masters.list_categories(admin_session, active_only=True))

    mode = ctx.masters.create_item(
        admin_session, MasterKind.PAYMENT_MODE, name="Cheque", description="Account payee cheque"
    )
    with pytest.raises(ConflictError):
        ctx.masters.create_item(admin_session, MasterKind.PAYMENT_MODE, name="bank")
    updated = ctx.masters.update_item(
        admin_session,
        MasterKind.PAYMENT_MODE,
        item_id=mode.id,
        name="Cheque / DD",
        description="Updated mode",
        is_active=True,
    )
    assert updated.name == "Cheque / DD"


def test_master_permissions_and_audit_logs(ctx: AppContext, admin_session, make_user_session) -> None:
    mgr = make_user_session("mgr_m", RoleCode.PAYROLL_MANAGER)
    entry = make_user_session("entry_m", RoleCode.DATA_ENTRY)
    viewer = make_user_session("viewer_m", RoleCode.VIEWER)

    # Payroll Manager can create/update masters
    d = ctx.masters.create_item(mgr, MasterKind.DEPARTMENT, name="Dispatch")
    assert d.name == "Dispatch"

    # Data Entry and Viewer can read reference lists, cannot mutate
    for sess in (entry, viewer):
        assert len(ctx.masters.list_departments(sess)) == 1
        with pytest.raises(AuthorizationError):
            ctx.masters.create_item(sess, MasterKind.DEPARTMENT, name="Blocked")
        with pytest.raises(AuthorizationError):
            ctx.masters.set_item_active(sess, MasterKind.DEPARTMENT, d.id, False)

    logs, _ = ctx.audit.query_logs(admin_session)
    actions = {l.action for l in logs}
    assert "DEPARTMENT_CREATED" in actions
