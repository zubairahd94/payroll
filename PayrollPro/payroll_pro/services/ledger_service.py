"""Employee Financial Ledger service compiling salary, revisions, advances, and recoveries."""

from __future__ import annotations

from payroll_pro.database.connection import DatabaseManager
from payroll_pro.database.repositories_phase2 import EmployeeRepository
from payroll_pro.database.repositories_phase3 import (
    AdvanceRecoveryRepository,
    AdvanceRepository,
    SalaryRevisionRepository,
    SalaryStructureRepository,
)
from payroll_pro.exceptions import NotFoundError
from payroll_pro.models import EmployeeFinancialLedger, LedgerTransaction, SessionContext
from payroll_pro.money import format_inr
from payroll_pro.security.permissions import Permission, require_permission


class LedgerService:
    """Builds a chronological financial statement for a single employee."""

    def __init__(
        self,
        db: DatabaseManager,
        employee_repo: EmployeeRepository | None = None,
        structure_repo: SalaryStructureRepository | None = None,
        revision_repo: SalaryRevisionRepository | None = None,
        advance_repo: AdvanceRepository | None = None,
        recovery_repo: AdvanceRecoveryRepository | None = None,
    ) -> None:
        self._db = db
        self._employees = employee_repo or EmployeeRepository()
        self._structures = structure_repo or SalaryStructureRepository()
        self._revisions = revision_repo or SalaryRevisionRepository()
        self._advances = advance_repo or AdvanceRepository()
        self._recoveries = recovery_repo or AdvanceRecoveryRepository()

    def get_employee_ledger(
        self, session: SessionContext | None, employee_id: int
    ) -> EmployeeFinancialLedger:
        require_permission(session, Permission.SALARY_VIEW)
        with self._db.connection() as conn:
            emp = self._employees.get_by_id(conn, employee_id)
            if emp is None:
                raise NotFoundError("Employee was not found.")
            current_salary = self._structures.get_current_for_employee(conn, employee_id)
            salary_history = self._structures.list_history_for_employee(conn, employee_id)
            revisions = self._revisions.list_revisions(conn, employee_id=employee_id)
            advances = self._advances.list_advances(conn, employee_id=employee_id)
            recoveries = self._recoveries.list_recoveries(conn, employee_id=employee_id)
            total_paid, total_rec, outstanding = self._advances.employee_totals(conn, employee_id)

        # Build chronological transaction list with running advance balance
        events: list[tuple[str, int, str, str, str, int, int]] = []
        # (date, sort_order, tx_type, reference, description, debit_paise, credit_paise)
        for s in salary_history:
            events.append(
                (
                    s.effective_date,
                    1,
                    f"SALARY ({s.source_type})",
                    s.structure_code,
                    f"Gross {format_inr(s.gross_paise)} | Deductions {format_inr(s.total_deductions_paise)} | Net {format_inr(s.net_paise)}",
                    0,
                    0,
                )
            )
        for r in revisions:
            sign = "+" if r.increment_amount_paise >= 0 else ""
            events.append(
                (
                    r.effective_date,
                    2,
                    f"REVISION ({r.status})",
                    r.revision_code,
                    f"{format_inr(r.previous_gross_paise)} → {format_inr(r.revised_gross_paise)} ({sign}{r.increment_percent}%) — {r.reason}",
                    0,
                    0,
                )
            )
        for adv in advances:
            if adv.status in ("Paid", "Partially Recovered", "Fully Recovered"):
                paid_date = (adv.paid_at or adv.advance_date)[:10]
                ref = adv.paid_reference or adv.reference_number or adv.advance_number
                events.append(
                    (
                        paid_date,
                        3,
                        "ADVANCE PAID",
                        adv.advance_number,
                        f"{adv.payment_mode_name} | Ref: {ref} | {adv.reason}",
                        adv.amount_paise,
                        0,
                    )
                )
            else:
                events.append(
                    (
                        adv.advance_date,
                        3,
                        f"ADVANCE ({adv.status.upper()})",
                        adv.advance_number,
                        f"Amount {format_inr(adv.amount_paise)} (not disbursed) | {adv.reason}",
                        0,
                        0,
                    )
                )
        for rec in recoveries:
            alloc_str = ", ".join(f"{a.advance_number}: {format_inr(a.amount_paise)}" for a in rec.allocations)
            desc = f"Ref: {rec.recovery_reference or '—'}"
            if alloc_str:
                desc += f" | Allocated: {alloc_str}"
            if rec.remarks:
                desc += f" | {rec.remarks}"
            events.append(
                (
                    rec.recovery_date,
                    4,
                    "ADVANCE RECOVERY",
                    rec.recovery_number,
                    desc,
                    0,
                    rec.amount_paise,
                )
            )

        events.sort(key=lambda item: (item[0], item[1], item[3]))
        running = 0
        transactions: list[LedgerTransaction] = []
        for dt, _ord, tx_type, ref, desc, debit, credit in events:
            running += debit - credit
            transactions.append(
                LedgerTransaction(
                    date=dt,
                    tx_type=tx_type,
                    reference=ref,
                    description=desc,
                    debit_paise=debit,
                    credit_paise=credit,
                    running_balance_paise=running,
                )
            )

        return EmployeeFinancialLedger(
            employee=emp,
            current_salary=current_salary,
            salary_history=salary_history,
            revisions=revisions,
            advances=advances,
            recoveries=recoveries,
            total_paid_advances_paise=total_paid,
            total_recovered_paise=total_rec,
            outstanding_balance_paise=outstanding,
            transactions=transactions,
        )
