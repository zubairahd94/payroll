"""Phase 6 Payslip generation, versioning, preview, and document archive service."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Callable

from payroll_pro.config import PAYSLIP_CODE_PREFIX
from payroll_pro.database.connection import DatabaseManager
from payroll_pro.database.repositories_phase2 import EmployeeRepository
from payroll_pro.database.repositories_phase5 import PayrollRepository
from payroll_pro.database.repositories_phase6 import PayslipRepository, PayslipSettingsRepository
from payroll_pro.exceptions import NotFoundError, ValidationError
from payroll_pro.models import (
    Employee,
    PayrollRecord,
    PayrollRun,
    PayslipRecord,
    PayslipSettings,
    SessionContext,
)
from payroll_pro.number_words import indian_financial_year
from payroll_pro.security.permissions import Permission, require_permission
from payroll_pro.services.audit_service import AuditService
from payroll_pro.services.payslip_pdf import render_payslip_pdf, render_payslip_preview_html
from payroll_pro.time_utils import utc_now_iso

_ELIGIBLE_RUN_STATUSES = ("Finalized", "Paid")


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


class PayslipService:
    """Manages payslip branding settings, generation (single/bulk/combined), versioning & archive."""

    def __init__(
        self,
        db: DatabaseManager,
        audit_service: AuditService,
        default_archive_dir: Path,
    ) -> None:
        self._db = db
        self._audit = audit_service
        self._default_archive_dir = Path(default_archive_dir)
        self._settings = PayslipSettingsRepository()
        self._payslips = PayslipRepository()
        self._payroll = PayrollRepository()
        self._employees = EmployeeRepository()

    def _effective_archive_root(self, settings: PayslipSettings, override: Path | str | None = None) -> Path:
        if override:
            root = Path(override)
        elif settings.archive_dir.strip():
            root = Path(settings.archive_dir.strip())
        else:
            root = self._default_archive_dir
        root.mkdir(parents=True, exist_ok=True)
        return root

    # ------------------------------------------------------------------
    # Payslip Configuration
    # ------------------------------------------------------------------
    def get_settings(self, session: SessionContext | None) -> PayslipSettings:
        require_permission(session, Permission.PAYSLIP_VIEW)
        with self._db.connection() as conn:
            return self._settings.get(conn)

    def update_settings(
        self,
        session: SessionContext | None,
        *,
        company_name: str,
        company_address: str,
        company_logo_path: str,
        company_phone: str,
        company_email: str,
        payslip_title: str,
        currency_symbol: str,
        signatory_name: str,
        signatory_designation: str,
        footer_text: str,
        archive_dir: str,
        paper_size: str,
        show_employer_contrib: bool,
    ) -> PayslipSettings:
        actor = require_permission(session, Permission.PAYSLIP_SETTINGS_MANAGE)
        clean_co = company_name.strip()
        if not clean_co:
            raise ValidationError("Company name is required.")
        psize = paper_size.strip().upper()
        if psize not in ("A4", "LETTER"):
            raise ValidationError("Paper size must be A4 or LETTER.")
        logo = company_logo_path.strip()
        if logo and not Path(logo).is_file():
            raise ValidationError(f"Logo file does not exist: {logo}")
        now = utc_now_iso()

        with self._db.transaction() as conn:
            self._settings.update(
                conn,
                company_name=clean_co,
                company_address=company_address.strip(),
                company_logo_path=logo,
                company_phone=company_phone.strip(),
                company_email=company_email.strip(),
                payslip_title=payslip_title.strip() or "Salary Payslip",
                currency_symbol=currency_symbol.strip() or "₹",
                signatory_name=signatory_name.strip(),
                signatory_designation=signatory_designation.strip() or "Authorized Signatory",
                footer_text=footer_text.strip(),
                archive_dir=archive_dir.strip(),
                paper_size=psize,
                show_employer_contrib=bool(show_employer_contrib),
                updated_by=actor.user.id,
                updated_at=now,
            )
            conn.execute(
                """
                INSERT INTO app_settings (key, value, updated_at, updated_by)
                VALUES ('company_name', ?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at, updated_by = excluded.updated_by
                """,
                (clean_co, now, actor.user.id),
            )
            self._audit.log(
                conn,
                action="PAYSLIP_SETTINGS_UPDATED",
                actor_user_id=actor.user.id,
                actor_username=actor.user.username,
                entity_type="payslip_settings",
                entity_id=1,
                details={"company_name": clean_co, "paper_size": psize},
            )
            return self._settings.get(conn)

    # ------------------------------------------------------------------
    # Eligible Payroll Records & Preview
    # ------------------------------------------------------------------
    def list_eligible_records(
        self,
        session: SessionContext | None,
        *,
        year: int | None = None,
        month: int | None = None,
        department_id: int | None = None,
        search: str = "",
    ) -> list[tuple[PayrollRecord, PayrollRun]]:
        """Return ONLY payroll records belonging to Finalized or Paid runs."""
        require_permission(session, Permission.PAYSLIP_VIEW)
        with self._db.connection() as conn:
            runs = {r.id: r for r in self._payroll.list_runs(conn, year=year, month=month)}
            recs = self._payroll.list_records(conn, year=year, month=month, department_id=department_id, search=search.strip())
            out: list[tuple[PayrollRecord, PayrollRun]] = []
            for rec in recs:
                run = runs.get(rec.run_id)
                if run and run.status in _ELIGIBLE_RUN_STATUSES:
                    out.append((rec, run))
            return out

    def preview_html(self, session: SessionContext | None, payroll_record_id: int) -> str:
        require_permission(session, Permission.PAYSLIP_VIEW)
        with self._db.connection() as conn:
            rec = self._payroll.get_record(conn, payroll_record_id)
            if not rec:
                raise NotFoundError("Payroll record not found.")
            run = self._payroll.get_run(conn, rec.run_id)
            if not run:
                raise NotFoundError("Payroll run not found.")
            if run.status not in _ELIGIBLE_RUN_STATUSES:
                raise ValidationError(
                    f"Payslips can only be previewed/generated from Finalized or Paid payroll (current run status: {run.status})."
                )
            settings = self._settings.get(conn)
            emp = self._employees.get_by_id(conn, rec.employee_id)
            next_ver = self._payslips.next_version(conn, rec.employee_id, rec.period_year, rec.period_month)
            return render_payslip_preview_html(
                settings=settings, rec=rec, run=run, employee=emp,
                payslip_code=f"{rec.emp_code}-{rec.period_year}{rec.period_month:02d}",
                version=next_ver,
            )

    # ------------------------------------------------------------------
    # Generation (Single & Bulk + Optional Combined PDF)
    # ------------------------------------------------------------------
    def _archive_path_for(
        self, archive_root: Path, fy: str, year: int, month: int, emp_code: str, version: int
    ) -> Path:
        folder = archive_root / fy / f"{year}-{month:02d}" / emp_code
        folder.mkdir(parents=True, exist_ok=True)
        return folder / f"Payslip_{emp_code}_{year}{month:02d}_v{version}.pdf"

    def generate_single(
        self,
        session: SessionContext | None,
        payroll_record_id: int,
        *,
        output_dir: Path | str | None = None,
        remarks: str = "",
    ) -> PayslipRecord:
        actor = require_permission(session, Permission.PAYSLIP_GENERATE)
        now = utc_now_iso()

        with self._db.transaction() as conn:
            rec = self._payroll.get_record(conn, payroll_record_id)
            if not rec:
                raise NotFoundError("Payroll record not found.")
            run = self._payroll.get_run(conn, rec.run_id)
            if not run:
                raise NotFoundError("Payroll run not found.")
            if run.status not in _ELIGIBLE_RUN_STATUSES:
                raise ValidationError(
                    f"Cannot generate payslip from '{run.status}' payroll ({run.run_code}). "
                    "Finalize and approve payroll first."
                )
            settings = self._settings.get(conn)
            emp = self._employees.get_by_id(conn, rec.employee_id)
            archive_root = self._effective_archive_root(settings, output_dir)
            fy = indian_financial_year(rec.period_year, rec.period_month)
            ver = self._payslips.next_version(conn, rec.employee_id, rec.period_year, rec.period_month)
            ps_code = self._payslips.allocate_code(conn, PAYSLIP_CODE_PREFIX)
            pdf_path = self._archive_path_for(archive_root, fy, rec.period_year, rec.period_month, rec.emp_code, ver)

            render_payslip_pdf(
                pdf_path, settings=settings, entries=[(rec, run, emp, ps_code, ver)]
            )
            digest = _sha256_file(pdf_path)
            ps_id = self._payslips.create(
                conn,
                payslip_code=ps_code,
                payroll_record_id=rec.id,
                run_id=run.id,
                employee_id=rec.employee_id,
                emp_code=rec.emp_code,
                period_year=rec.period_year,
                period_month=rec.period_month,
                financial_year=fy,
                version=ver,
                gross_earnings_paise=rec.gross_earnings_paise,
                total_deductions_paise=rec.total_deductions_paise,
                net_salary_paise=rec.net_salary_paise,
                file_path=str(pdf_path.resolve()),
                sha256=digest,
                generated_by=actor.user.id,
                now=now,
                remarks=remarks.strip(),
            )
            self._audit.log(
                conn,
                action="PAYSLIP_GENERATED",
                actor_user_id=actor.user.id,
                actor_username=actor.user.username,
                entity_type="payslip",
                entity_id=ps_code,
                details={"emp_code": rec.emp_code, "period": f"{rec.period_year}-{rec.period_month:02d}", "version": ver},
            )
            created = self._payslips.get_by_id(conn, ps_id)
            assert created is not None
            return created

    def generate_bulk(
        self,
        session: SessionContext | None,
        *,
        payroll_record_ids: list[int],
        output_dir: Path | str | None = None,
        combine_pdf_path: Path | str | None = None,
        progress_cb: Callable[[int, int, str], None] | None = None,
    ) -> tuple[list[PayslipRecord], list[tuple[int, str]], Path | None]:
        """Generate individual payslips (+ optional combined PDF) for finalized payroll records.

        Returns (succeeded_records, failed_items[(record_id, error)], combined_pdf_path).
        """
        actor = require_permission(session, Permission.PAYSLIP_GENERATE)
        if not payroll_record_ids:
            raise ValidationError("Select at least one finalized payroll record.")

        succeeded: list[PayslipRecord] = []
        failed: list[tuple[int, str]] = []
        combined_entries: list[tuple[PayrollRecord, PayrollRun, Employee | None, str, int]] = []
        total = len(payroll_record_ids)

        with self._db.connection() as conn:
            settings = self._settings.get(conn)
            archive_root = self._effective_archive_root(settings, output_dir)

        for idx, rec_id in enumerate(payroll_record_ids, start=1):
            try:
                now = utc_now_iso()
                with self._db.transaction() as conn:
                    rec = self._payroll.get_record(conn, rec_id)
                    if not rec:
                        raise NotFoundError(f"Payroll record {rec_id} not found.")
                    run = self._payroll.get_run(conn, rec.run_id)
                    if not run or run.status not in _ELIGIBLE_RUN_STATUSES:
                        raise ValidationError(f"Run status '{run.status if run else 'Missing'}' is not Finalized/Paid.")
                    emp = self._employees.get_by_id(conn, rec.employee_id)
                    fy = indian_financial_year(rec.period_year, rec.period_month)
                    ver = self._payslips.next_version(conn, rec.employee_id, rec.period_year, rec.period_month)
                    ps_code = self._payslips.allocate_code(conn, PAYSLIP_CODE_PREFIX)
                    pdf_path = self._archive_path_for(archive_root, fy, rec.period_year, rec.period_month, rec.emp_code, ver)
                    render_payslip_pdf(pdf_path, settings=settings, entries=[(rec, run, emp, ps_code, ver)])
                    digest = _sha256_file(pdf_path)
                    ps_id = self._payslips.create(
                        conn,
                        payslip_code=ps_code, payroll_record_id=rec.id, run_id=run.id,
                        employee_id=rec.employee_id, emp_code=rec.emp_code,
                        period_year=rec.period_year, period_month=rec.period_month,
                        financial_year=fy, version=ver,
                        gross_earnings_paise=rec.gross_earnings_paise,
                        total_deductions_paise=rec.total_deductions_paise,
                        net_salary_paise=rec.net_salary_paise,
                        file_path=str(pdf_path.resolve()), sha256=digest,
                        generated_by=actor.user.id, now=now, remarks="Bulk generation",
                    )
                    ps = self._payslips.get_by_id(conn, ps_id)
                    assert ps is not None
                    succeeded.append(ps)
                    combined_entries.append((rec, run, emp, ps_code, ver))
                    if progress_cb:
                        progress_cb(idx, total, rec.emp_code)
            except Exception as exc:
                failed.append((rec_id, str(exc)))
                if progress_cb:
                    progress_cb(idx, total, f"FAILED #{rec_id}")

        combined_out: Path | None = None
        if combine_pdf_path and combined_entries:
            combined_out = render_payslip_pdf(Path(combine_pdf_path), settings=settings, entries=combined_entries)

        self._audit.log_standalone(
            action="PAYSLIP_BULK_GENERATED",
            actor_user_id=actor.user.id,
            actor_username=actor.user.username,
            entity_type="payslip_bulk",
            entity_id=f"{len(succeeded)}/{total}",
            details={"succeeded": len(succeeded), "failed": len(failed), "combined": str(combined_out) if combined_out else ""},
        )
        return succeeded, failed, combined_out

    def list_history(
        self,
        session: SessionContext | None,
        *,
        year: int | None = None,
        month: int | None = None,
        financial_year: str = "",
        department_id: int | None = None,
        employee_id: int | None = None,
        latest_only: bool = False,
        search: str = "",
    ) -> list[PayslipRecord]:
        require_permission(session, Permission.PAYSLIP_VIEW)
        with self._db.connection() as conn:
            return self._payslips.list_history(
                conn,
                year=year, month=month, financial_year=financial_year.strip(),
                department_id=department_id, employee_id=employee_id,
                latest_only=latest_only, search=search.strip(),
            )
