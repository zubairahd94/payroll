"""End-to-end Phase 5 PayrollService tests covering integration, workflow, locks, ledger sync, RBAC, and 500 employees."""

from __future__ import annotations

import pytest

from payroll_pro.exceptions import AuthorizationError, ValidationError
from payroll_pro.security.permissions import RoleCode
from payroll_pro.services.master_service import MasterKind


def _comp_ids(ctx, session) -> dict[str, int]:
    return {c.code: c.id for c in ctx.salary.list_components(session)}


def _setup_employee(ctx, admin_session, dept, cat, name="Anita Desai", doj="2024-01-01", basic_rs=15000, hra_rs=5000):
    emp = ctx.employees.register_employee(
        admin_session, full_name=name, gender="Female", date_of_birth="1992-04-10",
        date_of_joining=doj, department_id=dept.id, designation="Operator", category_id=cat.id,
    )
    cm = _comp_ids(ctx, admin_session)
    ctx.salary.assign_salary_structure(
        admin_session,
        employee_id=emp.id,
        effective_date="2026-01-01",
        amounts_paise={cm["BASIC"]: basic_rs * 100, cm["HRA"]: hra_rs * 100},
    )
    return emp


def test_full_payroll_integration_lop_ot_statutory_advance_ledger_and_workflow(ctx, admin_session, make_user_session) -> None:
    dept = ctx.masters.create_item(admin_session, MasterKind.DEPARTMENT, name="Production")
    cats = {c.name: c for c in ctx.masters.list_categories(admin_session)}
    bank = [m for m in ctx.masters.list_payment_modes(admin_session) if m.name == "Bank"][0]

    # Configure payroll policy (FIXED_DAYS = 25, NEAREST_RUPEE) and statutory PF 10% emp / 10% er
    ctx.payroll.update_settings(
        admin_session,
        payroll_month=1, payroll_year=2027, calc_method="FIXED_DAYS", standard_working_days=25,
        rounding_mode="NEAREST_RUPEE", cutoff_day=28, default_payment_mode_id=bank.id,
        require_approval=True, auto_include_approved_ot=True, auto_apply_advance_schedule=True,
    )
    ctx.payroll.save_statutory_config(
        admin_session,
        rule_code="PF", name="PF", effective_from="2026-01-01", calc_basis="BASIC",
        eligible_categories=["PF", "ESI + PF"], wage_ceiling_paise=0,
        employee_rate_percent="10.00", employer_rate_percent="10.00",
        fixed_employee_paise=0, fixed_employer_paise=0, is_enabled=True,
    )

    emp = _setup_employee(ctx, admin_session, dept, cats["PF"], name="Kiran Verma", basic_rs=15000, hra_rs=10000)
    sh = ctx.attendance.create_shift(admin_session, name="Gen", start_time="09:00", end_time="18:00", break_minutes=60, grace_period_minutes=5)

    # Mark Absent on 2027-01-04 AND approved LOP leave on SAME date -> must NOT double-deduct LOP!
    ctx.attendance.record_attendance(admin_session, employee_id=emp.id, attendance_date="2027-01-04", shift_id=sh.id, status="Absent")
    lv_lop = ctx.attendance.record_leave(admin_session, employee_id=emp.id, leave_date="2027-01-04", leave_type="Loss of Pay", num_days="1", reason="Absent day")
    ctx.attendance.decide_leave(admin_session, lv_lop.id, approve=True)
    # Paid leave on 2027-01-05 -> NOT deducted
    lv_cl = ctx.attendance.record_leave(admin_session, employee_id=emp.id, leave_date="2027-01-05", leave_type="Casual Leave", num_days="1", reason="Family")
    ctx.attendance.decide_leave(admin_session, lv_cl.id, approve=True)
    # Weekly Off & Holiday -> NOT deducted
    ctx.attendance.record_attendance(admin_session, employee_id=emp.id, attendance_date="2027-01-03", shift_id=sh.id, status="Weekly Off")
    ctx.attendance.record_attendance(admin_session, employee_id=emp.id, attendance_date="2027-01-26", shift_id=sh.id, status="Holiday")

    # Approved OT (₹500) + Pending OT (excluded!)
    ot_ok = ctx.attendance.record_overtime(admin_session, employee_id=emp.id, ot_date="2027-01-06", ot_type="Normal Day", regular_minutes=480, ot_minutes=120, reason="Rush", rate_paise_per_hr=25000)
    ctx.attendance.approve_overtime(admin_session, ot_ok.id)
    ctx.attendance.record_overtime(admin_session, employee_id=emp.id, ot_date="2027-01-07", ot_type="Normal Day", regular_minutes=480, ot_minutes=60, reason="Unapproved", rate_paise_per_hr=25000)

    # Paid advance of ₹5,000 + approved monthly recovery schedule of ₹2,000
    adv = ctx.advances.request_advance(admin_session, employee_id=emp.id, advance_date="2027-01-02", amount_rupees="5000", reason="Medical", payment_mode_id=bank.id)
    ctx.advances.approve_advance(admin_session, adv.id)
    ctx.advances.mark_advance_paid(admin_session, adv.id, paid_reference="ADV-PAY-1")
    sch = ctx.payroll.create_advance_schedule(admin_session, employee_id=emp.id, monthly_amount_rupees="2000", effective_from="2027-01-01")
    ctx.payroll.approve_advance_schedule(admin_session, sch.id)

    # Generate payroll run
    run = ctx.payroll.generate_payroll_run(admin_session, year=2027, month=1)
    assert run.status == "Calculated"
    assert run.employee_count == 1
    assert run.error_count == 0
    # Unapproved OT warning must be present
    vals = ctx.payroll.list_validations(admin_session, run.id)
    assert any(v.code == "UNAPPROVED_OT" for v in vals)

    rec = ctx.payroll.list_records(admin_session, run_id=run.id)[0]
    assert rec.lop_days == "1"  # NOT 2! No double deduction of Absent + LOP on same date
    assert rec.paid_leave_days == "1"
    assert rec.overtime_paise == 50_000  # ONLY approved ₹500 OT
    assert rec.lop_deduction_paise == 100_000  # ₹25,000 / 25 * 1 = ₹1,000
    assert rec.advance_recovery_paise == 200_000  # ₹2,000 schedule
    assert rec.employer_pf_paise == rec.employee_pf_paise
    assert rec.gross_earnings_paise == 2_550_000  # ₹25,000 + ₹500 OT
    # Payable basic = 15000 * 24 / 25 = 14400 -> 10% PF = 1440
    assert rec.employee_pf_paise == 144_000
    assert rec.net_salary_paise == 2_550_000 - (144_000 + 100_000 + 200_000)

    # Duplicate employee-month payroll in a second run produces DUPLICATE_PAYROLL error
    dup_run = ctx.payroll.generate_payroll_run(admin_session, year=2027, month=1)
    assert dup_run.error_count >= 1
    assert any(v.code == "DUPLICATE_PAYROLL" for v in ctx.payroll.list_validations(admin_session, dup_run.id))

    # Workflow: Submit -> Approve -> Finalize -> Reopen -> Re-submit -> Approve -> Finalize -> Paid
    mgr = make_user_session("pm_p5", RoleCode.PAYROLL_MANAGER)
    ctx.payroll.submit_for_approval(mgr, run.id)
    ctx.payroll.approve_run(mgr, run.id, "Checked")
    ctx.payroll.finalize_run(mgr, run.id)

    # Finalized run cannot be silently recalculated
    with pytest.raises(ValidationError):
        ctx.payroll.recalculate_run(admin_session, run.id)

    # Payroll Manager cannot reopen (Admin-only)
    with pytest.raises(AuthorizationError):
        ctx.payroll.reopen_run(mgr, run.id, "Need adjustment")

    # Admin reopens with mandatory reason, recalculates, approves, finalizes, and records payment
    reopened = ctx.payroll.reopen_run(admin_session, run.id, "Verified correction window")
    assert reopened.status == "Reopened"
    ctx.payroll.recalculate_run(admin_session, run.id)
    ctx.payroll.submit_for_approval(admin_session, run.id)
    ctx.payroll.approve_run(admin_session, run.id)
    ctx.payroll.finalize_run(admin_session, run.id)
    paid = ctx.payroll.record_payment(admin_session, run.id, payment_date="2027-02-01", payment_mode_id=bank.id, payment_reference="SAL-JAN27-01")
    assert paid.status == "Paid"

    # Paid run CANNOT be reopened
    with pytest.raises(ValidationError):
        ctx.payroll.reopen_run(admin_session, run.id, "Trying to reopen paid run")

    # Advance recovery must be reflected in Employee Financial Ledger & OT marked Paid
    ledger = ctx.ledger.get_employee_ledger(admin_session, emp.id)
    assert ledger.total_recovered_paise == 200_000
    assert ledger.outstanding_balance_paise == 300_000
    ot_refreshed = [o for o in ctx.attendance.list_overtime(admin_session, employee_id=emp.id) if o.id == ot_ok.id][0]
    assert ot_refreshed.status == "Paid"


