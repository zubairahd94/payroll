"""Tests for Employee Advances, approvals, payment rules, partial/full recovery, and duplicate prevention."""

from __future__ import annotations

import pytest

from payroll_pro.exceptions import AuthorizationError, ConflictError, ValidationError
from payroll_pro.security.permissions import RoleCode
from payroll_pro.services.container import AppContext
from payroll_pro.services.master_service import MasterKind


def _setup_emp_and_modes(ctx: AppContext, admin_session):
    dept = ctx.masters.create_item(admin_session, MasterKind.DEPARTMENT, name="Packing")
    cats = {c.name: c for c in ctx.masters.list_categories(admin_session)}
    modes = {m.name: m for m in ctx.masters.list_payment_modes(admin_session)}
    emp = ctx.employees.register_employee(
        admin_session,
        full_name="Deepak Joshi",
        gender="Male",
        date_of_birth="1993-02-11",
        date_of_joining="2024-06-01",
        department_id=dept.id,
        designation="Helper",
        category_id=cats["ESI"].id,
    )
    return emp, modes


def test_advance_lifecycle_approval_and_payment_rules(ctx: AppContext, admin_session) -> None:
    emp, modes = _setup_emp_and_modes(ctx, admin_session)

    adv1 = ctx.advances.request_advance(
        admin_session,
        employee_id=emp.id,
        advance_date="2027-01-05",
        amount_rupees="5000.00",
        reason="Medical expenses",
        payment_mode_id=modes["Cash"].id,
        reference_number="VCH-1001",
    )
    assert adv1.advance_number == "ADV-0001"
    assert adv1.status == "Pending"

    # Duplicate reference blocked
    with pytest.raises(ConflictError):
        ctx.advances.request_advance(
            admin_session,
            employee_id=emp.id,
            advance_date="2027-01-06",
            amount_rupees="1000.00",
            reason="Dup ref test",
            payment_mode_id=modes["Cash"].id,
            reference_number="vch-1001",
        )

    # Cannot mark Pending advance as Paid!
    with pytest.raises(ValidationError, match="Approved"):
        ctx.advances.mark_advance_paid(admin_session, adv1.id)

    # Cannot recover Pending advance!
    with pytest.raises(ValidationError, match="no outstanding Paid"):
        ctx.advances.record_recovery(
            admin_session,
            employee_id=emp.id,
            recovery_date="2027-01-10",
            amount_rupees="500.00",
        )

    # Reject a separate request — cannot pay or recover rejected
    adv_rej = ctx.advances.request_advance(
        admin_session,
        employee_id=emp.id,
        advance_date="2027-01-06",
        amount_rupees="2000.00",
        reason="Personal trip",
        payment_mode_id=modes["Bank"].id,
    )
    rejected = ctx.advances.reject_advance(admin_session, adv_rej.id, "Not eligible")
    assert rejected.status == "Rejected"
    with pytest.raises(ValidationError):
        ctx.advances.mark_advance_paid(admin_session, adv_rej.id)

    # Approve then Pay adv1
    approved = ctx.advances.approve_advance(admin_session, adv1.id, "Approved")
    assert approved.status == "Approved"
    paid = ctx.advances.mark_advance_paid(admin_session, adv1.id, paid_reference="PAY-1001")
    assert paid.status == "Paid"
    assert ctx.advances.get_employee_balance(admin_session, emp.id) == (500000, 0, 500000)


def test_partial_full_fifo_recovery_and_validations(ctx: AppContext, admin_session) -> None:
    emp, modes = _setup_emp_and_modes(ctx, admin_session)
    # Two paid advances: 3000 + 2000 = 5000
    a1 = ctx.advances.request_advance(
        admin_session, employee_id=emp.id, advance_date="2027-01-01",
        amount_rupees="3000", reason="First", payment_mode_id=modes["Cash"].id,
    )
    a2 = ctx.advances.request_advance(
        admin_session, employee_id=emp.id, advance_date="2027-01-10",
        amount_rupees="2000", reason="Second", payment_mode_id=modes["Bank"].id,
    )
    for adv in (a1, a2):
        ctx.advances.approve_advance(admin_session, adv.id)
        ctx.advances.mark_advance_paid(admin_session, adv.id)

    # Partial recovery exceeding balance rejected
    with pytest.raises(ValidationError, match="exceeds"):
        ctx.advances.record_recovery(
            admin_session, employee_id=emp.id, recovery_date="2027-01-15",
            amount_rupees="6000", recovery_reference="RCPT-OVER",
        )

    # Partial recovery of 1500 -> a1 becomes Partially Recovered (1500/3000), balance = 3500
    r1 = ctx.advances.record_recovery(
        admin_session, employee_id=emp.id, recovery_date="2027-01-20",
        amount_rupees="1500.00", recovery_reference="RCPT-001", remarks="Installment 1",
    )
    assert r1.recovery_number == "RCV-0001"
    assert ctx.advances.get_employee_balance(admin_session, emp.id) == (500000, 150000, 350000)

    # Duplicate reference blocked
    with pytest.raises(ConflictError):
        ctx.advances.record_recovery(
            admin_session, employee_id=emp.id, recovery_date="2027-01-21",
            amount_rupees="500.00", recovery_reference="rcpt-001",
        )

    # FIFO recovery of 2000 closes a1 (1500) and partially recovers a2 (500)
    r2 = ctx.advances.record_recovery(
        admin_session, employee_id=emp.id, recovery_date="2027-02-01",
        amount_rupees="2000.00", recovery_reference="RCPT-002",
    )
    assert len(r2.allocations) == 2
    adv_map = {a.id: a for a in ctx.advances.list_advances(admin_session, employee_id=emp.id)}
    assert adv_map[a1.id].status == "Fully Recovered"
    assert adv_map[a2.id].status == "Partially Recovered"
    assert ctx.advances.get_employee_balance(admin_session, emp.id) == (500000, 350000, 150000)

    # Full recovery of remaining 1500 closes a2 cleanly
    ctx.advances.record_recovery(
        admin_session, employee_id=emp.id, recovery_date="2027-03-01",
        amount_rupees="1500.00", recovery_reference="RCPT-003",
    )
    assert ctx.advances.get_employee_balance(admin_session, emp.id) == (500000, 500000, 0)


def test_advance_rbac_enforcement(ctx: AppContext, admin_session, make_user_session) -> None:
    emp, modes = _setup_emp_and_modes(ctx, admin_session)
    entry = make_user_session("entry_a", RoleCode.DATA_ENTRY)
    viewer = make_user_session("viewer_a", RoleCode.VIEWER)

    # Data Entry can view advances, cannot request/approve/pay/recover
    assert ctx.advances.list_advances(entry) == []
    with pytest.raises(AuthorizationError):
        ctx.advances.request_advance(
            entry, employee_id=emp.id, advance_date="2027-01-01",
            amount_rupees="1000", reason="Blocked", payment_mode_id=modes["Cash"].id,
        )

    # Viewer cannot view or mutate advances
    with pytest.raises(AuthorizationError):
        ctx.advances.list_advances(viewer)
