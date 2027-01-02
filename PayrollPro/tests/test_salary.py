"""Tests for salary components, statutory rules, structures, revisions, and RBAC."""

from __future__ import annotations

import pytest

from payroll_pro.exceptions import AuthorizationError, ConflictError, ValidationError
from payroll_pro.money import to_paise
from payroll_pro.security.permissions import RoleCode
from payroll_pro.services.container import AppContext
from payroll_pro.services.master_service import MasterKind


def _setup_emp(ctx: AppContext, admin_session):
    dept = ctx.masters.create_item(admin_session, MasterKind.DEPARTMENT, name="Production")
    cats = {c.name: c for c in ctx.masters.list_categories(admin_session)}
    emp = ctx.employees.register_employee(
        admin_session,
        full_name="Arjun Mehta",
        gender="Male",
        date_of_birth="1991-04-10",
        date_of_joining="2024-01-01",
        department_id=dept.id,
        designation="Operator",
        category_id=cats["PF"].id,
    )
    comps = {c.code: c for c in ctx.salary.list_components(admin_session)}
    return dept, emp, comps


def test_configurable_components_and_statutory_rules(ctx: AppContext, admin_session) -> None:
    custom = ctx.salary.create_component(
        admin_session, code="FOOD_ALLOW", name="Food Allowance", component_type="EARNING"
    )
    assert custom.is_system is False
    with pytest.raises(ConflictError):
        ctx.salary.create_component(
            admin_session, code="food_allow", name="Other Name", component_type="EARNING"
        )

    # Statutory rules start disabled with 0.00%
    rules = {r.code: r for r in ctx.salary.list_statutory_rules(admin_session)}
    assert rules["PF"].is_enabled is False
    assert ctx.salary.compute_statutory_suggestions(
        admin_session, basic_paise=2000000, gross_paise=3000000
    ) == {}

    # User configures PF rule explicitly (no hardcoded rate in code)
    ctx.salary.update_statutory_rule(
        admin_session,
        rule_id=rules["PF"].id,
        calculation_basis="BASIC",
        rate_percent="12.00",
        wage_ceiling_rupees="15000.00",
        fixed_amount_rupees="0",
        is_enabled=True,
    )
    sug = ctx.salary.compute_statutory_suggestions(
        admin_session, basic_paise=2000000, gross_paise=3000000
    )
    # Capped at 15,000 * 12% = 1,800.00 (180000 paise)
    assert sug["PF"] == 180000


def test_salary_structure_calculations_and_versioned_history(ctx: AppContext, admin_session) -> None:
    _dept, emp, c = _setup_emp(ctx, admin_session)
    amounts = {
        c["BASIC"].id: to_paise("15000.00"),
        c["HRA"].id: to_paise("6000.00"),
        c["CONVEYANCE"].id: to_paise("1500.00"),
        c["OTHER_ALLOW"].id: to_paise("1000.00"),
        c["SPECIAL_ALLOW"].id: to_paise("1500.00"),
        c["PF"].id: to_paise("1800.00"),
        c["ESI"].id: to_paise("0.00"),
        c["PT"].id: to_paise("200.00"),
        c["OTHER_DED"].id: to_paise("500.00"),
    }
    s1 = ctx.salary.assign_salary_structure(
        admin_session,
        employee_id=emp.id,
        effective_date="2026-01-01",
        amounts_paise=amounts,
        remarks="Initial salary",
    )
    assert s1.gross_paise == 2500000  # ₹25,000.00
    assert s1.total_deductions_paise == 250000  # ₹2,500.00
    assert s1.net_paise == 2250000  # ₹22,500.00
    assert s1.is_current is True
    assert s1.source_type == "INITIAL"

    # Editing creates NEW version; old s1 preserved as historical!
    amounts_v2 = dict(amounts)
    amounts_v2[c["SPECIAL_ALLOW"].id] = to_paise("2500.00")
    s2 = ctx.salary.assign_salary_structure(
        admin_session,
        employee_id=emp.id,
        effective_date="2026-06-01",
        amounts_paise=amounts_v2,
        remarks="Allowance adjustment",
    )
    assert s2.gross_paise == 2600000
    assert s2.source_type == "EDIT"

    history = ctx.salary.list_structure_history(admin_session, emp.id)
    assert len(history) == 2
    assert history[0].id == s2.id and history[0].is_current is True
    assert history[1].id == s1.id and history[1].is_current is False
    assert history[1].gross_paise == 2500000  # Historical record untouched!


def test_salary_revision_workflow_and_increment_math(ctx: AppContext, admin_session) -> None:
    _dept, emp, c = _setup_emp(ctx, admin_session)
    base = {
        c["BASIC"].id: to_paise("16000.00"),
        c["HRA"].id: to_paise("4000.00"),
        c["PT"].id: to_paise("200.00"),
    }
    ctx.salary.assign_salary_structure(
        admin_session, employee_id=emp.id, effective_date="2026-01-01", amounts_paise=base
    )

    # Proposed revision: +₹2,500 on ₹20,000 = +12.50%
    revised = dict(base)
    revised[c["BASIC"].id] = to_paise("18000.00")
    revised[c["HRA"].id] = to_paise("4500.00")
    rev = ctx.salary.create_revision(
        admin_session,
        employee_id=emp.id,
        effective_date="2027-01-01",
        proposed_amounts_paise=revised,
        reason="Annual appraisal",
    )
    assert rev.status == "Pending"
    assert rev.increment_amount_paise == 250000
    assert rev.increment_percent == "12.50"

    # Current salary NOT changed while Pending
    assert ctx.salary.get_current_structure(admin_session, emp.id).gross_paise == 2000000

    # Approve revision -> creates new salary structure version
    approved = ctx.salary.approve_revision(admin_session, rev.id, decision_remarks="Approved by MD")
    assert approved.status == "Approved"
    assert approved.approved_by_name == "admin"
    assert approved.revised_structure_id is not None

    current = ctx.salary.get_current_structure(admin_session, emp.id)
    assert current.gross_paise == 2250000
    assert current.source_type == "REVISION"
    assert len(ctx.salary.list_structure_history(admin_session, emp.id)) == 2

    # Cannot approve again
    with pytest.raises(ValidationError):
        ctx.salary.approve_revision(admin_session, rev.id)

    # Rejected revision leaves salary untouched
    rev2 = ctx.salary.create_revision(
        admin_session,
        employee_id=emp.id,
        effective_date="2027-04-01",
        proposed_amounts_paise=revised,
        reason="Duplicate request",
    )
    rej = ctx.salary.reject_revision(admin_session, rev2.id, decision_remarks="Duplicate")
    assert rej.status == "Rejected"
    assert ctx.salary.get_current_structure(admin_session, emp.id).id == current.id


def test_salary_rbac_enforcement(ctx: AppContext, admin_session, make_user_session) -> None:
    _dept, emp, c = _setup_emp(ctx, admin_session)
    viewer = make_user_session("viewer_s", RoleCode.VIEWER)
    entry = make_user_session("entry_s", RoleCode.DATA_ENTRY)

    # Viewer can read, cannot write
    assert len(ctx.salary.list_components(viewer)) >= 9
    with pytest.raises(AuthorizationError):
        ctx.salary.assign_salary_structure(
            viewer, employee_id=emp.id, effective_date="2027-01-01", amounts_paise={c["BASIC"].id: 1000000}
        )
    # Data entry cannot view or write salary structures
    with pytest.raises(AuthorizationError):
        ctx.salary.list_current_structures(entry)
