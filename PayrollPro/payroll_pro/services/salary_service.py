"""Business service for configurable salary components, statutory rules, structures, and revisions."""

from __future__ import annotations

import re
import sqlite3
from datetime import date

from payroll_pro.config import REVISION_CODE_PREFIX, SALARY_CODE_PREFIX
from payroll_pro.database.connection import DatabaseManager
from payroll_pro.database.repositories_phase2 import EmployeeRepository
from payroll_pro.database.repositories_phase3 import (
    SalaryComponentRepository,
    SalaryRevisionRepository,
    SalaryStructureRepository,
    StatutoryRuleRepository,
)
from payroll_pro.exceptions import ConflictError, NotFoundError, ValidationError
from payroll_pro.models import (
    SalaryComponent,
    SalaryRevision,
    SalaryStructure,
    SalaryStructureItem,
    SessionContext,
    StatutoryRule,
)
from payroll_pro.money import (
    apply_percent_to_paise,
    calc_percentage_str,
    format_inr,
    parse_decimal_string,
    to_paise,
)
from payroll_pro.security.permissions import Permission, require_permission
from payroll_pro.services.audit_service import AuditService
from payroll_pro.time_utils import utc_now_iso

_CODE_RE = re.compile(r"^[A-Z][A-Z0-9_]{1,23}$")
VALID_COMPONENT_TYPES = ("EARNING", "DEDUCTION")
VALID_BASES = ("BASIC", "GROSS", "FIXED")


def _parse_date(raw: str, label: str) -> str:
    text = raw.strip()
    try:
        return date.fromisoformat(text).isoformat()
    except ValueError as exc:
        raise ValidationError(f"{label} must be a valid date (YYYY-MM-DD).") from exc


def _compute_totals(items: list[SalaryStructureItem] | tuple[SalaryStructureItem, ...]) -> tuple[int, int, int]:
    gross = sum(i.amount_paise for i in items if i.component_type == "EARNING")
    deductions = sum(i.amount_paise for i in items if i.component_type == "DEDUCTION")
    return gross, deductions, gross - deductions


