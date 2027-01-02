"""Tests for Phase 6 Payslip generation, versioning, archive layout, words, RBAC, and 500-employee bulk PDF."""

from __future__ import annotations

from pathlib import Path

import pytest

from payroll_pro.exceptions import AuthorizationError, ValidationError
from payroll_pro.number_words import indian_financial_year, paise_to_words
from payroll_pro.security.permissions import RoleCode
from payroll_pro.services.master_service import MasterKind


def _comp_ids(ctx, session) -> dict[str, int]:
    return {c.code: c.id for c in ctx.salary.list_components(session)}


def _create_emp_with_salary(ctx, admin_session, dept, cat, name="Rohan Mehta", basic_rs=18000, hra_rs=7000):
    emp = ctx.employees.register_employee(
        admin_session, full_name=name, gender="Male", date_of_birth="1990-02-14",
        date_of_joining="2024-01-01", department_id=dept.id, designation="Operator", category_id=cat.id,
    )
    cm = _comp_ids(ctx, admin_session)
    ctx.salary.assign_salary_structure(
        admin_session,
        employee_id=emp.id,
        effective_date="2026-01-01",
        amounts_paise={cm["BASIC"]: basic_rs * 100, cm["HRA"]: hra_rs * 100},
    )
    return emp


def _finalize_run(ctx, session, run_id: int) -> None:
    ctx.payroll.submit_for_approval(session, run_id)
    ctx.payroll.approve_run(session, run_id, "Approved for payslip")
    ctx.payroll.finalize_run(session, run_id)


def test_number_words_and_indian_fy() -> None:
    assert paise_to_words(0) == "Rupees Zero Only"
    assert "One Lakh" in paise_to_words(10_000_000)
    assert "Twenty Five Thousand" in paise_to_words(2_500_000)
    assert "Fifty Paise" in paise_to_words(125_050)
    assert indian_financial_year(2027, 1) == "FY2026-27"
    assert indian_financial_year(2027, 3) == "FY2026-27"
    assert indian_financial_year(2027, 4) == "FY2027-28"
    assert indian_financial_year(2026, 12) == "FY2026-27"


