"""Phase 4 service for attendance settings, shifts, holidays, leaves, attendance, and overtime."""

from __future__ import annotations

import calendar
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import sqlite3
from typing import Any

from payroll_pro.config import LEAVE_CODE_PREFIX, OT_CODE_PREFIX, SHIFT_CODE_PREFIX
from payroll_pro.database.connection import DatabaseManager
from payroll_pro.database.repositories_phase2 import DepartmentRepository, EmployeeRepository
from payroll_pro.database.repositories_phase4 import (
    AttendanceRepository,
    AttendanceSettingsRepository,
    HolidayRepository,
    LeaveRepository,
    OvertimeRepository,
    ShiftAssignmentRepository,
    ShiftRepository,
)
from payroll_pro.exceptions import ConflictError, NotFoundError, ValidationError
from payroll_pro.models import (
    AttendanceHistoryEntry,
    AttendanceRecord,
    AttendanceSettings,
    Employee,
    EmployeeFilter,
    Holiday,
    LeaveRecord,
    OvertimeRecord,
    SessionContext,
    Shift,
    ShiftAssignment,
)
from payroll_pro.security.permissions import Permission, require_permission
from payroll_pro.services.attendance_engine import (
    calc_ot_amount_paise,
    calculate_attendance,
    compute_shift_duration,
    parse_hhmm,
)
from payroll_pro.services.audit_service import AuditService
from payroll_pro.time_utils import utc_now_iso

WEEKDAY_NAMES: tuple[str, ...] = (
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday",
)

ATTENDANCE_STATUSES: tuple[str, ...] = (
    "Present",
    "Absent",
    "Half Day",
    "Weekly Off",
    "Holiday",
    "Leave",
    "Work From Home",
)

HOLIDAY_TYPES: tuple[str, ...] = (
    "Public",
    "Company",
    "Festival",
    "Optional",
)

LEAVE_TYPES: tuple[str, ...] = (
    "Casual Leave",
    "Sick Leave",
    "Earned Leave",
    "Loss of Pay",
    "Other Leave",
)

OT_TYPES: tuple[str, ...] = (
    "Normal Day",
    "Weekly Off",
    "Holiday",
)

OT_STATUSES: tuple[str, ...] = (
    "Pending",
    "Approved",
    "Rejected",
    "Paid",
)


def _validate_iso_date(raw: str, label: str = "Date") -> str:
    text = raw.strip()
    try:
        return date.fromisoformat(text).isoformat()
    except ValueError as exc:
        raise ValidationError(f"{label} must be a valid YYYY-MM-DD date.") from exc


def _weekday_name(date_str: str) -> str:
    return date.fromisoformat(date_str).strftime("%A")


