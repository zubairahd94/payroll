"""Tests for Employee Master registration, editing, history, RBAC, search, and 500-employee scale."""

from __future__ import annotations

import pytest

from payroll_pro.exceptions import AuthorizationError, ValidationError
from payroll_pro.models import EmployeeFilter
from payroll_pro.security.permissions import RoleCode
from payroll_pro.services.container import AppContext
from payroll_pro.services.master_service import MasterKind


def _seed_masters(ctx: AppContext, admin_session):
    prod = ctx.masters.create_item(admin_session, MasterKind.DEPARTMENT, name="Production")
    pack = ctx.masters.create_item(admin_session, MasterKind.DEPARTMENT, name="Packing")
    acct = ctx.masters.create_item(admin_session, MasterKind.DEPARTMENT, name="Accounts")
    cats = {c.name: c for c in ctx.masters.list_categories(admin_session)}
    return [prod, pack, acct], cats


def test_register_edit_deactivate_reactivate_and_history(ctx: AppContext, admin_session) -> None:
    depts, cats = _seed_masters(ctx, admin_session)

    emp1 = ctx.employees.register_employee(
        admin_session,
        full_name="Suresh Verma",
        gender="Male",
        date_of_birth="1992-05-14",
        date_of_joining="2024-01-10",
        department_id=depts[0].id,
        designation="Operator",
        category_id=cats["ESI + PF"].id,
        mobile_number="+91 98765-43210",
        address="Plot 12, GIDC Estate",
    )
    assert emp1.emp_code == "RPP-0001"
    assert emp1.mobile_number == "+919876543210"
    assert emp1.is_active is True

    emp2 = ctx.employees.register_employee(
        admin_session,
        full_name="Meena Desai",
        gender="Female",
        date_of_birth="1995-08-20",
        date_of_joining="2025-03-01",
        department_id=depts[1].id,
        designation="Supervisor",
        category_id=cats["PF"].id,
    )
    assert emp2.emp_code == "RPP-0002"

    # Edit employee
    updated = ctx.employees.update_employee(
        admin_session,
        employee_id=emp1.id,
        full_name="Suresh K. Verma",
        gender="Male",
        date_of_birth="1992-05-14",
        date_of_joining="2024-01-10",
        department_id=depts[1].id,
        designation="Senior Operator",
        category_id=cats["PF"].id,
        mobile_number="9876543210",
        address="Plot 14, GIDC Estate",
    )
    assert updated.department_name == "Packing"
    assert updated.designation == "Senior Operator"

    # Deactivate and reactivate
    deact = ctx.employees.set_employee_active(admin_session, emp1.id, False, reason="Resigned")
    assert deact.is_active is False and deact.deactivated_at is not None

    react = ctx.employees.set_employee_active(admin_session, emp1.id, True)
    assert react.is_active is True and react.deactivated_at is None

    history = ctx.employees.get_history(admin_session, emp1.id)
    events = [h.event_type for h in history]
    assert events == ["REACTIVATED", "DEACTIVATED", "UPDATED", "REGISTERED"]
    assert "department" in history[2].changes


def test_employee_validation_and_inactive_masters(ctx: AppContext, admin_session) -> None:
    depts, cats = _seed_masters(ctx, admin_session)
    ctx.masters.set_item_active(admin_session, MasterKind.DEPARTMENT, depts[2].id, False)

    # Inactive department blocked for new registration
    with pytest.raises(ValidationError, match="inactive"):
        ctx.employees.register_employee(
            admin_session,
            full_name="Test Emp",
            gender="Male",
            date_of_birth="1990-01-01",
            date_of_joining="2025-01-01",
            department_id=depts[2].id,
            designation="Clerk",
            category_id=cats["Non"].id,
        )

    # Joining before DOB rejected
    with pytest.raises(ValidationError, match="earlier"):
        ctx.employees.register_employee(
            admin_session,
            full_name="Bad Dates",
            gender="Male",
            date_of_birth="2000-01-01",
            date_of_joining="1999-01-01",
            department_id=depts[0].id,
            designation="Helper",
            category_id=cats["ESI"].id,
        )

    # Bad mobile rejected
    with pytest.raises(ValidationError, match="Mobile"):
        ctx.employees.register_employee(
            admin_session,
            full_name="Bad Mobile",
            gender="Male",
            date_of_birth="1995-01-01",
            date_of_joining="2025-01-01",
            department_id=depts[0].id,
            designation="Helper",
            category_id=cats["ESI"].id,
            mobile_number="12345",
        )


