"""Tests for Phase 6 Salary Payment Register, Bank Details masking, audit hygiene, and Bank Export templates."""

from __future__ import annotations

import csv
from pathlib import Path

from openpyxl import load_workbook
import pytest

from payroll_pro.exceptions import AuthorizationError, ConflictError, ValidationError
from payroll_pro.models import mask_account_number
from payroll_pro.security.permissions import RoleCode
from payroll_pro.services.master_service import MasterKind


def _comp_ids(ctx, session) -> dict[str, int]:
    return {c.code: c.id for c in ctx.salary.list_components(session)}


def _setup_finalized_two_employees(ctx, admin_session):
    dept = ctx.masters.create_item(admin_session, MasterKind.DEPARTMENT, name="Packaging")
    cat = ctx.masters.list_categories(admin_session)[0]
    modes = {m.name: m for m in ctx.masters.list_payment_modes(admin_session)}
    cm = _comp_ids(ctx, admin_session)

    ctx.payroll.update_settings(
        admin_session,
        payroll_month=1, payroll_year=2027, calc_method="CALENDAR_DAYS", standard_working_days=26,
        rounding_mode="NONE", cutoff_day=28, default_payment_mode_id=modes["Bank"].id,
        require_approval=True, auto_include_approved_ot=True, auto_apply_advance_schedule=True,
    )

    e1 = ctx.employees.register_employee(
        admin_session, full_name="Priya Sharma", gender="Female", date_of_birth="1993-03-01",
        date_of_joining="2024-01-01", department_id=dept.id, designation="Analyst", category_id=cat.id,
    )
    e2 = ctx.employees.register_employee(
        admin_session, full_name="Arjun Patel", gender="Male", date_of_birth="1991-08-12",
        date_of_joining="2024-01-01", department_id=dept.id, designation="Operator", category_id=cat.id,
    )
    for e in (e1, e2):
        ctx.salary.assign_salary_structure(
            admin_session, employee_id=e.id, effective_date="2026-01-01",
            amounts_paise={cm["BASIC"]: 1_500_000, cm["HRA"]: 500_000},
        )
    run = ctx.payroll.generate_payroll_run(admin_session, year=2027, month=1)
    ctx.payroll.submit_for_approval(admin_session, run.id)
    ctx.payroll.approve_run(admin_session, run.id)
    ctx.payroll.finalize_run(admin_session, run.id)
    return e1, e2, modes, run


def test_payment_register_lifecycle_and_duplicate_ref_protection(ctx, admin_session, make_user_session) -> None:
    e1, e2, modes, _run = _setup_finalized_two_employees(ctx, admin_session)

    # Sync creates Pending rows — NEVER Paid automatically
    created = ctx.payments.sync_from_finalized_payroll(admin_session, year=2027, month=1)
    assert created == 2
    assert ctx.payments.sync_from_finalized_payroll(admin_session, year=2027, month=1) == 0

    pays = ctx.payments.list_payments(admin_session, year=2027, month=1)
    assert all(p.status == "Pending" for p in pays)

    # Marking Paid requires payment_date
    with pytest.raises(ValidationError):
        ctx.payments.update_payment(
            admin_session, pays[0].id, status="Paid", payment_mode_id=modes["Bank"].id,
            payment_date="", transaction_reference="TXN-001",
        )

    p1 = ctx.payments.update_payment(
        admin_session, pays[0].id, status="Paid", payment_mode_id=modes["Bank"].id,
        payment_date="2027-02-01", transaction_reference="TXN-UNIQUE-1", remarks="NEFT cleared",
    )
    assert p1.status == "Paid"

    # Duplicate reference must be rejected
    with pytest.raises(ConflictError):
        ctx.payments.update_payment(
            admin_session, pays[1].id, status="Failed", payment_mode_id=modes["Bank"].id,
            payment_date="2027-02-01", transaction_reference="TXN-UNIQUE-1",
        )

    # Bulk update status
    updated = ctx.payments.bulk_update_status(
        admin_session, [pays[0].id, pays[1].id], status="Paid",
        payment_date="2027-02-02", reference_prefix="BATCH-FEB",
    )
    assert updated == 2
    refreshed = ctx.payments.list_payments(admin_session, year=2027, month=1, status="Paid")
    assert len(refreshed) == 2

    # RBAC: Viewer can view, cannot update
    viewer = make_user_session("view_pay", RoleCode.VIEWER)
    assert len(ctx.payments.list_payments(viewer, year=2027, month=1)) == 2
    with pytest.raises(AuthorizationError):
        ctx.payments.sync_from_finalized_payroll(viewer, year=2027, month=1)