class AttendanceService:
    """Business logic for Phase 4 Attendance, Shifts, Holidays, Leaves & Overtime."""

    def __init__(
        self,
        db: DatabaseManager,
        audit_service: AuditService,
        settings_repo: AttendanceSettingsRepository | None = None,
        shift_repo: ShiftRepository | None = None,
        shift_assign_repo: ShiftAssignmentRepository | None = None,
        holiday_repo: HolidayRepository | None = None,
        attendance_repo: AttendanceRepository | None = None,
        overtime_repo: OvertimeRepository | None = None,
        leave_repo: LeaveRepository | None = None,
        employee_repo: EmployeeRepository | None = None,
        department_repo: DepartmentRepository | None = None,
    ) -> None:
        self._db = db
        self._audit = audit_service
        self._settings = settings_repo or AttendanceSettingsRepository()
        self._shifts = shift_repo or ShiftRepository()
        self._shift_assigns = shift_assign_repo or ShiftAssignmentRepository()
        self._holidays = holiday_repo or HolidayRepository()
        self._attendance = attendance_repo or AttendanceRepository()
        self._overtime = overtime_repo or OvertimeRepository()
        self._leaves = leave_repo or LeaveRepository()
        self._employees = employee_repo or EmployeeRepository()
        self._departments = department_repo or DepartmentRepository()

    # ------------------------------------------------------------------
    # Attendance Settings (Administrator-configured, no hardcoded hours/rates)
    # ------------------------------------------------------------------

    def get_settings(self, session: SessionContext | None) -> AttendanceSettings:
        require_permission(session, Permission.ATTENDANCE_VIEW)
        with self._db.connection() as conn:
            return self._settings.get(conn)

    def update_settings(
        self,
        session: SessionContext | None,
        *,
        working_days: list[str],
        weekly_off_days: list[str],
        full_day_minutes: int,
        half_day_minutes: int,
        grace_period_minutes: int,
        duplicate_punch_window_seconds: int,
        ot_enabled: bool,
        ot_min_minutes: int,
        ot_rate_normal_paise: int,
        ot_rate_weekly_off_paise: int,
        ot_rate_holiday_paise: int,
    ) -> AttendanceSettings:
        actor = require_permission(session, Permission.ATTENDANCE_SETTINGS_MANAGE)
        wd = [d for d in WEEKDAY_NAMES if d in working_days]
        wo = [d for d in WEEKDAY_NAMES if d in weekly_off_days]
        overlap = set(wd) & set(wo)
        if overlap:
            raise ValidationError(
                f"Days cannot be both working days and weekly off: {', '.join(sorted(overlap))}."
            )
        if full_day_minutes < 0 or half_day_minutes < 0:
            raise ValidationError("Working hour thresholds cannot be negative.")
        if full_day_minutes > 0 and half_day_minutes > full_day_minutes:
            raise ValidationError("Half-day minutes cannot exceed full-day minutes.")
        if grace_period_minutes < 0:
            raise ValidationError("Grace period cannot be negative.")
        if duplicate_punch_window_seconds < 0:
            raise ValidationError("Duplicate punch window cannot be negative.")
        if ot_min_minutes < 0:
            raise ValidationError("Minimum OT minutes cannot be negative.")
        if min(ot_rate_normal_paise, ot_rate_weekly_off_paise, ot_rate_holiday_paise) < 0:
            raise ValidationError("Overtime rates cannot be negative.")

        now = utc_now_iso()
        with self._db.transaction() as conn:
            self._settings.update(
                conn,
                working_days=wd,
                weekly_off_days=wo,
                full_day_minutes=int(full_day_minutes),
                half_day_minutes=int(half_day_minutes),
                grace_period_minutes=int(grace_period_minutes),
                duplicate_punch_window_seconds=int(duplicate_punch_window_seconds),
                ot_enabled=bool(ot_enabled),
                ot_min_minutes=int(ot_min_minutes),
                ot_rate_normal_paise=int(ot_rate_normal_paise),
                ot_rate_weekly_off_paise=int(ot_rate_weekly_off_paise),
                ot_rate_holiday_paise=int(ot_rate_holiday_paise),
                updated_by=actor.user.id,
                updated_at=now,
            )
            self._audit.log(
                conn,
                action="ATTENDANCE_SETTINGS_UPDATED",
                actor_user_id=actor.user.id,
                actor_username=actor.user.username,
                entity_type="attendance_settings",
                entity_id=1,
                details={
                    "working_days": wd,
                    "weekly_off_days": wo,
                    "full_day_minutes": int(full_day_minutes),
                    "half_day_minutes": int(half_day_minutes),
                    "grace_period_minutes": int(grace_period_minutes),
                    "duplicate_punch_window_seconds": int(duplicate_punch_window_seconds),
                    "ot_enabled": bool(ot_enabled),
                    "ot_min_minutes": int(ot_min_minutes),
                },
            )
            return self._settings.get(conn)

    # ------------------------------------------------------------------
    # Shift Master & Assignments
    # ------------------------------------------------------------------

    def list_shifts(
        self, session: SessionContext | None, *, active_only: bool | None = None
    ) -> list[Shift]:
        require_permission(session, Permission.ATTENDANCE_VIEW)
        with self._db.connection() as conn:
            return self._shifts.list_all(conn, active_only=active_only)

    def create_shift(
        self,
        session: SessionContext | None,
        *,
        name: str,
        start_time: str,
        end_time: str,
        break_minutes: int,
        grace_period_minutes: int,
        is_active: bool = True,
    ) -> Shift:
        actor = require_permission(session, Permission.OVERTIME_APPROVE)
        clean_name = name.strip()
        if not clean_name:
            raise ValidationError("Shift name is required.")
        if grace_period_minutes < 0:
            raise ValidationError("Grace period cannot be negative.")
        start_norm = parse_hhmm(start_time, "Start Time").strftime("%H:%M")
        end_norm = parse_hhmm(end_time, "End Time").strftime("%H:%M")
        _gross, net, is_overnight = compute_shift_duration(start_norm, end_norm, int(break_minutes))
        now = utc_now_iso()

        try:
            with self._db.transaction() as conn:
                if self._shifts.get_by_name(conn, clean_name):
                    raise ConflictError(f"Shift '{clean_name}' already exists.")
                code = self._shifts.allocate_code(conn, SHIFT_CODE_PREFIX)
                shift_id = self._shifts.create(
                    conn,
                    shift_code=code,
                    name=clean_name,
                    start_time=start_norm,
                    end_time=end_norm,
                    break_minutes=int(break_minutes),
                    total_working_minutes=net,
                    grace_period_minutes=int(grace_period_minutes),
                    is_overnight=is_overnight,
                    is_active=is_active,
                    created_by=actor.user.id,
                    now=now,
                )
                self._audit.log(
                    conn,
                    action="SHIFT_CREATED",
                    actor_user_id=actor.user.id,
                    actor_username=actor.user.username,
                    entity_type="shift",
                    entity_id=code,
                    details={
                        "name": clean_name,
                        "start": start_norm,
                        "end": end_norm,
                        "break_minutes": int(break_minutes),
                        "is_overnight": is_overnight,
                    },
                )
                created = self._shifts.get_by_id(conn, shift_id)
                assert created is not None
                return created
        except sqlite3.IntegrityError as exc:
            raise ConflictError(f"Shift '{clean_name}' already exists.") from exc

    def update_shift(
        self,
        session: SessionContext | None,
        shift_id: int,
        *,
        name: str,
        start_time: str,
        end_time: str,
        break_minutes: int,
        grace_period_minutes: int,
        is_active: bool,
    ) -> Shift:
        actor = require_permission(session, Permission.OVERTIME_APPROVE)
        clean_name = name.strip()
        if not clean_name:
            raise ValidationError("Shift name is required.")
        if grace_period_minutes < 0:
            raise ValidationError("Grace period cannot be negative.")
        start_norm = parse_hhmm(start_time, "Start Time").strftime("%H:%M")
        end_norm = parse_hhmm(end_time, "End Time").strftime("%H:%M")
        _gross, net, is_overnight = compute_shift_duration(start_norm, end_norm, int(break_minutes))
        now = utc_now_iso()

        try:
            with self._db.transaction() as conn:
                existing = self._shifts.get_by_id(conn, shift_id)
                if not existing:
                    raise NotFoundError("Shift not found.")
                dup = self._shifts.get_by_name(conn, clean_name)
                if dup and dup.id != shift_id:
                    raise ConflictError(f"Shift '{clean_name}' already exists.")
                self._shifts.update(
                    conn,
                    shift_id=shift_id,
                    name=clean_name,
                    start_time=start_norm,
                    end_time=end_norm,
                    break_minutes=int(break_minutes),
                    total_working_minutes=net,
                    grace_period_minutes=int(grace_period_minutes),
                    is_overnight=is_overnight,
                    is_active=is_active,
                    updated_at=now,
                )
                self._audit.log(
                    conn,
                    action="SHIFT_UPDATED",
                    actor_user_id=actor.user.id,
                    actor_username=actor.user.username,
                    entity_type="shift",
                    entity_id=existing.shift_code,
                    details={
                        "name": clean_name,
                        "start": start_norm,
                        "end": end_norm,
                        "break_minutes": int(break_minutes),
                        "is_overnight": is_overnight,
                        "is_active": is_active,
                    },
                )
                updated = self._shifts.get_by_id(conn, shift_id)
                assert updated is not None
                return updated
        except sqlite3.IntegrityError as exc:
            raise ConflictError(f"Shift '{clean_name}' already exists.") from exc

    def set_shift_active(
        self, session: SessionContext | None, shift_id: int, is_active: bool
    ) -> Shift:
        with self._db.connection() as conn:
            sh = self._shifts.get_by_id(conn, shift_id)
            if not sh:
                raise NotFoundError("Shift not found.")
        return self.update_shift(
            session,
            shift_id,
            name=sh.name,
            start_time=sh.start_time,
            end_time=sh.end_time,
            break_minutes=sh.break_minutes,
            grace_period_minutes=sh.grace_period_minutes,
            is_active=is_active,
        )

    def assign_shift(
        self,
        session: SessionContext | None,
        *,
        employee_id: int,
        shift_id: int,
        effective_from: str,
    ) -> int:
        actor = require_permission(session, Permission.OVERTIME_APPROVE)
        eff = _validate_iso_date(effective_from, "Effective From")
        now = utc_now_iso()
        with self._db.transaction() as conn:
            emp = self._employees.get_by_id(conn, employee_id)
            if not emp:
                raise NotFoundError("Employee not found.")
            shift = self._shifts.get_by_id(conn, shift_id)
            if not shift:
                raise NotFoundError("Shift not found.")
            if not shift.is_active:
                raise ValidationError(f"Shift '{shift.name}' is inactive and cannot be assigned.")
            assign_id = self._shift_assigns.assign(
                conn,
                employee_id=employee_id,
                shift_id=shift_id,
                effective_from=eff,
                assigned_by=actor.user.id,
                now=now,
            )
            self._audit.log(
                conn,
                action="SHIFT_ASSIGNED",
                actor_user_id=actor.user.id,
                actor_username=actor.user.username,
                entity_type="employee_shift",
                entity_id=emp.emp_code,
                details={"shift": shift.shift_code, "shift_name": shift.name, "effective_from": eff},
            )
            return assign_id

    def assign_shift_bulk(
        self,
        session: SessionContext | None,
        *,
        department_id: int | None,
        shift_id: int,
        effective_from: str,
        employee_ids: list[int] | None = None,
    ) -> int:
        actor = require_permission(session, Permission.OVERTIME_APPROVE)
        eff = _validate_iso_date(effective_from, "Effective From")
        now = utc_now_iso()
        with self._db.transaction() as conn:
            shift = self._shifts.get_by_id(conn, shift_id)
            if not shift:
                raise NotFoundError("Shift not found.")
            if not shift.is_active:
                raise ValidationError(f"Shift '{shift.name}' is inactive and cannot be assigned.")
            if employee_ids is not None:
                targets = []
                for eid in employee_ids:
                    e = self._employees.get_by_id(conn, eid)
                    if e and e.is_active:
                        targets.append(e)
            else:
                targets = self._employees.list_for_report(
                    conn, department_id=department_id, is_active=True
                )
            for emp in targets:
                self._shift_assigns.assign(
                    conn,
                    employee_id=emp.id,
                    shift_id=shift_id,
                    effective_from=eff,
                    assigned_by=actor.user.id,
                    now=now,
                )
            self._audit.log(
                conn,
                action="SHIFT_ASSIGNED_BULK",
                actor_user_id=actor.user.id,
                actor_username=actor.user.username,
                entity_type="employee_shift",
                entity_id=shift.shift_code,
                details={"count": len(targets), "department_id": department_id, "effective_from": eff},
            )
            return len(targets)

    def list_shift_assignments(
        self, session: SessionContext | None, *, department_id: int | None = None
    ) -> list[ShiftAssignment]:
        require_permission(session, Permission.ATTENDANCE_VIEW)
        with self._db.connection() as conn:
            return self._shift_assigns.list_current(conn, department_id=department_id)

    def get_current_shift(
        self, session: SessionContext | None, employee_id: int
    ) -> Shift | None:
        require_permission(session, Permission.ATTENDANCE_VIEW)
        with self._db.connection() as conn:
            return self._shift_assigns.get_current_shift(conn, employee_id)

    # ------------------------------------------------------------------
    # Holiday Master
    # ------------------------------------------------------------------

    def list_holidays(
        self, session: SessionContext | None, *, active_only: bool | None = None
    ) -> list[Holiday]:
        require_permission(session, Permission.ATTENDANCE_VIEW)
        with self._db.connection() as conn:
            return self._holidays.list_all(conn, active_only=active_only)

    def create_holiday(
        self,
        session: SessionContext | None,
        *,
        name: str,
        holiday_date: str,
        holiday_type: str,
        remarks: str = "",
        is_active: bool = True,
    ) -> Holiday:
        actor = require_permission(session, Permission.OVERTIME_APPROVE)
        clean_name = name.strip()
        if not clean_name:
            raise ValidationError("Holiday name is required.")
        iso_date = _validate_iso_date(holiday_date, "Holiday Date")
        if holiday_type not in HOLIDAY_TYPES:
            raise ValidationError(f"Holiday type must be one of: {', '.join(HOLIDAY_TYPES)}.")
        now = utc_now_iso()
        try:
            with self._db.transaction() as conn:
                hid = self._holidays.create(
                    conn,
                    name=clean_name,
                    holiday_date=iso_date,
                    holiday_type=holiday_type,
                    remarks=remarks.strip(),
                    is_active=is_active,
                    created_by=actor.user.id,
                    now=now,
                )
                self._audit.log(
                    conn,
                    action="HOLIDAY_CREATED",
                    actor_user_id=actor.user.id,
                    actor_username=actor.user.username,
                    entity_type="holiday",
                    entity_id=iso_date,
                    details={"name": clean_name, "type": holiday_type},
                )
                created = self._holidays.get_by_id(conn, hid)
                assert created is not None
                return created
        except sqlite3.IntegrityError as exc:
            raise ConflictError(f"Holiday '{clean_name}' on {iso_date} already exists.") from exc

    def update_holiday(
        self,
        session: SessionContext | None,
        holiday_id: int,
        *,
        name: str,
        holiday_date: str,
        holiday_type: str,
        remarks: str = "",
        is_active: bool = True,
    ) -> Holiday:
        actor = require_permission(session, Permission.OVERTIME_APPROVE)
        clean_name = name.strip()
        if not clean_name:
            raise ValidationError("Holiday name is required.")
        iso_date = _validate_iso_date(holiday_date, "Holiday Date")
        if holiday_type not in HOLIDAY_TYPES:
            raise ValidationError(f"Holiday type must be one of: {', '.join(HOLIDAY_TYPES)}.")
        now = utc_now_iso()
        try:
            with self._db.transaction() as conn:
                existing = self._holidays.get_by_id(conn, holiday_id)
                if not existing:
                    raise NotFoundError("Holiday not found.")
                self._holidays.update(
                    conn,
                    holiday_id=holiday_id,
                    name=clean_name,
                    holiday_date=iso_date,
                    holiday_type=holiday_type,
                    remarks=remarks.strip(),
                    is_active=is_active,
                    updated_at=now,
                )
                self._audit.log(
                    conn,
                    action="HOLIDAY_UPDATED",
                    actor_user_id=actor.user.id,
                    actor_username=actor.user.username,
                    entity_type="holiday",
                    entity_id=iso_date,
                    details={"name": clean_name, "type": holiday_type, "is_active": is_active},
                )
                updated = self._holidays.get_by_id(conn, holiday_id)
                assert updated is not None
                return updated
        except sqlite3.IntegrityError as exc:
            raise ConflictError(f"Holiday '{clean_name}' on {iso_date} already exists.") from exc

    # ------------------------------------------------------------------
    # Leave Register (basic recording & approval, no accrual/balance engine)
    # ------------------------------------------------------------------

    def record_leave(
        self,
        session: SessionContext | None,
        *,
        employee_id: int,
        leave_date: str,
        leave_type: str,
        num_days: str | float,
        reason: str,
    ) -> LeaveRecord:
        actor = require_permission(session, Permission.ATTENDANCE_MANAGE)
        iso_date = _validate_iso_date(leave_date, "Leave Date")
        if leave_type not in LEAVE_TYPES:
            raise ValidationError(f"Leave type must be one of: {', '.join(LEAVE_TYPES)}.")
        try:
            days_dec = Decimal(str(num_days).strip())
        except InvalidOperation as exc:
            raise ValidationError("Number of days must be a valid positive number.") from exc
        if days_dec <= 0 or days_dec > 31:
            raise ValidationError("Number of days must be between 0.5 and 31.")
        clean_reason = reason.strip()
        if not clean_reason:
            raise ValidationError("Reason for leave is required.")
        days_str = f"{days_dec.normalize():f}"
        now = utc_now_iso()

        with self._db.transaction() as conn:
            emp = self._employees.get_by_id(conn, employee_id)
            if not emp:
                raise NotFoundError("Employee not found.")
            code = self._leaves.allocate_code(conn, LEAVE_CODE_PREFIX)
            lid = self._leaves.create(
                conn,
                leave_code=code,
                employee_id=employee_id,
                leave_date=iso_date,
                leave_type=leave_type,
                num_days=days_str,
                reason=clean_reason,
                requested_by=actor.user.id,
                now=now,
            )
            self._audit.log(
                conn,
                action="LEAVE_RECORDED",
                actor_user_id=actor.user.id,
                actor_username=actor.user.username,
                entity_type="leave",
                entity_id=code,
                details={
                    "emp_code": emp.emp_code,
                    "leave_date": iso_date,
                    "leave_type": leave_type,
                    "num_days": days_str,
                },
            )
            rec = self._leaves.get_by_id(conn, lid)
            assert rec is not None
            return rec

    def decide_leave(
        self,
        session: SessionContext | None,
        leave_id: int,
        *,
        approve: bool,
        decision_remarks: str = "",
    ) -> LeaveRecord:
        actor = require_permission(session, Permission.OVERTIME_APPROVE)
        new_status = "Approved" if approve else "Rejected"
        now = utc_now_iso()
        with self._db.transaction() as conn:
            rec = self._leaves.get_by_id(conn, leave_id)
            if not rec:
                raise NotFoundError("Leave record not found.")
            if rec.approval_status != "Pending":
                raise ValidationError(f"Only Pending leave requests can be decided (current: {rec.approval_status}).")
            self._leaves.set_decision(
                conn,
                leave_id=leave_id,
                approval_status=new_status,
                approved_by=actor.user.id,
                decision_remarks=decision_remarks.strip(),
                now=now,
            )
            self._audit.log(
                conn,
                action=f"LEAVE_{new_status.upper()}",
                actor_user_id=actor.user.id,
                actor_username=actor.user.username,
                entity_type="leave",
                entity_id=rec.leave_code,
                details={"emp_code": rec.emp_code, "remarks": decision_remarks.strip()},
            )
            updated = self._leaves.get_by_id(conn, leave_id)
            assert updated is not None
            return updated

    def list_leaves(
        self,
        session: SessionContext | None,
        *,
        date_from: str = "",
        date_to: str = "",
        department_id: int | None = None,
        employee_id: int | None = None,
        approval_status: str = "",
        search: str = "",
    ) -> list[LeaveRecord]:
        require_permission(session, Permission.ATTENDANCE_VIEW)
        with self._db.connection() as conn:
            return self._leaves.list_records(
                conn,
                date_from=date_from.strip(),
                date_to=date_to.strip(),
                department_id=department_id,
                employee_id=employee_id,
                approval_status=approval_status.strip(),
                search=search.strip(),
            )

    # ------------------------------------------------------------------
    # Attendance Entry, Bulk Entry, Editing, History & Approval
    # ------------------------------------------------------------------

    def _compute_and_build_kwargs(
        self,
        conn: sqlite3.Connection,
        *,
        employee_id: int,
        attendance_date: str,
        shift_id: int,
        in_time: str,
        out_time: str,
        break_override_minutes: int | None,
        explicit_status: str | None,
    ) -> tuple[dict[str, Any], Shift]:
        settings = self._settings.get(conn)
        shift = self._shifts.get_by_id(conn, shift_id)
        if not shift:
            raise NotFoundError("Shift not found.")
        is_hol = self._holidays.is_holiday(conn, attendance_date) is not None
        is_wo = _weekday_name(attendance_date) in settings.weekly_off_days
        grace = shift.grace_period_minutes if shift.grace_period_minutes > 0 else settings.grace_period_minutes
        calc = calculate_attendance(
            attendance_date_str=attendance_date,
            shift_start_str=shift.start_time,
            shift_end_str=shift.end_time,
            shift_break_minutes=shift.break_minutes,
            shift_expected_net_minutes=shift.total_working_minutes,
            shift_grace_minutes=grace,
            is_overnight=shift.is_overnight,
            in_time_str=in_time,
            out_time_str=out_time,
            break_override_minutes=break_override_minutes,
            settings_full_day_minutes=settings.full_day_minutes,
            settings_half_day_minutes=settings.half_day_minutes,
            is_holiday=is_hol,
            is_weekly_off=is_wo,
            explicit_status=explicit_status or None,
        )
        return (
            {
                "in_time": calc.in_time,
                "out_time": calc.out_time,
                "break_minutes": calc.break_minutes,
                "gross_minutes": calc.gross_minutes,
                "net_minutes": calc.net_minutes,
                "late_minutes": calc.late_minutes,
                "early_departure_minutes": calc.early_departure_minutes,
                "shortage_minutes": calc.shortage_minutes,
                "extra_minutes": calc.extra_minutes,
                "status": calc.suggested_status,
                "is_missing_punch": calc.is_missing_punch,
                "is_holiday": is_hol,
                "is_weekly_off": is_wo,
            },
            shift,
        )

    def record_attendance(
        self,
        session: SessionContext | None,
        *,
        employee_id: int,
        attendance_date: str,
        shift_id: int | None = None,
        in_time: str = "",
        out_time: str = "",
        break_minutes: int | None = None,
        status: str | None = None,
        remarks: str = "",
        source: str = "MANUAL",
    ) -> AttendanceRecord:
        actor = require_permission(session, Permission.ATTENDANCE_MANAGE)
        iso_date = _validate_iso_date(attendance_date, "Attendance Date")
        if status and status not in ATTENDANCE_STATUSES:
            raise ValidationError(f"Attendance status must be one of: {', '.join(ATTENDANCE_STATUSES)}.")
        now = utc_now_iso()

        with self._db.transaction() as conn:
            emp = self._employees.get_by_id(conn, employee_id)
            if not emp:
                raise NotFoundError("Employee not found.")
            resolved_shift_id = shift_id
            if resolved_shift_id is None:
                assigned = self._shift_assigns.get_current_shift(conn, employee_id)
                if assigned:
                    resolved_shift_id = assigned.id
                else:
                    raise ValidationError(
                        f"No shift selected or assigned for {emp.emp_code} ({emp.full_name})."
                    )
            if self._attendance.find_existing(conn, employee_id, iso_date, resolved_shift_id):
                raise ConflictError(
                    f"Attendance already exists for {emp.emp_code} on {iso_date} for this shift."
                )
            calc_kw, shift = self._compute_and_build_kwargs(
                conn,
                employee_id=employee_id,
                attendance_date=iso_date,
                shift_id=resolved_shift_id,
                in_time=in_time,
                out_time=out_time,
                break_override_minutes=break_minutes,
                explicit_status=status,
            )
            att_id = self._attendance.create(
                conn,
                employee_id=employee_id,
                attendance_date=iso_date,
                shift_id=resolved_shift_id,
                source=source,
                remarks=remarks.strip(),
                created_by=actor.user.id,
                now=now,
                **calc_kw,
            )
            self._attendance.add_history(
                conn,
                attendance_id=att_id,
                event_type="CREATED",
                summary=f"Recorded {calc_kw['status']} ({source}) for {shift.shift_code}",
                changes={
                    "in_time": calc_kw["in_time"],
                    "out_time": calc_kw["out_time"],
                    "status": calc_kw["status"],
                    "net_minutes": calc_kw["net_minutes"],
                },
                actor_user_id=actor.user.id,
                actor_username=actor.user.username,
                now=now,
            )
            self._audit.log(
                conn,
                action="ATTENDANCE_RECORDED",
                actor_user_id=actor.user.id,
                actor_username=actor.user.username,
                entity_type="attendance",
                entity_id=f"{emp.emp_code}:{iso_date}",
                details={"shift": shift.shift_code, "status": calc_kw["status"], "source": source},
            )
            rec = self._attendance.get_by_id(conn, att_id)
            assert rec is not None
            return rec

    def record_bulk_attendance(
        self,
        session: SessionContext | None,
        *,
        attendance_date: str,
        shift_id: int,
        status: str,
        department_id: int | None = None,
        employee_ids: list[int] | None = None,
        in_time: str = "",
        out_time: str = "",
        remarks: str = "",
    ) -> tuple[int, int]:
        """Record attendance for multiple employees atomically. Returns (created, skipped_duplicates)."""
        actor = require_permission(session, Permission.ATTENDANCE_MANAGE)
        iso_date = _validate_iso_date(attendance_date, "Attendance Date")
        if status not in ATTENDANCE_STATUSES:
            raise ValidationError(f"Attendance status must be one of: {', '.join(ATTENDANCE_STATUSES)}.")
        now = utc_now_iso()
        created = 0
        skipped = 0

        with self._db.transaction() as conn:
            shift = self._shifts.get_by_id(conn, shift_id)
            if not shift:
                raise NotFoundError("Shift not found.")
            if employee_ids is not None:
                targets = []
                for eid in employee_ids:
                    e = self._employees.get_by_id(conn, eid)
                    if e and e.is_active:
                        targets.append(e)
            else:
                targets = self._employees.list_for_report(
                    conn, department_id=department_id, is_active=True
                )
            if not targets:
                raise ValidationError("No active employees match the selection.")

            for emp in targets:
                if self._attendance.find_existing(conn, emp.id, iso_date, shift_id):
                    skipped += 1
                    continue
                calc_kw, _ = self._compute_and_build_kwargs(
                    conn,
                    employee_id=emp.id,
                    attendance_date=iso_date,
                    shift_id=shift_id,
                    in_time=in_time,
                    out_time=out_time,
                    break_override_minutes=None,
                    explicit_status=status,
                )
                att_id = self._attendance.create(
                    conn,
                    employee_id=emp.id,
                    attendance_date=iso_date,
                    shift_id=shift_id,
                    source="BULK",
                    remarks=remarks.strip(),
                    created_by=actor.user.id,
                    now=now,
                    **calc_kw,
                )
                self._attendance.add_history(
                    conn,
                    attendance_id=att_id,
                    event_type="CREATED",
                    summary=f"Bulk entry: {calc_kw['status']} ({shift.shift_code})",
                    changes={"status": calc_kw["status"], "in_time": calc_kw["in_time"], "out_time": calc_kw["out_time"]},
                    actor_user_id=actor.user.id,
                    actor_username=actor.user.username,
                    now=now,
                )
                created += 1

            self._audit.log(
                conn,
                action="ATTENDANCE_BULK_RECORDED",
                actor_user_id=actor.user.id,
                actor_username=actor.user.username,
                entity_type="attendance",
                entity_id=iso_date,
                details={
                    "shift": shift.shift_code,
                    "status": status,
                    "department_id": department_id,
                    "created": created,
                    "skipped_duplicates": skipped,
                },
            )
        return created, skipped

    def update_attendance(
        self,
        session: SessionContext | None,
        attendance_id: int,
        *,
        in_time: str = "",
        out_time: str = "",
        break_minutes: int | None = None,
        status: str | None = None,
        remarks: str = "",
    ) -> AttendanceRecord:
        actor = require_permission(session, Permission.ATTENDANCE_MANAGE)
        if status and status not in ATTENDANCE_STATUSES:
            raise ValidationError(f"Attendance status must be one of: {', '.join(ATTENDANCE_STATUSES)}.")
        now = utc_now_iso()

        with self._db.transaction() as conn:
            old = self._attendance.get_by_id(conn, attendance_id)
            if not old:
                raise NotFoundError("Attendance record not found.")
            calc_kw, _ = self._compute_and_build_kwargs(
                conn,
                employee_id=old.employee_id,
                attendance_date=old.attendance_date,
                shift_id=old.shift_id,
                in_time=in_time,
                out_time=out_time,
                break_override_minutes=break_minutes,
                explicit_status=status,
            )
            self._attendance.update(
                conn,
                attendance_id,
                remarks=remarks.strip(),
                now=now,
                **calc_kw,
            )
            diffs: dict[str, Any] = {}
            for field, new_val in (
                ("in_time", calc_kw["in_time"]),
                ("out_time", calc_kw["out_time"]),
                ("break_minutes", calc_kw["break_minutes"]),
                ("net_minutes", calc_kw["net_minutes"]),
                ("status", calc_kw["status"]),
                ("remarks", remarks.strip()),
            ):
                old_val = getattr(old, field)
                if old_val != new_val:
                    diffs[field] = {"from": old_val, "to": new_val}
            self._attendance.add_history(
                conn,
                attendance_id=attendance_id,
                event_type="CORRECTED",
                summary=f"Manual correction ({len(diffs)} field(s) changed); reset to Pending approval",
                changes=diffs,
                actor_user_id=actor.user.id,
                actor_username=actor.user.username,
                now=now,
            )
            self._audit.log(
                conn,
                action="ATTENDANCE_CORRECTED",
                actor_user_id=actor.user.id,
                actor_username=actor.user.username,
                entity_type="attendance",
                entity_id=f"{old.emp_code}:{old.attendance_date}",
                details={"changes": diffs},
            )
            updated = self._attendance.get_by_id(conn, attendance_id)
            assert updated is not None
            return updated

    def approve_attendance(
        self, session: SessionContext | None, attendance_ids: list[int]
    ) -> int:
        actor = require_permission(session, Permission.OVERTIME_APPROVE)
        if not attendance_ids:
            return 0
        now = utc_now_iso()
        count = 0
        with self._db.transaction() as conn:
            for att_id in attendance_ids:
                rec = self._attendance.get_by_id(conn, att_id)
                if not rec or rec.approval_status == "Approved":
                    continue
                self._attendance.approve(conn, att_id, actor.user.id, now)
                self._attendance.add_history(
                    conn,
                    attendance_id=att_id,
                    event_type="APPROVED",
                    summary="Attendance approved",
                    changes={"approval_status": {"from": rec.approval_status, "to": "Approved"}},
                    actor_user_id=actor.user.id,
                    actor_username=actor.user.username,
                    now=now,
                )
                count += 1
            self._audit.log(
                conn,
                action="ATTENDANCE_APPROVED",
                actor_user_id=actor.user.id,
                actor_username=actor.user.username,
                entity_type="attendance",
                entity_id=f"batch:{count}",
                details={"approved_count": count, "ids": attendance_ids[:25]},
            )
        return count

    def query_attendance(
        self,
        session: SessionContext | None,
        *,
        date_from: str = "",
        date_to: str = "",
        department_id: int | None = None,
        employee_id: int | None = None,
        status: str = "",
        approval_status: str = "",
        late_only: bool = False,
        early_only: bool = False,
        missing_punch_only: bool = False,
        holiday_only: bool = False,
        weekly_off_only: bool = False,
        search: str = "",
        limit: int = 500,
        offset: int = 0,
    ) -> tuple[list[AttendanceRecord], int]:
        require_permission(session, Permission.ATTENDANCE_VIEW)
        with self._db.connection() as conn:
            return self._attendance.query(
                conn,
                date_from=date_from.strip(),
                date_to=date_to.strip(),
                department_id=department_id,
                employee_id=employee_id,
                status=status.strip(),
                approval_status=approval_status.strip(),
                late_only=late_only,
                early_only=early_only,
                missing_punch_only=missing_punch_only,
                holiday_only=holiday_only,
                weekly_off_only=weekly_off_only,
                search=search.strip(),
                limit=limit,
                offset=offset,
            )

    def get_attendance_history(
        self, session: SessionContext | None, attendance_id: int
    ) -> list[AttendanceHistoryEntry]:
        require_permission(session, Permission.ATTENDANCE_VIEW)
        with self._db.connection() as conn:
            return self._attendance.list_history(conn, attendance_id)

    def apply_grid_code(
        self,
        session: SessionContext | None,
        *,
        employee_id: int,
        attendance_date: str,
        code: str,
        shift_id: int | None = None,
        ot_hours: str | float = 2.0,
        auto_approve_ot: bool = False,
    ) -> str:
        """Apply Excel-style quick code for an employee/day cell.

        Codes:
            P  -> Present
            A  -> Absent
            H  -> Half Day
            O  -> Overtime (ensures Present if missing + creates OT record if none exists for that date)
            WO -> Weekly Off
            HD -> Holiday
            L  -> Leave
            W  -> Work From Home
        Returns the normalized saved code string.
        """
        require_permission(session, Permission.ATTENDANCE_MANAGE)
        iso_date = _validate_iso_date(attendance_date, "Attendance Date")
        norm = code.strip().upper()
        code_to_status = {
            "P": "Present",
            "A": "Absent",
            "H": "Half Day",
            "WO": "Weekly Off",
            "HD": "Holiday",
            "L": "Leave",
            "W": "Work From Home",
        }
        if norm != "O" and norm not in code_to_status:
            raise ValidationError(
                f"Invalid code '{code}'. Use: P (Present), A (Absent), H (Half Day), "
                "O (Overtime), WO (Weekly Off), HD (Holiday), L (Leave), or W (WFH)."
            )

        # Resolve shift: explicit -> employee assigned -> first active shift
        resolved_shift_id = shift_id
        with self._db.connection() as conn:
            existing_rows, _ = self._attendance.query(
                conn, date_from=iso_date, date_to=iso_date, employee_id=employee_id, limit=10
            )
            existing = existing_rows[0] if existing_rows else None
            if existing is not None:
                resolved_shift_id = existing.shift_id
            elif resolved_shift_id is None:
                assigned = self._shift_assigns.get_current_shift(conn, employee_id)
                if assigned:
                    resolved_shift_id = assigned.id
                else:
                    shs = self._shifts.list_all(conn, active_only=True)
                    if not shs:
                        raise ValidationError(
                            "No active shift exists yet. Create a shift under Shift Master first."
                        )
                    resolved_shift_id = shs[0].id

            existing_ot = self._overtime.list_records(
                conn, date_from=iso_date, date_to=iso_date, employee_id=employee_id
            )

        if norm == "O":
            try:
                hrs = Decimal(str(ot_hours).strip())
            except InvalidOperation as exc:
                raise ValidationError("OT hours must be a positive number.") from exc
            ot_minutes = int((hrs * Decimal("60")).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
            if ot_minutes <= 0:
                raise ValidationError("OT hours must be greater than zero.")

            # Ensure attendance row exists (defaulting to Present if blank)
            if existing is None:
                self.record_attendance(
                    session,
                    employee_id=employee_id,
                    attendance_date=iso_date,
                    shift_id=resolved_shift_id,
                    status="Present",
                    remarks="Marked via Attendance Overview (O)",
                    source="MANUAL",
                )
            elif existing.status == "Absent":
                self.update_attendance(
                    session,
                    existing.id,
                    status="Present",
                    remarks="Updated via Attendance Overview (O)",
                )

            # Create OT entry only if one doesn't already exist on that date
            if not existing_ot:
                ot_type = "Normal Day"
                if existing and existing.status == "Weekly Off":
                    ot_type = "Weekly Off"
                elif existing and existing.status == "Holiday":
                    ot_type = "Holiday"
                ot_rec = self.record_overtime(
                    session,
                    employee_id=employee_id,
                    ot_date=iso_date,
                    ot_type=ot_type,
                    regular_minutes=0,
                    ot_minutes=ot_minutes,
                    reason="Manual grid entry (O)",
                )
                if auto_approve_ot and session is not None and session.has_permission(Permission.OVERTIME_APPROVE):
                    self.approve_overtime(session, ot_rec.id, "Auto-approved from Attendance Overview")
            return "O"

        target_status = code_to_status[norm]
        if existing is None:
            self.record_attendance(
                session,
                employee_id=employee_id,
                attendance_date=iso_date,
                shift_id=resolved_shift_id,
                status=target_status,
                remarks=f"Grid entry ({norm})",
                source="MANUAL",
            )
        else:
            self.update_attendance(
                session,
                existing.id,
                in_time=existing.in_time,
                out_time=existing.out_time,
                status=target_status,
                remarks=f"Grid entry ({norm})",
            )
        return norm

    def get_monthly_grid(
        self,
        session: SessionContext | None,
        *,
        year: int,
        month: int,
        department_id: int | None = None,
        search: str = "",
    ) -> tuple[list[Employee], dict[tuple[int, int], tuple[str, str]], dict[tuple[int, int], int]]:
        """Return (employees, att_map[(emp_id, day)]=(status, tooltip), ot_map[(emp_id, day)]=ot_minutes)."""
        require_permission(session, Permission.ATTENDANCE_VIEW)
        last_day = calendar.monthrange(year, month)[1]
        d_from = f"{year:04d}-{month:02d}-01"
        d_to = f"{year:04d}-{month:02d}-{last_day:02d}"

        with self._db.connection() as conn:
            emps, _ = self._employees.query(
                conn,
                EmployeeFilter(
                    search=search.strip(),
                    department_id=department_id,
                    status="Active",
                    limit=10000,
                    offset=0,
                ),
            )
            att_rows, _ = self._attendance.query(
                conn, date_from=d_from, date_to=d_to, department_id=department_id, limit=50000
            )
            ot_rows = self._overtime.list_records(
                conn, date_from=d_from, date_to=d_to, department_id=department_id
            )

        att_map: dict[tuple[int, int], tuple[str, str]] = {}
        for r in att_rows:
            day = int(r.attendance_date.split("-")[2])
            att_map[(r.employee_id, day)] = (r.status, r.remarks or r.status)

        ot_map: dict[tuple[int, int], int] = {}
        for o in ot_rows:
            if o.status == "Rejected":
                continue
            day = int(o.ot_date.split("-")[2])
            key = (o.employee_id, day)
            ot_map[key] = ot_map.get(key, 0) + o.ot_minutes

        return emps, att_map, ot_map

    # ------------------------------------------------------------------
    # Overtime Management (Only Approved OT eligible for Phase 5 payroll)
    # ------------------------------------------------------------------

    def record_overtime(
        self,
        session: SessionContext | None,
        *,
        employee_id: int,
        ot_date: str,
        ot_type: str,
        regular_minutes: int,
        ot_minutes: int,
        reason: str,
        rate_paise_per_hr: int | None = None,
        remarks: str = "",
    ) -> OvertimeRecord:
        actor = require_permission(session, Permission.ATTENDANCE_MANAGE)
        iso_date = _validate_iso_date(ot_date, "Overtime Date")
        if ot_type not in OT_TYPES:
            raise ValidationError(f"OT type must be one of: {', '.join(OT_TYPES)}.")
        if ot_minutes <= 0:
            raise ValidationError("Overtime duration must be greater than zero minutes.")
        if regular_minutes < 0:
            raise ValidationError("Regular working minutes cannot be negative.")
        clean_reason = reason.strip()
        if not clean_reason:
            raise ValidationError("Overtime reason is required.")
        now = utc_now_iso()

        with self._db.transaction() as conn:
            emp = self._employees.get_by_id(conn, employee_id)
            if not emp:
                raise NotFoundError("Employee not found.")
            settings = self._settings.get(conn)
            if rate_paise_per_hr is None:
                if ot_type == "Weekly Off":
                    resolved_rate = settings.ot_rate_weekly_off_paise
                elif ot_type == "Holiday":
                    resolved_rate = settings.ot_rate_holiday_paise
                else:
                    resolved_rate = settings.ot_rate_normal_paise
            else:
                if rate_paise_per_hr < 0:
                    raise ValidationError("Overtime rate cannot be negative.")
                resolved_rate = int(rate_paise_per_hr)

            amount_paise = calc_ot_amount_paise(int(ot_minutes), resolved_rate)
            code = self._overtime.allocate_code(conn, OT_CODE_PREFIX)
            ot_id = self._overtime.create(
                conn,
                ot_code=code,
                employee_id=employee_id,
                ot_date=iso_date,
                ot_type=ot_type,
                regular_minutes=int(regular_minutes),
                ot_minutes=int(ot_minutes),
                rate_paise_per_hr=resolved_rate,
                amount_paise=amount_paise,
                reason=clean_reason,
                remarks=remarks.strip(),
                requested_by=actor.user.id,
                now=now,
            )
            self._audit.log(
                conn,
                action="OVERTIME_RECORDED",
                actor_user_id=actor.user.id,
                actor_username=actor.user.username,
                entity_type="overtime",
                entity_id=code,
                details={
                    "emp_code": emp.emp_code,
                    "ot_date": iso_date,
                    "ot_type": ot_type,
                    "ot_minutes": int(ot_minutes),
                    "rate_paise_per_hr": resolved_rate,
                    "amount_paise": amount_paise,
                },
            )
            rec = self._overtime.get_by_id(conn, ot_id)
            assert rec is not None
            return rec

    def _transition_overtime(
        self,
        session: SessionContext | None,
        ot_id: int,
        *,
        allowed_from: tuple[str, ...],
        target_status: str,
        action_name: str,
        decision_remarks: str,
    ) -> OvertimeRecord:
        actor = require_permission(session, Permission.OVERTIME_APPROVE)
        now = utc_now_iso()
        with self._db.transaction() as conn:
            rec = self._overtime.get_by_id(conn, ot_id)
            if not rec:
                raise NotFoundError("Overtime record not found.")
            if rec.status not in allowed_from:
                raise ValidationError(
                    f"Cannot mark {rec.ot_code} as '{target_status}' from current status '{rec.status}'."
                )
            self._overtime.set_status(
                conn,
                ot_id=ot_id,
                status=target_status,
                approved_by=actor.user.id if target_status in ("Approved", "Rejected") else None,
                decision_remarks=decision_remarks.strip(),
                now=now,
            )
            self._audit.log(
                conn,
                action=action_name,
                actor_user_id=actor.user.id,
                actor_username=actor.user.username,
                entity_type="overtime",
                entity_id=rec.ot_code,
                details={"from": rec.status, "to": target_status, "remarks": decision_remarks.strip()},
            )
            updated = self._overtime.get_by_id(conn, ot_id)
            assert updated is not None
            return updated

    def approve_overtime(
        self, session: SessionContext | None, ot_id: int, decision_remarks: str = ""
    ) -> OvertimeRecord:
        return self._transition_overtime(
            session,
            ot_id,
            allowed_from=("Pending",),
            target_status="Approved",
            action_name="OVERTIME_APPROVED",
            decision_remarks=decision_remarks,
        )

    def reject_overtime(
        self, session: SessionContext | None, ot_id: int, decision_remarks: str = ""
    ) -> OvertimeRecord:
        return self._transition_overtime(
            session,
            ot_id,
            allowed_from=("Pending",),
            target_status="Rejected",
            action_name="OVERTIME_REJECTED",
            decision_remarks=decision_remarks,
        )

    def mark_overtime_paid(
        self, session: SessionContext | None, ot_id: int, decision_remarks: str = ""
    ) -> OvertimeRecord:
        return self._transition_overtime(
            session,
            ot_id,
            allowed_from=("Approved",),
            target_status="Paid",
            action_name="OVERTIME_MARKED_PAID",
            decision_remarks=decision_remarks,
        )

    def list_overtime(
        self,
        session: SessionContext | None,
        *,
        date_from: str = "",
        date_to: str = "",
        department_id: int | None = None,
        employee_id: int | None = None,
        status: str = "",
        search: str = "",
    ) -> list[OvertimeRecord]:
        require_permission(session, Permission.ATTENDANCE_VIEW)
        with self._db.connection() as conn:
            return self._overtime.list_records(
                conn,
                date_from=date_from.strip(),
                date_to=date_to.strip(),
                department_id=department_id,
                employee_id=employee_id,
                status=status.strip(),
                search=search.strip(),
            )

    def list_payroll_eligible_overtime(
        self,
        session: SessionContext | None,
        *,
        date_from: str,
        date_to: str,
        employee_id: int | None = None,
    ) -> list[OvertimeRecord]:
        """Return ONLY Approved overtime records eligible for Phase 5 payroll calculations."""
        return self.list_overtime(
            session,
            date_from=date_from,
            date_to=date_to,
            employee_id=employee_id,
            status="Approved",
        )