def test_payroll_generation_500_employees_and_rbac(ctx, admin_session, make_user_session) -> None:
    dept = ctx.masters.create_item(admin_session, MasterKind.DEPARTMENT, name="Plant")
    cat = ctx.masters.list_categories(admin_session)[0]
    cm = _comp_ids(ctx, admin_session)

    for i in range(500):
        e = ctx.employees.register_employee(
            admin_session, full_name=f"Employee {i + 1:03d}", gender="Male",
            date_of_birth="1992-01-01", date_of_joining="2025-01-01",
            department_id=dept.id, designation="Operator", category_id=cat.id,
        )
        ctx.salary.assign_salary_structure(
            admin_session, employee_id=e.id, effective_date="2026-01-01",
            amounts_paise={cm["BASIC"]: 1_200_000, cm["HRA"]: 300_000},
        )

    viewer = make_user_session("vw_p5", RoleCode.VIEWER)
    with pytest.raises(AuthorizationError):
        ctx.payroll.generate_payroll_run(viewer, year=2027, month=1)

    run = ctx.payroll.generate_payroll_run(admin_session, year=2027, month=1)
    assert run.employee_count == 500
    assert run.error_count == 0
    assert run.total_gross_paise == 500 * 1_500_000
    assert run.total_net_paise == 500 * 1_500_000