def test_employee_rbac_enforcement(ctx: AppContext, admin_session, make_user_session) -> None:
    depts, cats = _seed_masters(ctx, admin_session)
    mgr = make_user_session("mgr_e", RoleCode.PAYROLL_MANAGER)
    entry = make_user_session("entry_e", RoleCode.DATA_ENTRY)
    viewer = make_user_session("viewer_e", RoleCode.VIEWER)

    emp = ctx.employees.register_employee(
        mgr,
        full_name="Ravi Nair",
        gender="Male",
        date_of_birth="1993-04-04",
        date_of_joining="2025-02-01",
        department_id=depts[0].id,
        designation="Technician",
        category_id=cats["ESI"].id,
    )

    for sess in (entry, viewer):
        rows, total = ctx.employees.query_employees(sess)
        assert total == 1 and rows[0].emp_code == emp.emp_code
        with pytest.raises(AuthorizationError):
            ctx.employees.register_employee(
                sess,
                full_name="Blocked",
                gender="Male",
                date_of_birth="1993-04-04",
                date_of_joining="2025-02-01",
                department_id=depts[0].id,
                designation="Helper",
                category_id=cats["ESI"].id,
            )
        with pytest.raises(AuthorizationError):
            ctx.employees.set_employee_active(sess, emp.id, False)


def test_500_employees_search_filter_and_pagination(ctx: AppContext, admin_session) -> None:
    depts, cats = _seed_masters(ctx, admin_session)
    cat_list = [cats["ESI"], cats["PF"], cats["ESI + PF"], cats["Non"]]

    for i in range(1, 501):
        emp = ctx.employees.register_employee(
            admin_session,
            full_name=f"Employee {i:03d}",
            gender="Male" if i % 2 else "Female",
            date_of_birth="1990-06-15",
            date_of_joining="2024-04-01",
            department_id=depts[i % 3].id,
            designation="Operator",
            category_id=cat_list[i % 4].id,
            mobile_number=f"98000{i:05d}",
        )
        if i % 50 == 0:
            ctx.employees.set_employee_active(admin_session, emp.id, False, reason="Inactive test")

    # Pagination page 1 & page 10
    p1, total = ctx.employees.query_employees(admin_session, EmployeeFilter(limit=50, offset=0))
    p10, _ = ctx.employees.query_employees(admin_session, EmployeeFilter(limit=50, offset=450))
    assert total == 500
    assert len(p1) == 50 and p1[0].emp_code == "RPP-0001"
    assert len(p10) == 50 and p10[-1].emp_code == "RPP-0500"

    # Search by ID
    by_id, cnt_id = ctx.employees.query_employees(admin_session, EmployeeFilter(search="RPP-0333"))
    assert cnt_id == 1 and by_id[0].full_name == "Employee 333"

    # Filter by status
    _, inactive_cnt = ctx.employees.query_employees(admin_session, EmployeeFilter(status="Inactive"))
    _, active_cnt = ctx.employees.query_employees(admin_session, EmployeeFilter(status="Active"))
    assert inactive_cnt == 10
    assert active_cnt == 490

    # Dashboard reflects live Phase 2 counts
    summary = ctx.dashboard.get_summary(admin_session)
    assert summary.total_employees == 500
    assert summary.active_employees == 490
    assert summary.inactive_employees == 10
    assert summary.total_departments == 3
    assert summary.total_categories == 4
    assert summary.total_payment_modes == 2
