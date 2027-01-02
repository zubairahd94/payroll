"""Service-level tests for Phase 4 settings, shifts, attendance, holidays, leaves, OT, bulk 500, and RBAC."""

from __future__ import annotations

import pytest

from payroll_pro.exceptions import AuthorizationError, ConflictError, ValidationError
from payroll_pro.security.permissions import RoleCode
from payroll_pro.services.master_service import MasterKind


def _setup_org(ctx, admin_session):
    dept = ctx.masters.create_item(admin_session, MasterKind.DEPARTMENT, name="Production")
    cat = ctx.masters.list_categories(admin_session)[0]
    emp = ctx.employees.register_employee(
        admin_session,
        full_name="Rajesh Sharma",
        gender="Male",
        date_of_birth="1990-02-15",
        date_of_joining="2024-01-10",
        department_id=dept.id,
        designation="Supervisor",
        category_id=cat.id,
    )
    return dept, cat, emp


def test_settings_shifts_assignment_and_rbac(ctx, admin_session, make_user_session) -> None:
    mgr = make_user_session("pm_p4", RoleCode.PAYROLL_MANAGER)
    de = make_user_session("de_p4", RoleCode.DATA_ENTRY)
    viewer = make_user_session("vw_p4", RoleCode.VIEWER)

    # Only Admin can update attendance settings
    with pytest.raises(AuthorizationError):
        ctx.attendance.update_settings(
            mgr,
            working_days=["Monday"],
            weekly_off_days=["Sunday"],
            full_day_minutes=480,
            half_day_minutes=240,
            grace_period_minutes=10,
            duplicate_punch_window_seconds=60,
            ot_enabled=True,
            ot_min_minutes=30,
            ot_rate_normal_paise=12000,
            ot_rate_weekly_off_paise=18000,
            ot_rate_holiday_paise=24000,
        )

    s = ctx.attendance.update_settings(
        admin_session,
        working_days=["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"],
        weekly_off_days=["Sunday"],
        full_day_minutes=480,
        half_day_minutes=240,
        grace_period_minutes=10,
        duplicate_punch_window_seconds=60,
        ot_enabled=True,
        ot_min_minutes=30,
        ot_rate_normal_paise=12000,
        ot_rate_weekly_off_paise=18000,
        ot_rate_holiday_paise=24000,
    )
    assert s.ot_enabled is True
    assert s.ot_rate_normal_paise == 12000

    # Shift CRUD & duplicate prevention
    sh = ctx.attendance.create_shift(
        mgr, name="General", start_time="09:00", end_time="18:00", break_minutes=60, grace_period_minutes=10
    )
    assert sh.shift_code == "SHF-0001"
    with pytest.raises(ConflictError):
        ctx.attendance.create_shift(
            admin_session, name="general", start_time="08:00", end_time="17:00", break_minutes=60, grace_period_minutes=0
        )

    # Data entry cannot create shifts or approve OT, Viewer cannot record attendance
    with pytest.raises(AuthorizationError):
        ctx.attendance.create_shift(
            de, name="Night", start_time="22:00", end_time="06:00", break_minutes=30, grace_period_minutes=10
        )

    dept, _cat, emp = _setup_org(ctx, admin_session)
    ctx.attendance.assign_shift(mgr, employee_id=emp.id, shift_id=sh.id, effective_from="2027-01-01")
    assert ctx.attendance.get_current_shift(viewer, emp.id).id == sh.id

    with pytest.raises(AuthorizationError):
        ctx.attendance.record_attendance(
            viewer, employee_id=emp.id, attendance_date="2027-01-04", in_time="09:00", out_time="18:00"
        )


def test_attendance_entry_duplicate_correction_history_and_approval(ctx, admin_session) -> None:
    _dept, _cat, emp = _setup_org(ctx, admin_session)
    sh = ctx.attendance.create_shift(
        admin_session, name="Day", start_time="09:00", end_time="18:00", break_minutes=60, grace_period_minutes=5
    )
    ctx.attendance.assign_shift(admin_session, employee_id=emp.id, shift_id=sh.id, effective_from="2027-01-01")

    rec = ctx.attendance.record_attendance(
        admin_session, employee_id=emp.id, attendance_date="2027-01-04", in_time="09:20", out_time="18:00"
    )
    assert rec.late_minutes == 20
    assert rec.approval_status == "Pending"

    with pytest.raises(ConflictError):
        ctx.attendance.record_attendance(
            admin_session, employee_id=emp.id, attendance_date="2027-01-04", shift_id=sh.id, in_time="09:00", out_time="18:00"
        )

    # Approve, then correct -> must reset to Pending and record history
    assert ctx.attendance.approve_attendance(admin_session, [rec.id]) == 1
    updated = ctx.attendance.update_attendance(
        admin_session, rec.id, in_time="09:00", out_time="18:00", remarks="Biometric clock corrected"
    )
    assert updated.late_minutes == 0
    assert updated.approval_status == "Pending"

    hist = ctx.attendance.get_attendance_history(admin_session, rec.id)
    assert [h.event_type for h in hist] == ["CORRECTED", "APPROVED", "CREATED"]