def test_effective_dated_salary_revision_applies_only_to_matching_period(ctx, admin_session) -> None:
    dept = ctx.masters.create_item(admin_session, MasterKind.DEPARTMENT, name="Dispatch")
    cat = ctx.masters.list_categories(admin_session)[0]
    cm = _comp_ids(ctx, admin_session)
    emp = _setup_employee(ctx, admin_session, dept, cat, name="Sonia Mehta", basic_rs=10000, hra_rs=2000)

    # Revision effective 2027-02-01 should NOT affect Jan 2027 payroll, only Feb 2027!
    ctx.salary.assign_salary_structure(
        admin_session, employee_id=emp.id, effective_date="2027-02-01",
        amounts_paise={cm["BASIC"]: 1_400_000, cm["HRA"]: 300_000},
    )

    jan_run = ctx.payroll.generate_payroll_run(admin_session, year=2027, month=1)
    jan_rec = ctx.payroll.list_records(admin_session, run_id=jan_run.id)[0]
    assert jan_rec.gross_earnings_paise == 1_200_000

    feb_run = ctx.payroll.generate_payroll_run(admin_session, year=2027, month=2)
    feb_rec = ctx.payroll.list_records(admin_session, run_id=feb_run.id)[0]
    assert feb_rec.gross_earnings_paise == 1_700_000
