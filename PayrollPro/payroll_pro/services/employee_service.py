"""Business service for Employee Master registration, updates, status, and history."""

from __future__ import annotations

import re
import sqlite3
from datetime import date

from payroll_pro.database.connection import DatabaseManager
from payroll_pro.database.repositories_phase2 import (
    CategoryRepository,
    DepartmentRepository,
    EmployeeHistoryRepository,
    EmployeeRepository,
)
from payroll_pro.exceptions import ConflictError, NotFoundError, ValidationError
from payroll_pro.models import Employee, EmployeeFilter, EmployeeHistoryEntry, SessionContext
from payroll_pro.security.permissions import Permission, require_permission
from payroll_pro.services.audit_service import AuditService
from payroll_pro.time_utils import utc_now_iso

VALID_GENDERS: tuple[str, ...] = ("Male", "Female", "Other")
_MOBILE_STRIP_RE = re.compile(r"[\s\-()]+")
_MOBILE_VALID_RE = re.compile(r"^\+?\d{10,15}$")


def _parse_iso_date(value: str, field_label: str) -> date:
    raw = value.strip()
    try:
        return date.fromisoformat(raw)
    except ValueError as exc:
        raise ValidationError(f"{field_label} must be a valid date (YYYY-MM-DD).") from exc


def _validate_employee_fields(
    *,
    full_name: str,
    gender: str,
    date_of_birth: str,
    date_of_joining: str,
    designation: str,
    mobile_number: str,
    address: str,
) -> dict[str, str]:
    clean_name = " ".join(full_name.strip().split())
    if len(clean_name) < 2 or len(clean_name) > 100:
        raise ValidationError("Employee Name must be between 2 and 100 characters.")

    clean_gender = gender.strip()
    if clean_gender not in VALID_GENDERS:
        raise ValidationError(f"Gender must be one of: {', '.join(VALID_GENDERS)}.")

    dob = _parse_iso_date(date_of_birth, "Date of Birth")
    doj = _parse_iso_date(date_of_joining, "Date of Joining")
    today = date.today()
    if dob >= today:
        raise ValidationError("Date of Birth must be in the past.")
    if doj < dob:
        raise ValidationError("Date of Joining cannot be earlier than Date of Birth.")
    age_at_joining = (doj - dob).days / 365.25
    if age_at_joining < 14:
        raise ValidationError("Employee must be at least 14 years old as of Date of Joining.")

    clean_designation = " ".join(designation.strip().split())
    if len(clean_designation) < 2 or len(clean_designation) > 80:
        raise ValidationError("Designation must be between 2 and 80 characters.")

    clean_mobile = _MOBILE_STRIP_RE.sub("", mobile_number.strip())
    if clean_mobile and not _MOBILE_VALID_RE.match(clean_mobile):
        raise ValidationError("Mobile Number must contain 10 to 15 digits (optional leading '+').")

    clean_address = address.strip()
    if len(clean_address) > 300:
        raise ValidationError("Address must be 300 characters or fewer.")

    return {
        "full_name": clean_name,
        "gender": clean_gender,
        "date_of_birth": dob.isoformat(),
        "date_of_joining": doj.isoformat(),
        "designation": clean_designation,
        "mobile_number": clean_mobile,
        "address": clean_address,
    }