def test_payslip_requires_finalized_payroll_matches_net_and_versions(ctx, admin_session, make_user_session, tmp_path: Path) -> None:
    dept = ctx.masters.create_item(admin_session, MasterKind.DEPARTMENT, name="Extrusion")
    cat = ctx.masters.list_categories(admin_session)[0]
    emp = _create_emp_with_salary(ctx, admin_session, dept, cat, name="Deepak Joshi", basic_rs=20000, hra_rs=5000)

    archive_dir = tmp_path / "archive"
    settings = ctx.payslips.update_settings(
        admin_session,
        company_name="Reliance Poly Pack",
        company_address="Plot 42, Industrial Area",
        company_logo_path="",
        company_phone="9876543210",
        company_email="hr@example.com",
        payslip_title="Monthly Salary Slip",
        currency_symbol="₹",
        signatory_name="HR Head",
        signatory_designation="Authorized Signatory",
        footer_text="Computer-generated payslip.",
        archive_dir=str(archive_dir),
        paper_size="A4",
        show_employer_contrib=True,
    )
    assert settings.payslip_title == "Monthly Salary Slip"

    run = ctx.payroll.generate_payroll_run(admin_session, year=2027, month=1)
    rec = ctx.payroll.list_records(admin_session, run_id=run.id)[0]

    # Must NOT allow preview or generation on Calculated / unapproved run
    assert ctx.payslips.list_eligible_records(admin_session, year=2027, month=1) == []
    with pytest.raises(ValidationError):
        ctx.payslips.preview_html(admin_session, rec.id)
    with pytest.raises(ValidationError):
        ctx.payslips.generate_single(admin_session, rec.id)

    # Finalize run -> now eligible
    _finalize_run(ctx, admin_session, run.id)
    eligible = ctx.payslips.list_eligible_records(admin_session, year=2027, month=1)
    assert len(eligible) == 1

    # Preview HTML contains net salary in words & company details
    preview = ctx.payslips.preview_html(admin_session, rec.id)
    assert "Reliance Poly Pack" in preview
    assert "Twenty Five Thousand" in preview
    assert "Deepak Joshi" in preview

    # Generate v1 PDF
    ps1 = ctx.payslips.generate_single(admin_session, rec.id)
    assert ps1.version == 1
    assert ps1.is_latest is True
    assert ps1.net_salary_paise == rec.net_salary_paise
    assert ps1.financial_year == "FY2026-27"
    p1_path = Path(ps1.file_path)
    assert p1_path.is_file()
    assert p1_path.read_bytes().startswith(b"%PDF")
    assert f"FY2026-27/2027-01/{emp.emp_code}/" in p1_path.as_posix()

    # Generating payslip MUST NOT auto-mark salary payment as Paid!
    assert ctx.payments.list_payments(admin_session, year=2027, month=1) == []

    # Reopen -> re-finalize -> regenerate v2 keeps v1 history
    ctx.payroll.reopen_run(admin_session, run.id, "Adjustment review")
    ctx.payroll.recalculate_run(admin_session, run.id)
    _finalize_run(ctx, admin_session, run.id)
    rec_v2 = ctx.payroll.list_records(admin_session, run_id=run.id)[0]
    ps2 = ctx.payslips.generate_single(admin_session, rec_v2.id, remarks="Revised payslip")
    assert ps2.version == 2
    assert ps2.is_latest is True

    hist_all = ctx.payslips.list_history(admin_session, employee_id=emp.id)
    assert len(hist_all) == 2
    by_ver = {p.version: p for p in hist_all}
    assert by_ver[1].is_latest is False
    assert by_ver[2].is_latest is True
    assert Path(by_ver[1].file_path).is_file()
    assert Path(by_ver[2].file_path).is_file()

    # Latest-only filter returns only v2
    hist_latest = ctx.payslips.list_history(admin_session, employee_id=emp.id, latest_only=True)
    assert len(hist_latest) == 1 and hist_latest[0].version == 2

    # RBAC checks
    viewer = make_user_session("view_ps", RoleCode.VIEWER)
    mgr = make_user_session("mgr_ps", RoleCode.PAYROLL_MANAGER)
    assert len(ctx.payslips.list_history(viewer, employee_id=emp.id)) == 2
    with pytest.raises(AuthorizationError):
        ctx.payslips.generate_single(viewer, rec_v2.id)
    with pytest.raises(AuthorizationError):
        ctx.payslips.update_settings(
            mgr,
            company_name="Hack", company_address="", company_logo_path="", company_phone="",
            company_email="", payslip_title="T", currency_symbol="₹", signatory_name="",
            signatory_designation="", footer_text="", archive_dir="", paper_size="A4",
            show_employer_contrib=False,
        )


def test_bulk_payslip_generation_500_employees_and_combined_pdf(ctx, admin_session, tmp_path: Path) -> None:
    dept = ctx.masters.create_item(admin_session, MasterKind.DEPARTMENT, name="Plant")
    cat = ctx.masters.list_categories(admin_session)[0]
    cm = _comp_ids(ctx, admin_session)

    for i in range(500):
        e = ctx.employees.register_employee(
            admin_session, full_name=f"Worker {i + 1:03d}", gender="Male",
            date_of_birth="1992-01-01", date_of_joining="2025-01-01",
            department_id=dept.id, designation="Operator", category_id=cat.id,
        )
        ctx.salary.assign_salary_structure(
            admin_session, employee_id=e.id, effective_date="2026-01-01",
            amounts_paise={cm["BASIC"]: 1_500_000, cm["HRA"]: 500_000},
        )

    run = ctx.payroll.generate_payroll_run(admin_session, year=2027, month=2)
    assert run.employee_count == 500
    _finalize_run(ctx, admin_session, run.id)

    recs = ctx.payroll.list_records(admin_session, run_id=run.id)
    assert len(recs) == 500

    out_dir = tmp_path / "bulk_archive"
    combined_pdf = tmp_path / "All_500_Payslips.pdf"
    progress_calls: list[int] = []

    ok_list, fail_list, combined_out = ctx.payslips.generate_bulk(
        admin_session,
        payroll_record_ids=[r.id for r in recs],
        output_dir=out_dir,
        combine_pdf_path=combined_pdf,
        progress_cb=lambda cur, _tot, _lbl: progress_calls.append(cur),
    )

    assert len(ok_list) == 500
    assert fail_list == []
    assert progress_calls[-1] == 500
    assert combined_out is not None and combined_out.is_file() and combined_out.stat().st_size > 50_000
    assert Path(ok_list[0].file_path).is_file()
    assert Path(ok_list[-1].file_path).is_file()