class SalaryService:
    """Manages configurable compensation components, statutory rules, salary structures, and revisions."""

    def __init__(
        self,
        db: DatabaseManager,
        audit_service: AuditService,
        employee_repo: EmployeeRepository | None = None,
        component_repo: SalaryComponentRepository | None = None,
        rule_repo: StatutoryRuleRepository | None = None,
        structure_repo: SalaryStructureRepository | None = None,
        revision_repo: SalaryRevisionRepository | None = None,
    ) -> None:
        self._db = db
        self._audit = audit_service
        self._employees = employee_repo or EmployeeRepository()
        self._components = component_repo or SalaryComponentRepository()
        self._rules = rule_repo or StatutoryRuleRepository()
        self._structures = structure_repo or SalaryStructureRepository()
        self._revisions = revision_repo or SalaryRevisionRepository()

    # ------------------------------------------------------------------
    # Configurable Salary Components
    # ------------------------------------------------------------------
    def list_components(
        self,
        session: SessionContext | None,
        *,
        component_type: str | None = None,
        active_only: bool | None = None,
    ) -> list[SalaryComponent]:
        require_permission(session, Permission.SALARY_VIEW)
        with self._db.connection() as conn:
            return self._components.list_all(
                conn, component_type=component_type, active_only=active_only
            )

    def create_component(
        self,
        session: SessionContext | None,
        *,
        code: str,
        name: str,
        component_type: str,
        is_statutory: bool = False,
        is_active: bool = True,
        display_order: int = 100,
    ) -> SalaryComponent:
        actor = require_permission(session, Permission.SALARY_MANAGE)
        clean_code = code.strip().upper().replace(" ", "_")
        if not _CODE_RE.match(clean_code):
            raise ValidationError(
                "Component code must be 2–24 characters (uppercase letters, digits, '_'), starting with a letter."
            )
        clean_name = " ".join(name.strip().split())
        if len(clean_name) < 2 or len(clean_name) > 80:
            raise ValidationError("Component name must be between 2 and 80 characters.")
        ctype = component_type.strip().upper()
        if ctype not in VALID_COMPONENT_TYPES:
            raise ValidationError("Component type must be EARNING or DEDUCTION.")
        if ctype == "EARNING" and is_statutory:
            raise ValidationError("Only deduction components can be marked as statutory.")

        now = utc_now_iso()
        try:
            with self._db.transaction() as conn:
                if self._components.get_by_code_or_name(conn, clean_code, clean_name) is not None:
                    raise ConflictError(
                        f"A salary component with code '{clean_code}' or name '{clean_name}' already exists."
                    )
                comp_id = self._components.create(
                    conn,
                    code=clean_code,
                    name=clean_name,
                    component_type=ctype,
                    is_statutory=is_statutory,
                    is_active=is_active,
                    display_order=int(display_order),
                    now=now,
                )
                created = self._components.get_by_id(conn, comp_id)
                assert created is not None
                self._audit.log(
                    conn,
                    action="SALARY_COMPONENT_CREATED",
                    actor_user_id=actor.user.id,
                    actor_username=actor.user.username,
                    entity_type="salary_component",
                    entity_id=created.code,
                    status="SUCCESS",
                    details={"name": created.name, "type": created.component_type, "is_statutory": is_statutory},
                )
                return created
        except sqlite3.IntegrityError as exc:
            raise ConflictError(f"Duplicate salary component: {exc}") from exc

    def update_component(
        self,
        session: SessionContext | None,
        *,
        component_id: int,
        name: str,
        is_statutory: bool,
        is_active: bool,
        display_order: int,
    ) -> SalaryComponent:
        actor = require_permission(session, Permission.SALARY_MANAGE)
        clean_name = " ".join(name.strip().split())
        if len(clean_name) < 2 or len(clean_name) > 80:
            raise ValidationError("Component name must be between 2 and 80 characters.")
        now = utc_now_iso()
        try:
            with self._db.transaction() as conn:
                existing = self._components.get_by_id(conn, component_id)
                if existing is None:
                    raise NotFoundError("Salary component was not found.")
                if existing.component_type == "EARNING" and is_statutory:
                    raise ValidationError("Only deduction components can be marked as statutory.")
                dup = self._components.get_by_code_or_name(conn, "__no_match__", clean_name)
                if dup is not None and dup.id != existing.id:
                    raise ConflictError(f"Salary component name '{clean_name}' already exists.")
                self._components.update(
                    conn,
                    comp_id=existing.id,
                    name=clean_name,
                    is_statutory=is_statutory,
                    is_active=is_active,
                    display_order=int(display_order),
                    updated_at=now,
                )
                updated = self._components.get_by_id(conn, existing.id)
                assert updated is not None
                self._audit.log(
                    conn,
                    action="SALARY_COMPONENT_UPDATED",
                    actor_user_id=actor.user.id,
                    actor_username=actor.user.username,
                    entity_type="salary_component",
                    entity_id=updated.code,
                    status="SUCCESS",
                    details={"name": updated.name, "is_active": updated.is_active},
                )
                return updated
        except sqlite3.IntegrityError as exc:
            raise ConflictError(f"Could not update component: {exc}") from exc

    # ------------------------------------------------------------------
    # Configurable Statutory Deduction Rules (No hardcoded percentages!)
    # ------------------------------------------------------------------
    def list_statutory_rules(self, session: SessionContext | None) -> list[StatutoryRule]:
        require_permission(session, Permission.SALARY_VIEW)
        with self._db.connection() as conn:
            return self._rules.list_all(conn)

    def update_statutory_rule(
        self,
        session: SessionContext | None,
        *,
        rule_id: int,
        calculation_basis: str,
        rate_percent: str | int | float,
        wage_ceiling_rupees: str | int | float,
        fixed_amount_rupees: str | int | float,
        is_enabled: bool,
    ) -> StatutoryRule:
        actor = require_permission(session, Permission.SALARY_MANAGE)
        basis = calculation_basis.strip().upper()
        if basis not in VALID_BASES:
            raise ValidationError(f"Calculation basis must be one of: {', '.join(VALID_BASES)}.")
        clean_rate = parse_decimal_string(rate_percent, field_label="Statutory Rate (%)")
        ceiling_paise = to_paise(wage_ceiling_rupees, field_label="Wage Ceiling")
        fixed_paise = to_paise(fixed_amount_rupees, field_label="Fixed Amount")
        now = utc_now_iso()

        with self._db.transaction() as conn:
            existing = self._rules.get_by_id(conn, rule_id)
            if existing is None:
                raise NotFoundError("Statutory rule was not found.")
            self._rules.update(
                conn,
                rule_id=existing.id,
                calculation_basis=basis,
                rate_percent=clean_rate,
                wage_ceiling_paise=ceiling_paise,
                fixed_amount_paise=fixed_paise,
                is_enabled=is_enabled,
                updated_by=actor.user.id,
                updated_at=now,
            )
            updated = self._rules.get_by_id(conn, existing.id)
            assert updated is not None
            self._audit.log(
                conn,
                action="STATUTORY_RULE_UPDATED",
                actor_user_id=actor.user.id,
                actor_username=actor.user.username,
                entity_type="statutory_rule",
                entity_id=updated.code,
                status="SUCCESS",
                details={
                    "basis": basis,
                    "rate_percent": clean_rate,
                    "wage_ceiling_paise": ceiling_paise,
                    "fixed_amount_paise": fixed_paise,
                    "is_enabled": is_enabled,
                },
            )
            return updated

    def compute_statutory_suggestions(
        self,
        session: SessionContext | None,
        *,
        basic_paise: int,
        gross_paise: int,
    ) -> dict[str, int]:
        """Compute statutory deduction suggestions strictly from DB-configured rules."""
        require_permission(session, Permission.SALARY_VIEW)
        suggestions: dict[str, int] = {}
        with self._db.connection() as conn:
            rules = self._rules.list_all(conn)
        for rule in rules:
            if not rule.is_enabled:
                continue
            if rule.calculation_basis == "FIXED":
                suggestions[rule.code.upper()] = rule.fixed_amount_paise
            else:
                base = basic_paise if rule.calculation_basis == "BASIC" else gross_paise
                if rule.wage_ceiling_paise > 0:
                    base = min(base, rule.wage_ceiling_paise)
                suggestions[rule.code.upper()] = apply_percent_to_paise(base, rule.rate_percent)
        return suggestions

    # ------------------------------------------------------------------
    # Salary Structure Assignment & Versioned History
    # ------------------------------------------------------------------
    def _build_items_from_amounts(
        self,
        conn,
        amounts_by_component_id: dict[int, int],
        entry_modes: dict[int, str] | None = None,
    ) -> list[SalaryStructureItem]:
        all_components = {c.id: c for c in self._components.list_all(conn)}
        items: list[SalaryStructureItem] = []
        for comp_id, paise in amounts_by_component_id.items():
            comp = all_components.get(int(comp_id))
            if comp is None:
                raise ValidationError(f"Unknown salary component ID: {comp_id}.")
            if paise < 0:
                raise ValidationError(f"Amount for '{comp.name}' cannot be negative.")
            mode = (entry_modes or {}).get(comp.id, "MANUAL")
            if mode not in ("MANUAL", "STATUTORY"):
                mode = "MANUAL"
            if paise > 0 or comp.is_active:
                items.append(
                    SalaryStructureItem(
                        component_id=comp.id,
                        component_code=comp.code,
                        component_name=comp.name,
                        component_type=comp.component_type,
                        is_statutory=comp.is_statutory,
                        entry_mode=mode,
                        amount_paise=int(paise),
                    )
                )
        gross, deductions, _net = _compute_totals(items)
        if gross <= 0:
            raise ValidationError("Total earnings (Gross Salary) must be greater than zero.")
        if deductions > gross:
            raise ValidationError("Total deductions cannot exceed Gross Salary.")
        return items

    def list_current_structures(
        self,
        session: SessionContext | None,
        *,
        search: str = "",
        department_id: int | None = None,
    ) -> list[SalaryStructure]:
        require_permission(session, Permission.SALARY_VIEW)
        with self._db.connection() as conn:
            return self._structures.list_current(
                conn, search=search.strip(), department_id=department_id
            )

    def get_current_structure(
        self, session: SessionContext | None, employee_id: int
    ) -> SalaryStructure | None:
        require_permission(session, Permission.SALARY_VIEW)
        with self._db.connection() as conn:
            return self._structures.get_current_for_employee(conn, employee_id)

    def list_structure_history(
        self, session: SessionContext | None, employee_id: int
    ) -> list[SalaryStructure]:
        require_permission(session, Permission.SALARY_VIEW)
        with self._db.connection() as conn:
            return self._structures.list_history_for_employee(conn, employee_id)

    def assign_salary_structure(
        self,
        session: SessionContext | None,
        *,
        employee_id: int,
        effective_date: str,
        amounts_paise: dict[int, int],
        entry_modes: dict[int, str] | None = None,
        remarks: str = "",
    ) -> SalaryStructure:
        """Assign or update an employee salary structure (creates a new version; never overwrites history)."""
        actor = require_permission(session, Permission.SALARY_MANAGE)
        eff_date = _parse_date(effective_date, "Effective Date")
        clean_remarks = remarks.strip()
        if len(clean_remarks) > 300:
            raise ValidationError("Remarks must be 300 characters or fewer.")
        now = utc_now_iso()

        with self._db.transaction() as conn:
            emp = self._employees.get_by_id(conn, employee_id)
            if emp is None:
                raise NotFoundError("Employee was not found.")
            existing = self._structures.get_current_for_employee(conn, employee_id)
            items = self._build_items_from_amounts(conn, amounts_paise, entry_modes)
            gross, deductions, net = _compute_totals(items)
            code = self._structures.allocate_code(conn, SALARY_CODE_PREFIX)
            source_type = "EDIT" if existing is not None else "INITIAL"
            struct_id = self._structures.create_version(
                conn,
                structure_code=code,
                employee_id=emp.id,
                effective_date=eff_date,
                gross_paise=gross,
                total_deductions_paise=deductions,
                net_paise=net,
                source_type=source_type,
                remarks=clean_remarks,
                created_by=actor.user.id,
                now=now,
                items=items,
            )
            created = self._structures.get_by_id(conn, struct_id)
            assert created is not None
            self._audit.log(
                conn,
                action="SALARY_STRUCTURE_UPDATED" if existing else "SALARY_STRUCTURE_CREATED",
                actor_user_id=actor.user.id,
                actor_username=actor.user.username,
                entity_type="salary_structure",
                entity_id=created.structure_code,
                status="SUCCESS",
                details={
                    "emp_code": emp.emp_code,
                    "effective_date": eff_date,
                    "gross_paise": gross,
                    "total_deductions_paise": deductions,
                    "net_paise": net,
                    "source_type": source_type,
                },
            )
            return created

    # ------------------------------------------------------------------
    # Salary Revisions & Approval Workflow
    # ------------------------------------------------------------------
    def list_revisions(
        self,
        session: SessionContext | None,
        *,
        employee_id: int | None = None,
        department_id: int | None = None,
        status: str = "",
        search: str = "",
    ) -> list[SalaryRevision]:
        require_permission(session, Permission.SALARY_VIEW)
        with self._db.connection() as conn:
            return self._revisions.list_revisions(
                conn,
                employee_id=employee_id,
                department_id=department_id,
                status=status,
                search=search.strip(),
            )

    def create_revision(
        self,
        session: SessionContext | None,
        *,
        employee_id: int,
        effective_date: str,
        proposed_amounts_paise: dict[int, int],
        reason: str,
        entry_modes: dict[int, str] | None = None,
    ) -> SalaryRevision:
        actor = require_permission(session, Permission.SALARY_MANAGE)
        eff_date = _parse_date(effective_date, "Effective Date")
        clean_reason = reason.strip()
        if len(clean_reason) < 3 or len(clean_reason) > 300:
            raise ValidationError("Revision reason must be between 3 and 300 characters.")
        now = utc_now_iso()

        with self._db.transaction() as conn:
            emp = self._employees.get_by_id(conn, employee_id)
            if emp is None:
                raise NotFoundError("Employee was not found.")
            prev = self._structures.get_current_for_employee(conn, employee_id)
            if prev is None:
                raise ValidationError(
                    f"Employee {emp.emp_code} does not have an assigned salary structure yet. "
                    "Assign a Salary Structure first."
                )
            items = self._build_items_from_amounts(conn, proposed_amounts_paise, entry_modes)
            rev_gross, _rev_ded, rev_net = _compute_totals(items)
            inc_amount = rev_gross - prev.gross_paise
            inc_pct = calc_percentage_str(inc_amount, prev.gross_paise)
            rev_code = self._revisions.allocate_code(conn, REVISION_CODE_PREFIX)
            rev_id = self._revisions.create(
                conn,
                revision_code=rev_code,
                employee_id=emp.id,
                previous_structure_id=prev.id,
                effective_date=eff_date,
                previous_gross_paise=prev.gross_paise,
                revised_gross_paise=rev_gross,
                increment_amount_paise=inc_amount,
                increment_percent=inc_pct,
                previous_net_paise=prev.net_paise,
                revised_net_paise=rev_net,
                reason=clean_reason,
                proposed_items=items,
                requested_by=actor.user.id,
                now=now,
            )
            created = self._revisions.get_by_id(conn, rev_id)
            assert created is not None
            self._audit.log(
                conn,
                action="SALARY_REVISION_CREATED",
                actor_user_id=actor.user.id,
                actor_username=actor.user.username,
                entity_type="salary_revision",
                entity_id=created.revision_code,
                status="SUCCESS",
                details={
                    "emp_code": emp.emp_code,
                    "previous_gross": format_inr(prev.gross_paise),
                    "revised_gross": format_inr(rev_gross),
                    "increment_amount": format_inr(inc_amount),
                    "increment_percent": inc_pct,
                    "effective_date": eff_date,
                },
            )
            return created

    def approve_revision(
        self,
        session: SessionContext | None,
        revision_id: int,
        decision_remarks: str = "",
    ) -> SalaryRevision:
        actor = require_permission(session, Permission.SALARY_MANAGE)
        now = utc_now_iso()
        clean_remarks = decision_remarks.strip()

        with self._db.transaction() as conn:
            rev = self._revisions.get_by_id(conn, revision_id)
            if rev is None:
                raise NotFoundError("Salary revision was not found.")
            if rev.status != "Pending":
                raise ValidationError(
                    f"Only Pending revisions can be approved (current status: {rev.status})."
                )
            gross, deductions, net = _compute_totals(rev.proposed_items)
            struct_code = self._structures.allocate_code(conn, SALARY_CODE_PREFIX)
            new_struct_id = self._structures.create_version(
                conn,
                structure_code=struct_code,
                employee_id=rev.employee_id,
                effective_date=rev.effective_date,
                gross_paise=gross,
                total_deductions_paise=deductions,
                net_paise=net,
                source_type="REVISION",
                remarks=f"Approved revision {rev.revision_code}: {rev.reason}",
                created_by=actor.user.id,
                now=now,
                items=rev.proposed_items,
            )
            self._revisions.set_decision(
                conn,
                rev_id=rev.id,
                status="Approved",
                revised_structure_id=new_struct_id,
                approved_by=actor.user.id,
                decision_remarks=clean_remarks,
                now=now,
            )
            updated = self._revisions.get_by_id(conn, rev.id)
            assert updated is not None
            self._audit.log(
                conn,
                action="SALARY_REVISION_APPROVED",
                actor_user_id=actor.user.id,
                actor_username=actor.user.username,
                entity_type="salary_revision",
                entity_id=updated.revision_code,
                status="SUCCESS",
                details={
                    "emp_code": updated.emp_code,
                    "new_structure_code": struct_code,
                    "increment_amount_paise": updated.increment_amount_paise,
                    "increment_percent": updated.increment_percent,
                },
            )
            return updated

    def reject_revision(
        self,
        session: SessionContext | None,
        revision_id: int,
        decision_remarks: str = "",
    ) -> SalaryRevision:
        actor = require_permission(session, Permission.SALARY_MANAGE)
        now = utc_now_iso()
        clean_remarks = decision_remarks.strip()

        with self._db.transaction() as conn:
            rev = self._revisions.get_by_id(conn, revision_id)
            if rev is None:
                raise NotFoundError("Salary revision was not found.")
            if rev.status != "Pending":
                raise ValidationError(
                    f"Only Pending revisions can be rejected (current status: {rev.status})."
                )
            self._revisions.set_decision(
                conn,
                rev_id=rev.id,
                status="Rejected",
                revised_structure_id=None,
                approved_by=actor.user.id,
                decision_remarks=clean_remarks,
                now=now,
            )
            updated = self._revisions.get_by_id(conn, rev.id)
            assert updated is not None
            self._audit.log(
                conn,
                action="SALARY_REVISION_REJECTED",
                actor_user_id=actor.user.id,
                actor_username=actor.user.username,
                entity_type="salary_revision",
                entity_id=updated.revision_code,
                status="SUCCESS",
                details={
                    "emp_code": updated.emp_code,
                    "decision_remarks": clean_remarks,
                },
            )
            return updated
