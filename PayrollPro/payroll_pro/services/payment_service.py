"""Phase 6 Salary Payment Register service (Pending, Paid, Failed, Cancelled)."""

from __future__ import annotations

from datetime import date
import sqlite3

from payroll_pro.database.connection import DatabaseManager
from payroll_pro.database.repositories_phase2 import PaymentModeRepository
from payroll_pro.database.repositories_phase5 import PayrollRepository, PayrollSettingsRepository
from payroll_pro.database.repositories_phase6 import SalaryPaymentRepository
from payroll_pro.exceptions import ConflictError, NotFoundError, ValidationError
from payroll_pro.models import SalaryPaymentRecord, SessionContext
from payroll_pro.security.permissions import Permission, require_permission
from payroll_pro.services.audit_service import AuditService
from payroll_pro.time_utils import utc_now_iso

PAYMENT_STATUSES: tuple[str, ...] = ("Pending", "Paid", "Failed", "Cancelled")


class PaymentService:
    """Tracks salary payment records independently of payslip generation (never initiates bank transfers)."""

    def __init__(self, db: DatabaseManager, audit_service: AuditService) -> None:
        self._db = db
        self._audit = audit_service
        self._payments = SalaryPaymentRepository()
        self._payroll = PayrollRepository()
        self._payroll_settings = PayrollSettingsRepository()
        self._modes = PaymentModeRepository()

    def sync_from_finalized_payroll(
        self, session: SessionContext | None, *, year: int | None = None, month: int | None = None
    ) -> int:
        """Create missing 'Pending' payment entries for Finalized/Paid payroll records (does NOT mark Paid)."""
        actor = require_permission(session, Permission.PAYMENTS_MANAGE)
        now = utc_now_iso()
        created = 0
        with self._db.transaction() as conn:
            default_mode_id = self._payroll_settings.get(conn).default_payment_mode_id
            runs = {r.id: r for r in self._payroll.list_runs(conn, year=year, month=month)}
            recs = self._payroll.list_records(conn, year=year, month=month)
            for rec in recs:
                run = runs.get(rec.run_id)
                if not run or run.status not in ("Finalized", "Paid"):
                    continue
                if self._payments.get_by_record(conn, rec.id) is not None:
                    continue
                self._payments.upsert_for_record(
                    conn,
                    payroll_record_id=rec.id,
                    employee_id=rec.employee_id,
                    period_year=rec.period_year,
                    period_month=rec.period_month,
                    net_salary_paise=rec.net_salary_paise,
                    payment_mode_id=rec.payment_mode_id or run.payment_mode_id or default_mode_id,
                    payment_date=rec.payment_date or run.payment_date,
                    transaction_reference="",
                    status="Pending",
                    remarks="",
                    updated_by=actor.user.id,
                    now=now,
                )
                created += 1
            if created:
                self._audit.log(
                    conn,
                    action="SALARY_PAYMENTS_SYNCED",
                    actor_user_id=actor.user.id,
                    actor_username=actor.user.username,
                    entity_type="salary_payment",
                    entity_id=f"batch:{created}",
                    details={"created_pending": created},
                )
        return created

    def update_payment(
        self,
        session: SessionContext | None,
        payment_id: int,
        *,
        status: str,
        payment_mode_id: int | None,
        payment_date: str | None,
        transaction_reference: str,
        remarks: str = "",
    ) -> SalaryPaymentRecord:
        actor = require_permission(session, Permission.PAYMENTS_MANAGE)
        if status not in PAYMENT_STATUSES:
            raise ValidationError(f"Payment status must be one of: {', '.join(PAYMENT_STATUSES)}.")
        clean_ref = transaction_reference.strip()
        p_date: str | None = None
        if payment_date and payment_date.strip():
            try:
                p_date = date.fromisoformat(payment_date.strip()).isoformat()
            except ValueError as exc:
                raise ValidationError("Payment date must be a valid YYYY-MM-DD date.") from exc
        if status == "Paid" and not p_date:
            raise ValidationError("Payment date is required when marking salary as Paid.")
        now = utc_now_iso()

        try:
            with self._db.transaction() as conn:
                existing = self._payments.get_by_id(conn, payment_id)
                if not existing:
                    raise NotFoundError("Payment record not found.")
                if payment_mode_id is not None:
                    pm = self._modes.get_by_id(conn, payment_mode_id)
                    if not pm or not pm.is_active:
                        raise ValidationError("Select an active payment mode.")
                self._payments.upsert_for_record(
                    conn,
                    payroll_record_id=existing.payroll_record_id,
                    employee_id=existing.employee_id,
                    period_year=existing.period_year,
                    period_month=existing.period_month,
                    net_salary_paise=existing.net_salary_paise,
                    payment_mode_id=payment_mode_id,
                    payment_date=p_date,
                    transaction_reference=clean_ref,
                    status=status,
                    remarks=remarks.strip(),
                    updated_by=actor.user.id,
                    now=now,
                )
                self._audit.log(
                    conn,
                    action="SALARY_PAYMENT_UPDATED",
                    actor_user_id=actor.user.id,
                    actor_username=actor.user.username,
                    entity_type="salary_payment",
                    entity_id=f"{existing.emp_code}:{existing.period_year}-{existing.period_month:02d}",
                    details={"status": status, "payment_date": p_date, "reference": clean_ref},
                )
                updated = self._payments.get_by_id(conn, payment_id)
                assert updated is not None
                return updated
        except sqlite3.IntegrityError as exc:
            raise ConflictError(f"Duplicate transaction reference '{clean_ref}'.") from exc

    def bulk_update_status(
        self,
        session: SessionContext | None,
        payment_ids: list[int],
        *,
        status: str,
        payment_mode_id: int | None = None,
        payment_date: str | None = None,
        reference_prefix: str = "",
        remarks: str = "",
    ) -> int:
        actor = require_permission(session, Permission.PAYMENTS_MANAGE)
        if status not in PAYMENT_STATUSES:
            raise ValidationError(f"Payment status must be one of: {', '.join(PAYMENT_STATUSES)}.")
        p_date: str | None = None
        if payment_date and payment_date.strip():
            try:
                p_date = date.fromisoformat(payment_date.strip()).isoformat()
            except ValueError as exc:
                raise ValidationError("Payment date must be a valid YYYY-MM-DD date.") from exc
        if status == "Paid" and not p_date:
            raise ValidationError("Payment date is required when marking salary as Paid.")
        now = utc_now_iso()
        count = 0

        try:
            with self._db.transaction() as conn:
                for idx, pid in enumerate(payment_ids, start=1):
                    rec = self._payments.get_by_id(conn, pid)
                    if not rec:
                        continue
                    ref = f"{reference_prefix.strip()}-{idx:03d}" if reference_prefix.strip() else rec.transaction_reference
                    self._payments.upsert_for_record(
                        conn,
                        payroll_record_id=rec.payroll_record_id,
                        employee_id=rec.employee_id,
                        period_year=rec.period_year,
                        period_month=rec.period_month,
                        net_salary_paise=rec.net_salary_paise,
                        payment_mode_id=payment_mode_id if payment_mode_id is not None else rec.payment_mode_id,
                        payment_date=p_date or rec.payment_date,
                        transaction_reference=ref,
                        status=status,
                        remarks=remarks.strip() or rec.remarks,
                        updated_by=actor.user.id,
                        now=now,
                    )
                    count += 1
                self._audit.log(
                    conn,
                    action="SALARY_PAYMENT_BULK_UPDATED",
                    actor_user_id=actor.user.id,
                    actor_username=actor.user.username,
                    entity_type="salary_payment",
                    entity_id=f"bulk:{count}",
                    details={"count": count, "status": status},
                )
            return count
        except sqlite3.IntegrityError as exc:
            raise ConflictError("Duplicate transaction reference detected during bulk update.") from exc

    def list_payments(
        self,
        session: SessionContext | None,
        *,
        year: int | None = None,
        month: int | None = None,
        department_id: int | None = None,
        employee_id: int | None = None,
        status: str = "",
        payment_mode_name: str = "",
        search: str = "",
    ) -> list[SalaryPaymentRecord]:
        require_permission(session, Permission.PAYSLIP_VIEW)
        with self._db.connection() as conn:
            return self._payments.list_payments(
                conn,
                year=year, month=month, department_id=department_id,
                employee_id=employee_id, status=status.strip(),
                payment_mode_name=payment_mode_name.strip(), search=search.strip(),
            )
