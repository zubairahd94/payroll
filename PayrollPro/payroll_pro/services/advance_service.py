"""Business service for Employee Advances and immutable partial/full Advance Recoveries."""

from __future__ import annotations

import sqlite3
from datetime import date

from payroll_pro.config import ADVANCE_CODE_PREFIX, RECOVERY_CODE_PREFIX
from payroll_pro.database.connection import DatabaseManager
from payroll_pro.database.repositories_phase2 import EmployeeRepository, PaymentModeRepository
from payroll_pro.database.repositories_phase3 import AdvanceRecoveryRepository, AdvanceRepository
from payroll_pro.exceptions import ConflictError, NotFoundError, ValidationError
from payroll_pro.models import AdvanceRecovery, EmployeeAdvance, SessionContext
from payroll_pro.money import format_inr, to_paise
from payroll_pro.security.permissions import Permission, require_permission
from payroll_pro.services.audit_service import AuditService
from payroll_pro.time_utils import utc_now_iso


def _parse_date(raw: str, label: str) -> str:
    text = raw.strip()
    try:
        return date.fromisoformat(text).isoformat()
    except ValueError as exc:
        raise ValidationError(f"{label} must be a valid date (YYYY-MM-DD).") from exc


class AdvanceService:
    """Manages advance lifecycle (Pending -> Approved/Rejected -> Paid -> Partially/Fully Recovered)."""

    def __init__(
        self,
        db: DatabaseManager,
        audit_service: AuditService,
        employee_repo: EmployeeRepository | None = None,
        payment_mode_repo: PaymentModeRepository | None = None,
        advance_repo: AdvanceRepository | None = None,
        recovery_repo: AdvanceRecoveryRepository | None = None,
    ) -> None:
        self._db = db
        self._audit = audit_service
        self._employees = employee_repo or EmployeeRepository()
        self._modes = payment_mode_repo or PaymentModeRepository()
        self._advances = advance_repo or AdvanceRepository()
        self._recoveries = recovery_repo or AdvanceRecoveryRepository()

    def list_advances(
        self,
        session: SessionContext | None,
        *,
        employee_id: int | None = None,
        department_id: int | None = None,
        status: str = "",
        search: str = "",
    ) -> list[EmployeeAdvance]:
        require_permission(session, Permission.ADVANCES_VIEW)
        with self._db.connection() as conn:
            return self._advances.list_advances(
                conn,
                employee_id=employee_id,
                department_id=department_id,
                status=status,
                search=search.strip(),
            )

    def get_employee_balance(
        self, session: SessionContext | None, employee_id: int
    ) -> tuple[int, int, int]:
        """Return (total_paid_paise, total_recovered_paise, outstanding_paise)."""
        require_permission(session, Permission.ADVANCES_VIEW)
        with self._db.connection() as conn:
            return self._advances.employee_totals(conn, employee_id)

    def list_recoverable_advances(
        self, session: SessionContext | None, employee_id: int
    ) -> list[EmployeeAdvance]:
        require_permission(session, Permission.ADVANCES_VIEW)
        with self._db.connection() as conn:
            return self._advances.list_recoverable_for_employee(conn, employee_id)

    def list_recoveries(
        self,
        session: SessionContext | None,
        *,
        employee_id: int | None = None,
        department_id: int | None = None,
        search: str = "",
    ) -> list[AdvanceRecovery]:
        require_permission(session, Permission.ADVANCES_VIEW)
        with self._db.connection() as conn:
            return self._recoveries.list_recoveries(
                conn,
                employee_id=employee_id,
                department_id=department_id,
                search=search.strip(),
            )

    def request_advance(
        self,
        session: SessionContext | None,
        *,
        employee_id: int,
        advance_date: str,
        amount_rupees: str | int | float,
        reason: str,
        payment_mode_id: int,
        reference_number: str = "",
        remarks: str = "",
    ) -> EmployeeAdvance:
        actor = require_permission(session, Permission.ADVANCES_MANAGE)
        adv_date = _parse_date(advance_date, "Advance Date")
        amount_paise = to_paise(amount_rupees, field_label="Advance Amount", allow_zero=False)
        clean_reason = reason.strip()
        if len(clean_reason) < 3 or len(clean_reason) > 250:
            raise ValidationError("Advance reason must be between 3 and 250 characters.")
        clean_ref = reference_number.strip()
        if len(clean_ref) > 80:
            raise ValidationError("Reference number must be 80 characters or fewer.")
        clean_remarks = remarks.strip()
        if len(clean_remarks) > 300:
            raise ValidationError("Remarks must be 300 characters or fewer.")
        now = utc_now_iso()

        with self._db.transaction() as conn:
            emp = self._employees.get_by_id(conn, employee_id)
            if emp is None:
                raise NotFoundError("Employee was not found.")
            if not emp.is_active:
                raise ValidationError(
                    f"Cannot create advance for inactive employee {emp.emp_code}."
                )
            mode = self._modes.get_by_id(conn, payment_mode_id)
            if mode is None or not mode.is_active:
                raise ValidationError("Select an active payment mode.")
            if clean_ref and self._advances.find_by_reference(conn, clean_ref) is not None:
                raise ConflictError(f"Reference number '{clean_ref}' is already used by another advance.")

            adv_num = self._advances.allocate_code(conn, ADVANCE_CODE_PREFIX)
            adv_id = self._advances.create(
                conn,
                advance_number=adv_num,
                employee_id=emp.id,
                advance_date=adv_date,
                amount_paise=amount_paise,
                reason=clean_reason,
                payment_mode_id=mode.id,
                reference_number=clean_ref,
                remarks=clean_remarks,
                requested_by=actor.user.id,
                now=now,
            )
            created = self._advances.get_by_id(conn, adv_id)
            assert created is not None
            self._audit.log(
                conn,
                action="ADVANCE_REQUESTED",
                actor_user_id=actor.user.id,
                actor_username=actor.user.username,
                entity_type="advance",
                entity_id=created.advance_number,
                status="SUCCESS",
                details={
                    "emp_code": emp.emp_code,
                    "amount": format_inr(amount_paise),
                    "payment_mode": mode.name,
                    "reference": clean_ref,
                },
            )
            return created

    def approve_advance(
        self,
        session: SessionContext | None,
        advance_id: int,
        decision_remarks: str = "",
    ) -> EmployeeAdvance:
        actor = require_permission(session, Permission.ADVANCES_MANAGE)
        now = utc_now_iso()
        with self._db.transaction() as conn:
            adv = self._advances.get_by_id(conn, advance_id)
            if adv is None:
                raise NotFoundError("Advance record was not found.")
            if adv.status != "Pending":
                raise ValidationError(
                    f"Only Pending advances can be approved (current status: {adv.status})."
                )
            self._advances.set_approval(
                conn,
                adv_id=adv.id,
                status="Approved",
                approved_by=actor.user.id,
                decision_remarks=decision_remarks.strip(),
                now=now,
            )
            updated = self._advances.get_by_id(conn, adv.id)
            assert updated is not None
            self._audit.log(
                conn,
                action="ADVANCE_APPROVED",
                actor_user_id=actor.user.id,
                actor_username=actor.user.username,
                entity_type="advance",
                entity_id=updated.advance_number,
                status="SUCCESS",
                details={"emp_code": updated.emp_code, "amount": format_inr(updated.amount_paise)},
            )
            return updated

    def reject_advance(
        self,
        session: SessionContext | None,
        advance_id: int,
        decision_remarks: str = "",
    ) -> EmployeeAdvance:
        actor = require_permission(session, Permission.ADVANCES_MANAGE)
        now = utc_now_iso()
        with self._db.transaction() as conn:
            adv = self._advances.get_by_id(conn, advance_id)
            if adv is None:
                raise NotFoundError("Advance record was not found.")
            if adv.status != "Pending":
                raise ValidationError(
                    f"Only Pending advances can be rejected (current status: {adv.status})."
                )
            self._advances.set_approval(
                conn,
                adv_id=adv.id,
                status="Rejected",
                approved_by=actor.user.id,
                decision_remarks=decision_remarks.strip(),
                now=now,
            )
            updated = self._advances.get_by_id(conn, adv.id)
            assert updated is not None
            self._audit.log(
                conn,
                action="ADVANCE_REJECTED",
                actor_user_id=actor.user.id,
                actor_username=actor.user.username,
                entity_type="advance",
                entity_id=updated.advance_number,
                status="SUCCESS",
                details={"emp_code": updated.emp_code, "decision_remarks": decision_remarks.strip()},
            )
            return updated

    def mark_advance_paid(
        self,
        session: SessionContext | None,
        advance_id: int,
        paid_reference: str = "",
    ) -> EmployeeAdvance:
        """Mark an Approved advance as Paid (strictly blocks Pending/Rejected/already Paid)."""
        actor = require_permission(session, Permission.ADVANCES_MANAGE)
        clean_ref = paid_reference.strip()
        if len(clean_ref) > 80:
            raise ValidationError("Payment reference must be 80 characters or fewer.")
        now = utc_now_iso()

        with self._db.transaction() as conn:
            adv = self._advances.get_by_id(conn, advance_id)
            if adv is None:
                raise NotFoundError("Advance record was not found.")
            if adv.status != "Approved":
                raise ValidationError(
                    f"Only Approved advances can be marked as Paid (current status: {adv.status})."
                )
            if clean_ref:
                dup = self._advances.find_by_reference(conn, clean_ref)
                if dup is not None and dup.id != adv.id:
                    raise ConflictError(f"Payment reference '{clean_ref}' is already used.")
            self._advances.mark_paid(
                conn,
                adv_id=adv.id,
                paid_by=actor.user.id,
                paid_reference=clean_ref,
                now=now,
            )
            updated = self._advances.get_by_id(conn, adv.id)
            assert updated is not None
            self._audit.log(
                conn,
                action="ADVANCE_PAID",
                actor_user_id=actor.user.id,
                actor_username=actor.user.username,
                entity_type="advance",
                entity_id=updated.advance_number,
                status="SUCCESS",
                details={
                    "emp_code": updated.emp_code,
                    "amount": format_inr(updated.amount_paise),
                    "paid_reference": clean_ref,
                },
            )
            return updated

    def record_recovery(
        self,
        session: SessionContext | None,
        *,
        employee_id: int,
        recovery_date: str,
        amount_rupees: str | int | float,
        recovery_reference: str = "",
        remarks: str = "",
        target_advance_id: int | None = None,
    ) -> AdvanceRecovery:
        """Record a partial or full advance recovery atomically without deleting history."""
        actor = require_permission(session, Permission.ADVANCES_MANAGE)
        rec_date = _parse_date(recovery_date, "Recovery Date")
        amount_paise = to_paise(amount_rupees, field_label="Recovery Amount", allow_zero=False)
        clean_ref = recovery_reference.strip()
        if len(clean_ref) > 80:
            raise ValidationError("Recovery reference must be 80 characters or fewer.")
        clean_remarks = remarks.strip()
        if len(clean_remarks) > 300:
            raise ValidationError("Remarks must be 300 characters or fewer.")
        now = utc_now_iso()

        try:
            with self._db.transaction() as conn:
                emp = self._employees.get_by_id(conn, employee_id)
                if emp is None:
                    raise NotFoundError("Employee was not found.")

                if self._recoveries.exists_duplicate(
                    conn,
                    employee_id=emp.id,
                    recovery_date=rec_date,
                    amount_paise=amount_paise,
                    recovery_reference=clean_ref,
                    remarks=clean_remarks,
                ):
                    raise ConflictError(
                        "Duplicate recovery entry detected. Provide a unique recovery reference or verify existing history."
                    )

                _total_paid, _total_rec, outstanding = self._advances.employee_totals(conn, emp.id)
                if outstanding <= 0:
                    raise ValidationError(
                        f"Employee {emp.emp_code} has no outstanding Paid advance balance to recover. "
                        "Pending, Approved, and Rejected advances cannot be recovered."
                    )
                if amount_paise > outstanding:
                    raise ValidationError(
                        f"Recovery amount ({format_inr(amount_paise)}) exceeds outstanding advance balance "
                        f"({format_inr(outstanding)})."
                    )

                allocations: list[tuple[int, int]] = []
                if target_advance_id is not None:
                    target = self._advances.get_by_id(conn, target_advance_id)
                    if target is None or target.employee_id != emp.id:
                        raise ValidationError("Selected advance was not found for this employee.")
                    if target.status not in ("Paid", "Partially Recovered"):
                        raise ValidationError(
                            f"Advance {target.advance_number} has status '{target.status}' and cannot be recovered."
                        )
                    if amount_paise > target.outstanding_paise:
                        raise ValidationError(
                            f"Recovery amount ({format_inr(amount_paise)}) exceeds remaining balance on "
                            f"{target.advance_number} ({format_inr(target.outstanding_paise)})."
                        )
                    new_rec = target.recovered_paise + amount_paise
                    new_status = "Fully Recovered" if new_rec >= target.amount_paise else "Partially Recovered"
                    self._advances.apply_recovery(
                        conn, adv_id=target.id, new_recovered_paise=new_rec, new_status=new_status, now=now
                    )
                    allocations.append((target.id, amount_paise))
                else:
                    # FIFO allocation across eligible Paid / Partially Recovered advances
                    remaining = amount_paise
                    recoverable = self._advances.list_recoverable_for_employee(conn, emp.id)
                    for adv in recoverable:
                        if remaining <= 0:
                            break
                        avail = adv.amount_paise - adv.recovered_paise
                        take = min(avail, remaining)
                        new_rec = adv.recovered_paise + take
                        new_status = "Fully Recovered" if new_rec >= adv.amount_paise else "Partially Recovered"
                        self._advances.apply_recovery(
                            conn, adv_id=adv.id, new_recovered_paise=new_rec, new_status=new_status, now=now
                        )
                        allocations.append((adv.id, take))
                        remaining -= take
                    if remaining != 0:
                        raise ValidationError("Could not allocate full recovery amount against paid advances.")

                rec_code = self._recoveries.allocate_code(conn, RECOVERY_CODE_PREFIX)
                rec_id = self._recoveries.create(
                    conn,
                    recovery_number=rec_code,
                    employee_id=emp.id,
                    recovery_date=rec_date,
                    amount_paise=amount_paise,
                    recovery_reference=clean_ref,
                    remarks=clean_remarks,
                    recorded_by=actor.user.id,
                    now=now,
                    allocations=allocations,
                )
                created = self._recoveries.get_by_id(conn, rec_id)
                assert created is not None
                self._audit.log(
                    conn,
                    action="ADVANCE_RECOVERED",
                    actor_user_id=actor.user.id,
                    actor_username=actor.user.username,
                    entity_type="advance_recovery",
                    entity_id=created.recovery_number,
                    status="SUCCESS",
                    details={
                        "emp_code": emp.emp_code,
                        "amount": format_inr(amount_paise),
                        "reference": clean_ref,
                        "allocations": [
                            {"advance_number": a.advance_number, "amount_paise": a.amount_paise}
                            for a in created.allocations
                        ],
                    },
                )
                return created
        except sqlite3.IntegrityError as exc:
            raise ConflictError(f"Duplicate recovery entry: {exc}") from exc