def test_bank_masking_no_raw_audit_leaks_and_configurable_exports(ctx, admin_session, make_user_session, tmp_path: Path) -> None:
    e1, e2, modes, _run = _setup_finalized_two_employees(ctx, admin_session)
    ctx.payments.sync_from_finalized_payroll(admin_session, year=2027, month=1)

    raw_acct = "12345678901234"
    raw_ifsc = "SBIN0001234"
    assert mask_account_number(raw_acct) == "**********1234"
    assert mask_account_number("123") == "***"

    # Only add bank details for e1 (e2 intentionally missing -> reported as skipped)
    saved = ctx.bank_export.save_bank_detail(
        admin_session,
        employee_id=e1.id,
        account_holder_name="Priya Sharma",
        bank_name="State Bank of India",
        account_number=raw_acct,
        ifsc_code=raw_ifsc,
        branch="Main Branch",
    )
    assert saved.masked_account_number == "**********1234"

    # Save custom CSV template
    custom_tpl = ctx.bank_export.save_template(
        admin_session,
        template_name="Custom CSV Payout",
        file_format="CSV",
        columns=[
            ("Beneficiary", "account_holder_name"),
            ("Acct No", "account_number"),
            ("IFSC", "ifsc_code"),
            ("Amount", "net_salary"),
            ("Ref", "payment_reference"),
        ],
    )
    assert custom_tpl.file_format == "CSV"

    # Export CSV using custom template
    csv_out, cnt_csv, missing_csv = ctx.bank_export.export_transfer_file(
        admin_session, year=2027, month=1, template_id=custom_tpl.id,
        output_path=tmp_path / "payout.csv",
    )
    assert cnt_csv == 1
    assert missing_csv == [e2.emp_code]
    with csv_out.open("r", encoding="utf-8") as f:
        rows = list(csv.reader(f))
    assert rows[0] == ["Beneficiary", "Acct No", "IFSC", "Amount", "Ref"]
    assert rows[1][0] == "Priya Sharma"
    assert rows[1][1] == raw_acct
    assert rows[1][2] == raw_ifsc

    # Export default Excel template
    excel_tpl = [t for t in ctx.bank_export.list_templates(admin_session) if t.file_format == "EXCEL"][0]
    xlsx_out, cnt_xlsx, missing_xlsx = ctx.bank_export.export_transfer_file(
        admin_session, year=2027, month=1, template_id=excel_tpl.id,
        output_path=tmp_path / "payout.xlsx",
    )
    assert cnt_xlsx == 1
    assert missing_xlsx == [e2.emp_code]
    wb = load_workbook(xlsx_out)
    assert wb.active.max_row == 2

    # CRITICAL SECURITY CHECK: Audit logs must NEVER contain raw account number or raw IFSC!
    with ctx.db.connection() as conn:
        audit_blobs = [str(r[0]) for r in conn.execute("SELECT details_json FROM audit_logs").fetchall()]
    joined = "\n".join(audit_blobs)
    assert raw_acct not in joined
    assert raw_ifsc not in joined
    assert "**********1234" in joined

    # RBAC checks
    viewer = make_user_session("view_bank", RoleCode.VIEWER)
    with pytest.raises(AuthorizationError):
        ctx.bank_export.save_bank_detail(
            viewer, employee_id=e2.id, account_holder_name="X", bank_name="Y",
            account_number="998877665544", ifsc_code="HDFC0001111",
        )
    with pytest.raises(AuthorizationError):
        ctx.bank_export.export_transfer_file(
            viewer, year=2027, month=1, template_id=excel_tpl.id,
            output_path=tmp_path / "denied.xlsx",
        )