class EmployeeService:
    """Manages employee master lifecycle with atomic history and audit trails."""

    def __init__(
        self,
        db: DatabaseManager,
        audit_service: AuditService,
        employee_repo: EmployeeRepository | None = None,
        history_repo: EmployeeHistoryRepository | None = None,
        department_repo: DepartmentRepository | None = None,
        category_repo: CategoryRepository | None = None,
    ) -> None:
        self._db = db
        self._audit = audit_service
        self._employees = employee_repo or EmployeeRepository()
        self._history = history_repo or EmployeeHistoryRepository()
        self._departments = department_repo or DepartmentRepository()
        self._categories = category_repo or CategoryRepository()

    def preview_next_emp_code(self, session: SessionContext | None) -> str:
        require_permission(session, Permission.EMPLOYEES_MANAGE)
        with self._db.connection() as conn:
            return self._employees.peek_next_emp_code(conn)

    def query_employees(
        self,
        session: SessionContext | None,
        flt: EmployeeFilter | None = None,
    ) -> tuple[list[Employee], int]:
        require_permission(session, Permission.EMPLOYEES_VIEW)
        criteria = flt or EmployeeFilter()
        with self._db.connection() as conn:
            return self._employees.query(conn, criteria)

    def get_employee(self, session: SessionContext | None, employee_id: int) -> Employee:
        require_permission(session, Permission.EMPLOYEES_VIEW)
        with self._db.connection() as conn:
            emp = self._employees.get_by_id(conn, employee_id)
            if emp is None:
                raise NotFoundError("Employee record was not found.")
            return emp

    def get_history(
        self, session: SessionContext | None, employee_id: int
    ) -> list[EmployeeHistoryEntry]:
        require_permission(session, Permission.EMPLOYEES_VIEW)
        with self._db.connection() as conn:
            if self._employees.get_by_id(conn, employee_id) is None:
                raise NotFoundError("Employee record was not found.")
            return self._history.list_for_employee(conn, employee_id)

    def register_employee(
        self,
        session: SessionContext | None,
        *,
        full_name: str,
        gender: str,
        date_of_birth: str,
        date_of_joining: str,
        department_id: int,
        designation: str,
        category_id: int,
        mobile_number: str = "",
        address: str = "",
        is_active: bool = True,
    ) -> Employee:
        actor = require_permission(session, Permission.EMPLOYEES_MANAGE)
        cleaned = _validate_employee_fields(
            full_name=full_name,
            gender=gender,
            date_of_birth=date_of_birth,
            date_of_joining=date_of_joining,
            designation=designation,
            mobile_number=mobile_number,
            address=address,
        )
        now = utc_now_iso()

        try:
            with self._db.transaction() as conn:
                dept = self._departments.get_by_id(conn, department_id)
                if dept is None:
                    raise ValidationError("Selected department does not exist.")
                if not dept.is_active:
                    raise ValidationError(
                        f"Department '{dept.name}' is inactive. Select an active department."
                    )
                cat = self._categories.get_by_id(conn, category_id)
                if cat is None:
                    raise ValidationError("Selected employee category does not exist.")
                if not cat.is_active:
                    raise ValidationError(
                        f"Employee category '{cat.name}' is inactive. Select an active category."
                    )

                emp_code = self._employees.allocate_emp_code(conn)
                emp_id = self._employees.create(
                    conn,
                    emp_code=emp_code,
                    department_id=dept.id,
                    category_id=cat.id,
                    is_active=is_active,
                    created_by=actor.user.id,
                    now=now,
                    **cleaned,
                )
                created = self._employees.get_by_id(conn, emp_id)
                assert created is not None

                self._history.insert(
                    conn,
                    employee_id=created.id,
                    event_type="REGISTERED",
                    summary=f"Employee registered as {created.emp_code} in {dept.name} ({cat.name}).",
                    changes={
                        "emp_code": created.emp_code,
                        "full_name": created.full_name,
                        "department": dept.name,
                        "category": cat.name,
                        "designation": created.designation,
                        "status": created.status_label,
                    },
                    actor_user_id=actor.user.id,
                    actor_username=actor.user.username,
                    created_at=now,
                )
                self._audit.log(
                    conn,
                    action="EMPLOYEE_CREATED",
                    actor_user_id=actor.user.id,
                    actor_username=actor.user.username,
                    entity_type="employee",
                    entity_id=created.emp_code,
                    status="SUCCESS",
                    details={
                        "emp_code": created.emp_code,
                        "full_name": created.full_name,
                        "department": dept.name,
                        "category": cat.name,
                        "designation": created.designation,
                    },
                )
                return created
        except sqlite3.IntegrityError as exc:
            raise ConflictError(f"Could not register employee due to a database constraint: {exc}") from exc

    def update_employee(
        self,
        session: SessionContext | None,
        *,
        employee_id: int,
        full_name: str,
        gender: str,
        date_of_birth: str,
        date_of_joining: str,
        department_id: int,
        designation: str,
        category_id: int,
        mobile_number: str = "",
        address: str = "",
    ) -> Employee:
        actor = require_permission(session, Permission.EMPLOYEES_MANAGE)
        cleaned = _validate_employee_fields(
            full_name=full_name,
            gender=gender,
            date_of_birth=date_of_birth,
            date_of_joining=date_of_joining,
            designation=designation,
            mobile_number=mobile_number,
            address=address,
        )
        now = utc_now_iso()

        with self._db.transaction() as conn:
            existing = self._employees.get_by_id(conn, employee_id)
            if existing is None:
                raise NotFoundError("Employee record was not found.")
            dept = self._departments.get_by_id(conn, department_id)
            if dept is None:
                raise ValidationError("Selected department does not exist.")
            if not dept.is_active and dept.id != existing.department_id:
                raise ValidationError(
                    f"Department '{dept.name}' is inactive. Select an active department."
                )
            cat = self._categories.get_by_id(conn, category_id)
            if cat is None:
                raise ValidationError("Selected employee category does not exist.")
            if not cat.is_active and cat.id != existing.category_id:
                raise ValidationError(
                    f"Employee category '{cat.name}' is inactive. Select an active category."
                )

            changes: dict[str, object] = {}
            field_labels = [
                ("full_name", existing.full_name, cleaned["full_name"]),
                ("gender", existing.gender, cleaned["gender"]),
                ("date_of_birth", existing.date_of_birth, cleaned["date_of_birth"]),
                ("date_of_joining", existing.date_of_joining, cleaned["date_of_joining"]),
                ("department", existing.department_name, dept.name),
                ("designation", existing.designation, cleaned["designation"]),
                ("category", existing.category_name, cat.name),
                ("mobile_number", existing.mobile_number, cleaned["mobile_number"]),
                ("address", existing.address, cleaned["address"]),
            ]
            for key, old_val, new_val in field_labels:
                if old_val != new_val:
                    changes[key] = {"from": old_val, "to": new_val}

            if not changes:
                return existing

            self._employees.update(
                conn,
                employee_id=existing.id,
                department_id=dept.id,
                category_id=cat.id,
                updated_at=now,
                **cleaned,
            )
            updated = self._employees.get_by_id(conn, existing.id)
            assert updated is not None

            changed_names = ", ".join(k.replace("_", " ").title() for k in changes.keys())
            self._history.insert(
                conn,
                employee_id=updated.id,
                event_type="UPDATED",
                summary=f"Updated: {changed_names}.",
                changes=changes,
                actor_user_id=actor.user.id,
                actor_username=actor.user.username,
                created_at=now,
            )
            self._audit.log(
                conn,
                action="EMPLOYEE_UPDATED",
                actor_user_id=actor.user.id,
                actor_username=actor.user.username,
                entity_type="employee",
                entity_id=updated.emp_code,
                status="SUCCESS",
                details={"emp_code": updated.emp_code, "changes": changes},
            )
            return updated

    def set_employee_active(
        self,
        session: SessionContext | None,
        employee_id: int,
        is_active: bool,
        reason: str = "",
    ) -> Employee:
        actor = require_permission(session, Permission.EMPLOYEES_MANAGE)
        now = utc_now_iso()
        clean_reason = reason.strip()

        with self._db.transaction() as conn:
            existing = self._employees.get_by_id(conn, employee_id)
            if existing is None:
                raise NotFoundError("Employee record was not found.")
            if existing.is_active == is_active:
                return existing

            self._employees.set_active(conn, employee_id=existing.id, is_active=is_active, now=now)
            updated = self._employees.get_by_id(conn, existing.id)
            assert updated is not None

            event_type = "REACTIVATED" if is_active else "DEACTIVATED"
            audit_action = "EMPLOYEE_REACTIVATED" if is_active else "EMPLOYEE_DEACTIVATED"
            summary = (
                f"Employee reactivated."
                if is_active
                else f"Employee deactivated."
            )
            if clean_reason:
                summary += f" Reason: {clean_reason}"
            details: dict[str, object] = {
                "emp_code": updated.emp_code,
                "full_name": updated.full_name,
                "status": {"from": existing.status_label, "to": updated.status_label},
            }
            if clean_reason:
                details["reason"] = clean_reason

            self._history.insert(
                conn,
                employee_id=updated.id,
                event_type=event_type,
                summary=summary,
                changes=details,
                actor_user_id=actor.user.id,
                actor_username=actor.user.username,
                created_at=now,
            )
            self._audit.log(
                conn,
                action=audit_action,
                actor_user_id=actor.user.id,
                actor_username=actor.user.username,
                entity_type="employee",
                entity_id=updated.emp_code,
                status="SUCCESS",
                details=details,
            )
            return updated