def test_overtime_and_leave_workflows(ctx, admin_session, make_user_session) -> None:
    de = make_user_session("de_ot", RoleCode.DATA_ENTRY)
    _dept, _cat, emp = _setup_org(ctx, admin_session)
    ctx.attendance.update_settings(
        admin_session,
        working_days=["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"],
        weekly_off_days=["Sunday"],
        full_day_minutes=480,
        half_day_minutes=240,
        grace_period_minutes=10,
        duplicate_punch_window_seconds=60,
        ot_enabled=True,
        ot_min_minutes=30,
        ot_rate_normal_paise=10000,
        ot_rate_weekly_off_paise=15000,
        ot_rate_holiday_paise=20000,
    )

    ot = ctx.attendance.record_overtime(
        de, employee_id=emp.id, ot_date="2027-01-04", ot_type="Holiday", regular_minutes=0, ot_minutes=120, reason="Urgent run"
    )
    assert ot.rate_paise_per_hr == 20000
    assert ot.amount_paise == 40000
    assert ot.status == "Pending"

    # Pending OT cannot be marked Paid and is NOT eligible for Phase 5 payroll
    with pytest.raises(ValidationError):
        ctx.attendance.mark_overtime_paid(admin_session, ot.id)
    assert ctx.attendance.list_payroll_eligible_overtime(admin_session, date_from="2027-01-01", date_to="2027-01-31") == []

    # Approve -> eligible for payroll
    ctx.attendance.approve_overtime(admin_session, ot.id, "Approved OK")
    eligible = ctx.attendance.list_payroll_eligible_overtime(admin_session, date_from="2027-01-01", date_to="2027-01-31")
    assert len(eligible) == 1 and eligible[0].ot_code == ot.ot_code

    paid = ctx.attendance.mark_overtime_paid(admin_session, ot.id, "Paid in cash")
    assert paid.status == "Paid"

    # Holiday & Leave workflows
    hol = ctx.attendance.create_holiday(admin_session, name="Republic Day", holiday_date="2027-01-26", holiday_type="Public")
    assert hol.holiday_date == "2027-01-26"

    lv = ctx.attendance.record_leave(
        de, employee_id=emp.id, leave_date="2027-01-06", leave_type="Casual Leave", num_days="0.5", reason="Personal"
    )
    assert lv.approval_status == "Pending"
    decided = ctx.attendance.decide_leave(admin_session, lv.id, approve=True, decision_remarks="OK")
    assert decided.approval_status == "Approved"


def test_bulk_attendance_500_employees(ctx, admin_session) -> None:
    dept = ctx.masters.create_item(admin_session, MasterKind.DEPARTMENT, name="Plant")
    cat = ctx.masters.list_categories(admin_session)[0]
    sh = ctx.attendance.create_shift(
        admin_session, name="Shift A", start_time="08:00", end_time="16:30", break_minutes=30, grace_period_minutes=5
    )
    for i in range(500):
        ctx.employees.register_employee(
            admin_session,
            full_name=f"Worker {i + 1:03d}",
            gender="Male",
            date_of_birth="1992-01-01",
            date_of_joining="2024-01-01",
            department_id=dept.id,
            designation="Operator",
            category_id=cat.id,
        )

    created, skipped = ctx.attendance.record_bulk_attendance(
        admin_session, attendance_date="2027-01-04", shift_id=sh.id, status="Present", in_time="08:00", out_time="16:30"
    )
    assert (created, skipped) == (500, 0)

    # Re-running skips all 500 duplicates
    created2, skipped2 = ctx.attendance.record_bulk_attendance(
        admin_session, attendance_date="2027-01-04", shift_id=sh.id, status="Present", in_time="08:00", out_time="16:30"
    )
    assert (created2, skipped2) == (0, 500)
