"""Phase 5 Payroll Service: settings, statutory config, recovery schedules, calculation, validation & workflow."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
import sqlite3
from typing import Any

from payroll_pro.config import ADV_SCHEDULE_PREFIX, PAYROLL_RUN_PREFIX, RECOVERY_CODE_PREFIX
from payroll_pro.database.connection import DatabaseManager
from payroll_pro.database.repositories_phase2 import DepartmentRepository, EmployeeRepository, PaymentModeRepository
from payroll_pro.database.repositories_phase3 import AdvanceRecoveryRepository, AdvanceRepository, SalaryRevisionRepository, SalaryStructureRepository
from payroll_pro.database.repositories_phase4 import AttendanceRepository, AttendanceSettingsRepository, HolidayRepository, LeaveRepository, OvertimeRepository
from payroll_pro.database.repositories_phase5 import AdvanceScheduleRepository, PayrollRepository, PayrollSettingsRepository, PayrollStatutoryRepository
from payroll_pro.exceptions import ConflictError, NotFoundError, ValidationError
from payroll_pro.models import (
    AdvanceRecoverySchedule,
    PayrollHistoryEntry,
    PayrollRecord,
    PayrollRun,
    PayrollSettings,
    PayrollStatutoryConfig,
    PayrollStatutoryHistoryEntry,
    PayrollValidationIssue,
    SessionContext,
)
from payroll_pro.money import format_inr, parse_decimal_string, to_paise
from payroll_pro.security.permissions import Permission, require_permission
from payroll_pro.services.audit_service import AuditService
from payroll_pro.services.payroll_engine import (
    apply_rounding,
    calc_lop_deduction_paise,
    compute_active_window,
    compute_divisor,
    compute_statutory,
    format_days,
    period_bounds,
)
from payroll_pro.time_utils import utc_now_iso

CALC_METHODS = ("CALENDAR_DAYS", "FIXED_DAYS", "WORKING_DAYS")
ROUNDING_MODES = ("NONE", "NEAREST_RUPEE", "ROUND_UP", "ROUND_DOWN")
STAT_RULE_CODES = ("PF", "ESI", "PT")
STAT_BASES = ("BASIC", "GROSS", "FIXED")


class PayrollService:
    """Orchestrates monthly payroll generation, validations, statutory rules, schedules, and approvals."""

    def __init__(
        self,
        db: DatabaseManager,
        audit_service: AuditService,
    ) -> None:
        self._db = db
        self._audit = audit_service
        self._settings = PayrollSettingsRepository()
        self._stat = PayrollStatutoryRepository()
        self._schedules = AdvanceScheduleRepository()
        self._payroll = PayrollRepository()
        self._depts = DepartmentRepository()
        self._employees = EmployeeRepository()
        self._modes = PaymentModeRepository()
        self._structures = SalaryStructureRepository()
        self._revisions = SalaryRevisionRepository()
        self._advances = AdvanceRepository()
        self._recoveries = AdvanceRecoveryRepository()
        self._att_settings = AttendanceSettingsRepository()
        self._holidays = HolidayRepository()
        self._attendance = AttendanceRepository()
        self._overtime = OvertimeRepository()
        self._leaves = LeaveRepository()

    # ------------------------------------------------------------------
    # Payroll Settings (Admin-only write)
    # ------------------------------------------------------------------
    def get_settings(self, session: SessionContext | None) -> PayrollSettings:
        require_permission(session, Permission.PAYROLL_VIEW)
        with self._db.connection() as conn:
            return self._settings.get(conn)

    def update_settings(
        self,
        session: SessionContext | None,
        *,
        payroll_month: int,
        payroll_year: int,
        calc_method: str,
        standard_working_days: int,
        rounding_mode: str,
        cutoff_day: int,
        default_payment_mode_id: int | None,
        require_approval: bool,
        auto_include_approved_ot: bool,
        auto_apply_advance_schedule: bool,
    ) -> PayrollSettings:
        actor = require_permission(session, Permission.PAYROLL_SETTINGS_MANAGE)
        if not (1 <= int(payroll_month) <= 12):
            raise ValidationError("Payroll month must be between 1 and 12.")
        if not (2000 <= int(payroll_year) <= 2100):
            raise ValidationError("Payroll year must be between 2000 and 2100.")
        method = calc_method.strip().upper()
        if method not in CALC_METHODS:
            raise ValidationError(f"Calculation method must be one of: {', '.join(CALC_METHODS)}.")
        if method == "FIXED_DAYS" and not (1 <= int(standard_working_days) <= 31):
            raise ValidationError("Standard monthly working days must be 1–31 when using FIXED_DAYS.")
        rmode = rounding_mode.strip().upper()
        if rmode not in ROUNDING_MODES:
            raise ValidationError(f"Rounding mode must be one of: {', '.join(ROUNDING_MODES)}.")
        if not (0 <= int(cutoff_day) <= 31):
            raise ValidationError("Cut-off day must be between 0 (disabled) and 31.")

        now = utc_now_iso()
        with self._db.transaction() as conn:
            if default_payment_mode_id is not None:
                pm = self._modes.get_by_id(conn, default_payment_mode_id)
                if pm is None or not pm.is_active:
                    raise ValidationError("Select an active default payment mode.")
            self._settings.update(
                conn,
                payroll_month=int(payroll_month),
                payroll_year=int(payroll_year),
                calc_method=method,
                standard_working_days=int(standard_working_days),
                rounding_mode=rmode,
                cutoff_day=int(cutoff_day),
                default_payment_mode_id=default_payment_mode_id,
                require_approval=bool(require_approval),
                auto_include_approved_ot=bool(auto_include_approved_ot),
                auto_apply_advance_schedule=bool(auto_apply_advance_schedule),
                updated_by=actor.user.id,
                updated_at=now,
            )
            self._audit.log(
                conn,
                action="PAYROLL_SETTINGS_UPDATED",
                actor_user_id=actor.user.id,
                actor_username=actor.user.username,
                entity_type="payroll_settings",
                entity_id=1,
                details={
                    "period": f"{int(payroll_year)}-{int(payroll_month):02d}",
                    "calc_method": method,
                    "rounding_mode": rmode,
                    "standard_working_days": int(standard_working_days),
                },
            )
            return self._settings.get(conn)

    # ------------------------------------------------------------------
    # Configurable Statutory Rules (Employee & Employer Separate)
    # ------------------------------------------------------------------
    def list_statutory_configs(self, session: SessionContext | None) -> list[PayrollStatutoryConfig]:
        require_permission(session, Permission.PAYROLL_VIEW)
        with self._db.connection() as conn:
            return self._stat.list_all(conn)

    def list_statutory_history(self, session: SessionContext | None) -> list[PayrollStatutoryHistoryEntry]:
        require_permission(session, Permission.PAYROLL_VIEW)
        with self._db.connection() as conn:
            return self._stat.list_history(conn)

    def save_statutory_config(
        self,
        session: SessionContext | None,
        *,
        rule_code: str,
        name: str,
        effective_from: str,
        calc_basis: str,
        eligible_categories: list[str],
        wage_ceiling_paise: int,
        employee_rate_percent: str | int | float,
        employer_rate_percent: str | int | float,
        fixed_employee_paise: int,
        fixed_employer_paise: int,
        is_enabled: bool,
    ) -> PayrollStatutoryConfig:
        actor = require_permission(session, Permission.PAYROLL_SETTINGS_MANAGE)
        code = rule_code.strip().upper()
        if code not in STAT_RULE_CODES:
            raise ValidationError(f"Statutory rule code must be one of: {', '.join(STAT_RULE_CODES)}.")
        basis = calc_basis.strip().upper()
        if basis not in STAT_BASES:
            raise ValidationError(f"Calculation basis must be one of: {', '.join(STAT_BASES)}.")
        try:
            eff = date.fromisoformat(effective_from.strip()).isoformat()
        except ValueError as exc:
            raise ValidationError("Effective From must be a valid YYYY-MM-DD date.") from exc
        emp_rate = parse_decimal_string(employee_rate_percent, field_label="Employee Rate (%)")
        er_rate = parse_decimal_string(employer_rate_percent, field_label="Employer Rate (%)")
        if min(int(wage_ceiling_paise), int(fixed_employee_paise), int(fixed_employer_paise)) < 0:
            raise ValidationError("Wage ceiling and fixed amounts cannot be negative.")
        now = utc_now_iso()

        with self._db.transaction() as conn:
            cfg_id = self._stat.upsert(
                conn,
                rule_code=code,
                name=name.strip() or code,
                effective_from=eff,
                calc_basis=basis,
                eligible_categories=eligible_categories,
                wage_ceiling_paise=int(wage_ceiling_paise),
                employee_rate_percent=emp_rate,
                employer_rate_percent=er_rate,
                fixed_employee_paise=int(fixed_employee_paise),
                fixed_employer_paise=int(fixed_employer_paise),
                is_enabled=bool(is_enabled),
                updated_by=actor.user.id,
                now=now,
            )
            snap = {
                "rule_code": code,
                "effective_from": eff,
                "calc_basis": basis,
                "eligible_categories": eligible_categories,
                "wage_ceiling_paise": int(wage_ceiling_paise),
                "employee_rate_percent": emp_rate,
                "employer_rate_percent": er_rate,
                "fixed_employee_paise": int(fixed_employee_paise),
                "fixed_employer_paise": int(fixed_employer_paise),
                "is_enabled": bool(is_enabled),
            }
            self._stat.add_history(
                conn,
                config_id=cfg_id,
                rule_code=code,
                snapshot=snap,
                actor_user_id=actor.user.id,
                actor_username=actor.user.username,
                now=now,
            )
            self._audit.log(
                conn,
                action="PAYROLL_STATUTORY_CONFIG_SAVED",
                actor_user_id=actor.user.id,
                actor_username=actor.user.username,
                entity_type="payroll_statutory_config",
                entity_id=f"{code}:{eff}",
                details=snap,
            )
            saved = self._stat.get_by_id(conn, cfg_id)
            assert saved is not None
            return saved

    # ------------------------------------------------------------------
    # Advance Recovery Schedules
    # ------------------------------------------------------------------
    def list_advance_schedules(
        self, session: SessionContext | None, *, status: str = "", employee_id: int | None = None
    ) -> list[AdvanceRecoverySchedule]:
        require_permission(session, Permission.PAYROLL_VIEW)
        with self._db.connection() as conn:
            return self._schedules.list_all(conn, status=status, employee_id=employee_id)

    def create_advance_schedule(
        self,
        session: SessionContext | None,
        *,
        employee_id: int,
        monthly_amount_rupees: str | int | float,
        effective_from: str,
        remarks: str = "",
    ) -> AdvanceRecoverySchedule:
        actor = require_permission(session, Permission.PAYROLL_PREPARE)
        amt_paise = to_paise(monthly_amount_rupees, field_label="Monthly Recovery Amount", allow_zero=False)
        try:
            eff = date.fromisoformat(effective_from.strip()).isoformat()
        except ValueError as exc:
            raise ValidationError("Effective From must be a valid YYYY-MM-DD date.") from exc
        now = utc_now_iso()
        with self._db.transaction() as conn:
            emp = self._employees.get_by_id(conn, employee_id)
            if not emp:
                raise NotFoundError("Employee not found.")
            _, _, outstanding = self._advances.employee_totals(conn, employee_id)
            if outstanding <= 0:
                raise ValidationError(f"Employee {emp.emp_code} has no outstanding Paid advance balance.")
            code = self._schedules.allocate_code(conn, ADV_SCHEDULE_PREFIX)
            sid = self._schedules.create(
                conn,
                schedule_code=code,
                employee_id=employee_id,
                monthly_amount_paise=amt_paise,
                effective_from=eff,
                remarks=remarks.strip(),
                requested_by=actor.user.id,
                now=now,
            )
            self._audit.log(
                conn,
                action="ADVANCE_SCHEDULE_CREATED",
                actor_user_id=actor.user.id,
                actor_username=actor.user.username,
                entity_type="advance_schedule",
                entity_id=code,
                details={"emp_code": emp.emp_code, "monthly_amount": format_inr(amt_paise), "effective_from": eff},
            )
            created = self._schedules.get_by_id(conn, sid)
            assert created is not None
            return created

    def approve_advance_schedule(
        self, session: SessionContext | None, schedule_id: int, remarks: str = ""
    ) -> AdvanceRecoverySchedule:
        actor = require_permission(session, Permission.PAYROLL_FINALIZE)
        now = utc_now_iso()
        with self._db.transaction() as conn:
            sch = self._schedules.get_by_id(conn, schedule_id)
            if not sch:
                raise NotFoundError("Recovery schedule not found.")
            if sch.status not in ("Pending", "Paused"):
                raise ValidationError(f"Cannot approve schedule from status '{sch.status}'.")
            self._schedules.set_status(
                conn, sched_id=schedule_id, status="Approved",
                approved_by=actor.user.id, remarks=remarks.strip() or None, now=now,
            )
            self._audit.log(
                conn,
                action="ADVANCE_SCHEDULE_APPROVED",
                actor_user_id=actor.user.id,
                actor_username=actor.user.username,
                entity_type="advance_schedule",
                entity_id=sch.schedule_code,
                details={"emp_code": sch.emp_code},
            )
            updated = self._schedules.get_by_id(conn, schedule_id)
            assert updated is not None
            return updated

    def pause_advance_schedule(
        self, session: SessionContext | None, schedule_id: int, remarks: str = ""
    ) -> AdvanceRecoverySchedule:
        actor = require_permission(session, Permission.PAYROLL_FINALIZE)
        now = utc_now_iso()
        with self._db.transaction() as conn:
            sch = self._schedules.get_by_id(conn, schedule_id)
            if not sch:
                raise NotFoundError("Recovery schedule not found.")
            if sch.status != "Approved":
                raise ValidationError("Only Approved schedules can be paused.")
            self._schedules.set_status(
                conn, sched_id=schedule_id, status="Paused",
                approved_by=None, remarks=remarks.strip() or None, now=now,
            )
            updated = self._schedules.get_by_id(conn, schedule_id)
            assert updated is not None
            return updated

    # ------------------------------------------------------------------
    # Monthly Payroll Generation & Recalculation
    # ------------------------------------------------------------------
    def _effective_salary_structure(self, conn: sqlite3.Connection, employee_id: int, as_of_iso: str):
        """Return latest salary structure with effective_date <= as_of_iso (respects revision dates)."""
        history = self._structures.list_history_for_employee(conn, employee_id)
        eligible = [s for s in history if s.effective_date <= as_of_iso]
        if not eligible:
            return None
        eligible.sort(key=lambda s: (s.effective_date, s.id), reverse=True)
        return eligible[0]

    def _compute_run_employees(
        self,
        conn: sqlite3.Connection,
        *,
        run_id: int,
        year: int,
        month: int,
        department_id: int | None,
        employee_ids: list[int] | None,
        settings: PayrollSettings,
        manual_adv_map: dict[int, int] | None,
        now: str,
    ) -> None:
        p_start, p_end, cal_days = period_bounds(year, month)
        p_start_iso = p_start.isoformat()
        p_end_iso = p_end.isoformat()

        att_settings = self._att_settings.get(conn)
        holidays_in_month = {
            h.holiday_date for h in self._holidays.list_all(conn, active_only=True)
            if p_start_iso <= h.holiday_date <= p_end_iso
        }

        sched_wo = 0
        sched_hol = 0
        sched_work = 0
        cur = p_start
        while cur <= p_end:
            c_iso = cur.isoformat()
            if c_iso in holidays_in_month:
                sched_hol += 1
            elif cur.strftime("%A") in att_settings.weekly_off_days:
                sched_wo += 1
            else:
                sched_work += 1
            cur += timedelta(days=1)

        divisor = compute_divisor(
            calc_method=settings.calc_method,
            calendar_days=cal_days,
            scheduled_working_days=sched_work,
            standard_working_days=settings.standard_working_days,
        )

        stat_configs = self._stat.list_all(conn)
        any_stat_enabled = any(c.is_enabled and c.effective_from <= p_end_iso for c in stat_configs)
        if not any_stat_enabled:
            self._payroll.add_validation(
                conn, run_id=run_id, employee_id=None, emp_code="GLOBAL",
                severity="WARNING", code="MISSING_STATUTORY_CONFIG",
                message="No statutory deduction rule (PF/ESI/PT) is enabled for this period. Statutory deductions computed as ₹0.00.",
                now=now,
            )

        if employee_ids is not None:
            targets = [e for eid in employee_ids if (e := self._employees.get_by_id(conn, eid)) is not None]
        else:
            targets = self._employees.list_for_report(conn, department_id=department_id, is_active=None)
            # Include active employees plus leavers whose deactivation falls inside this period
            filtered = []
            for e in targets:
                if e.is_active:
                    if e.date_of_joining <= p_end_iso:
                        filtered.append(e)
                elif e.deactivated_at and e.deactivated_at[:10] >= p_start_iso and e.date_of_joining <= p_end_iso:
                    filtered.append(e)
            targets = filtered

        # Preload pending revisions for warnings
        pending_revs = {
            r.employee_id for r in self._revisions.list_revisions(conn, status="Pending")
            if r.effective_date <= p_end_iso
        }

        for emp in targets:
            # 1) Employee status validation (for explicit selection)
            eff_start, eff_end, active_cal_days = compute_active_window(
                p_start, p_end, emp.date_of_joining, emp.deactivated_at
            )
            if active_cal_days <= 0:
                self._payroll.add_validation(
                    conn, run_id=run_id, employee_id=emp.id, emp_code=emp.emp_code,
                    severity="ERROR", code="INVALID_STATUS",
                    message=f"Employee {emp.emp_code} was not active during {year}-{month:02d} (DOJ {emp.date_of_joining}).",
                    now=now,
                )
                continue

            # 2) Duplicate payroll guard
            dup_rec = self._payroll.find_existing_period_record(conn, year, month, emp.id, exclude_run_id=run_id)
            if dup_rec is not None:
                self._payroll.add_validation(
                    conn, run_id=run_id, employee_id=emp.id, emp_code=emp.emp_code,
                    severity="ERROR", code="DUPLICATE_PAYROLL",
                    message=f"Employee {emp.emp_code} already has a payroll record for {year}-{month:02d} in another run.",
                    now=now,
                )
                continue

            # 3) Effective-dated salary structure
            struct = self._effective_salary_structure(conn, emp.id, p_end_iso)
            if struct is None:
                self._payroll.add_validation(
                    conn, run_id=run_id, employee_id=emp.id, emp_code=emp.emp_code,
                    severity="ERROR", code="MISSING_SALARY",
                    message=f"No effective salary structure found for {emp.emp_code} on or before {p_end_iso}.",
                    now=now,
                )
                continue

            if emp.id in pending_revs:
                self._payroll.add_validation(
                    conn, run_id=run_id, employee_id=emp.id, emp_code=emp.emp_code,
                    severity="WARNING", code="PENDING_REVISION",
                    message=f"Pending salary revision exists for {emp.emp_code} effective on/before {p_end_iso}.",
                    now=now,
                )

            # 4) Attendance & Leave aggregation (no double-deduction of LOP, WO, or Holidays)
            att_rows, _ = self._attendance.query(
                conn, date_from=p_start_iso, date_to=p_end_iso, employee_id=emp.id, limit=500
            )
            if not att_rows:
                self._payroll.add_validation(
                    conn, run_id=run_id, employee_id=emp.id, emp_code=emp.emp_code,
                    severity="WARNING", code="MISSING_ATTENDANCE",
                    message=f"No attendance records found for {emp.emp_code} in {year}-{month:02d}. Assumed full active period.",
                    now=now,
                )

            present_days = Decimal("0")
            lop_days = Decimal("0")
            absent_dates: set[str] = set()
            missing_punch_cnt = 0
            wo_days = Decimal("0")
            hol_days = Decimal("0")

            for a in att_rows:
                if a.is_missing_punch:
                    missing_punch_cnt += 1
                if a.status in ("Present", "Work From Home"):
                    present_days += Decimal("1")
                elif a.status == "Half Day":
                    present_days += Decimal("0.5")
                    lop_days += Decimal("0.5")
                elif a.status == "Absent":
                    lop_days += Decimal("1")
                    absent_dates.add(a.attendance_date)
                elif a.status == "Weekly Off":
                    wo_days += Decimal("1")
                elif a.status == "Holiday":
                    hol_days += Decimal("1")

            if missing_punch_cnt > 0:
                self._payroll.add_validation(
                    conn, run_id=run_id, employee_id=emp.id, emp_code=emp.emp_code,
                    severity="WARNING", code="MISSING_PUNCH",
                    message=f"{emp.emp_code} has {missing_punch_cnt} missing punch day(s) in {year}-{month:02d}.",
                    now=now,
                )

            leave_rows = self._leaves.list_records(
                conn, date_from=p_start_iso, date_to=p_end_iso, employee_id=emp.id, approval_status="Approved"
            )
            paid_leave_days = Decimal("0")
            for lv in leave_rows:
                days_dec = Decimal(str(lv.num_days or "0"))
                if lv.leave_type == "Loss of Pay":
                    # Guard against double-deducting if attendance already marked Absent on same date
                    if lv.leave_date not in absent_dates:
                        lop_days += days_dec
                else:
                    paid_leave_days += days_dec

            # Proration for mid-month joiners / leavers
            inactive_cal_days = max(0, cal_days - active_cal_days)
            if settings.calc_method == "CALENDAR_DAYS":
                inactive_ded_days = Decimal(inactive_cal_days)
            else:
                inactive_ded_days = max(
                    Decimal("0"),
                    divisor - (divisor * Decimal(active_cal_days) / Decimal(cal_days)),
                )
            total_ded_days = min(divisor, inactive_ded_days + lop_days)
            payable_days = max(Decimal("0"), divisor - total_ded_days)

            # 5) Earnings breakdown from salary structure
            basic = hra = conv = other_allow = special = other_earn = 0
            other_ded = 0
            for it in struct.items:
                if it.component_type == "EARNING":
                    c = it.component_code.upper()
                    if c == "BASIC":
                        basic += it.amount_paise
                    elif c == "HRA":
                        hra += it.amount_paise
                    elif c == "CONVEYANCE":
                        conv += it.amount_paise
                    elif c == "OTHER_ALLOW":
                        other_allow += it.amount_paise
                    elif c == "SPECIAL_ALLOW":
                        special += it.amount_paise
                    else:
                        other_earn += it.amount_paise
                else:
                    # Manual non-statutory deductions; statutory PF/ESI/PT computed separately via Phase 5 rules
                    if not it.is_statutory:
                        other_ded += it.amount_paise

            monthly_fixed_gross = basic + hra + conv + other_allow + special + other_earn
            lop_ded_paise = calc_lop_deduction_paise(monthly_fixed_gross, total_ded_days, divisor)

            # 6) Overtime integration (ONLY Approved & NOT already linked to another run)
            ot_all = self._overtime.list_records(
                conn, date_from=p_start_iso, date_to=p_end_iso, employee_id=emp.id
            )
            unapproved_ot = [o for o in ot_all if o.status == "Pending"]
            if unapproved_ot:
                self._payroll.add_validation(
                    conn, run_id=run_id, employee_id=emp.id, emp_code=emp.emp_code,
                    severity="WARNING", code="UNAPPROVED_OT",
                    message=f"{emp.emp_code} has {len(unapproved_ot)} pending/unapproved overtime record(s) excluded from payroll.",
                    now=now,
                )

            eligible_ots = []
            if settings.auto_include_approved_ot:
                for o in ot_all:
                    if o.status == "Approved" and not self._payroll.is_overtime_linked_elsewhere(conn, o.id, exclude_run_id=run_id):
                        eligible_ots.append(o)

            ot_minutes = sum(o.ot_minutes for o in eligible_ots)
            ot_paise = sum(o.amount_paise for o in eligible_ots)
            gross_earnings = monthly_fixed_gross + ot_paise

            # 7) Statutory contributions (Employee vs Employer kept strictly separate)
            payable_factor = (payable_days / divisor) if divisor > 0 else Decimal("1")
            payable_basic = int((Decimal(basic) * payable_factor).quantize(Decimal("1")))
            payable_fixed_gross = max(0, monthly_fixed_gross - lop_ded_paise)
            stat = compute_statutory(
                configs=stat_configs,
                period_end_iso=p_end_iso,
                category_name=emp.category_name,
                payable_basic_paise=payable_basic,
                payable_gross_paise=payable_fixed_gross,
            )

            # 8) Advance recovery integration (capped at outstanding Paid balance)
            _tpaid, _trec, outstanding = self._advances.employee_totals(conn, emp.id)
            adv_rec_paise = 0
            manual_override = False
            if manual_adv_map and emp.id in manual_adv_map:
                req_amt = int(manual_adv_map[emp.id])
                if req_amt < 0 or req_amt > outstanding:
                    self._payroll.add_validation(
                        conn, run_id=run_id, employee_id=emp.id, emp_code=emp.emp_code,
                        severity="ERROR", code="INVALID_ADVANCE_RECOVERY",
                        message=f"Manual advance recovery ({format_inr(req_amt)}) exceeds outstanding balance ({format_inr(outstanding)}).",
                        now=now,
                    )
                    adv_rec_paise = min(max(0, req_amt), outstanding)
                else:
                    adv_rec_paise = req_amt
                manual_override = True
            elif settings.auto_apply_advance_schedule and outstanding > 0:
                sched = self._schedules.get_active_approved_for_employee(conn, emp.id, p_end_iso)
                if sched is not None:
                    adv_rec_paise = min(sched.monthly_amount_paise, outstanding)

            total_deductions = (
                stat.employee_pf_paise
                + stat.employee_esi_paise
                + stat.employee_pt_paise
                + lop_ded_paise
                + adv_rec_paise
                + other_ded
            )
            raw_net = gross_earnings - total_deductions
            rounded_net, round_diff = apply_rounding(raw_net, settings.rounding_mode)

            if rounded_net < 0:
                self._payroll.add_validation(
                    conn, run_id=run_id, employee_id=emp.id, emp_code=emp.emp_code,
                    severity="ERROR", code="NEGATIVE_NET",
                    message=f"Negative net salary ({format_inr(rounded_net)}) computed for {emp.emp_code}.",
                    now=now,
                )

            rec_id = self._payroll.insert_record(
                conn,
                run_id=run_id,
                period_year=year,
                period_month=month,
                employee_id=emp.id,
                emp_code=emp.emp_code,
                employee_name=emp.full_name,
                department_id=emp.department_id,
                department_name=emp.department_name,
                designation=emp.designation,
                category_name=emp.category_name,
                salary_structure_id=struct.id,
                salary_structure_code=struct.structure_code,
                calendar_days=cal_days,
                scheduled_working_days=str(sched_work),
                divisor_days=format_days(divisor),
                active_days_in_period=str(active_cal_days),
                present_days=format_days(present_days),
                paid_leave_days=format_days(paid_leave_days),
                lop_days=format_days(total_ded_days),
                weekly_off_days=format_days(wo_days if att_rows else Decimal(sched_wo)),
                holiday_days=format_days(hol_days if att_rows else Decimal(sched_hol)),
                payable_days=format_days(payable_days),
                basic_paise=basic,
                hra_paise=hra,
                conveyance_paise=conv,
                other_allowance_paise=other_allow,
                special_allowance_paise=special,
                other_earnings_paise=other_earn,
                overtime_minutes=ot_minutes,
                overtime_paise=ot_paise,
                gross_earnings_paise=gross_earnings,
                employee_pf_paise=stat.employee_pf_paise,
                employee_esi_paise=stat.employee_esi_paise,
                employee_pt_paise=stat.employee_pt_paise,
                lop_deduction_paise=lop_ded_paise,
                advance_recovery_paise=adv_rec_paise,
                other_deductions_paise=other_ded,
                total_deductions_paise=total_deductions,
                net_salary_paise=rounded_net,
                rounding_diff_paise=round_diff,
                employer_pf_paise=stat.employer_pf_paise,
                employer_esi_paise=stat.employer_esi_paise,
                employer_pt_paise=stat.employer_pt_paise,
                manual_advance_override=manual_override,
                snapshot={
                    "structure_code": struct.structure_code,
                    "structure_effective_date": struct.effective_date,
                    "active_window": [eff_start.isoformat(), eff_end.isoformat()] if eff_start and eff_end else [],
                    "applied_statutory": list(stat.applied_rules),
                    "overtime_codes": [o.ot_code for o in eligible_ots],
                    "raw_net_paise": raw_net,
                    "rounding_mode": settings.rounding_mode,
                    "outstanding_advance_before_paise": outstanding,
                },
                now=now,
            )
            for o in eligible_ots:
                self._payroll.link_overtime(conn, rec_id, o.id, o.amount_paise, o.ot_minutes)

    def generate_payroll_run(
        self,
        session: SessionContext | None,
        *,
        year: int,
        month: int,
        department_id: int | None = None,
        employee_ids: list[int] | None = None,
        remarks: str = "",
    ) -> PayrollRun:
        actor = require_permission(session, Permission.PAYROLL_PREPARE)
        if not (1 <= int(month) <= 12) or not (2000 <= int(year) <= 2100):
            raise ValidationError("Provide a valid payroll month (1–12) and year (2000–2100).")
        now = utc_now_iso()

        with self._db.transaction() as conn:
            settings = self._settings.get(conn)
            if department_id is not None and self._depts.get_by_id(conn, department_id) is None:
                raise NotFoundError("Department not found.")
            run_code = self._payroll.allocate_run_code(conn, PAYROLL_RUN_PREFIX, int(year), int(month))
            run_id = self._payroll.create_run(
                conn,
                run_code=run_code,
                period_year=int(year),
                period_month=int(month),
                department_id=department_id,
                calc_method=settings.calc_method,
                rounding_mode=settings.rounding_mode,
                remarks=remarks.strip(),
                created_by=actor.user.id,
                now=now,
            )
            self._compute_run_employees(
                conn,
                run_id=run_id,
                year=int(year),
                month=int(month),
                department_id=department_id,
                employee_ids=employee_ids,
                settings=settings,
                manual_adv_map=None,
                now=now,
            )
            conn.execute(
                "UPDATE payroll_runs SET status = 'Calculated', updated_at = ? WHERE id = ?",
                (now, run_id),
            )
            self._payroll.refresh_run_totals(conn, run_id, now)
            run = self._payroll.get_run(conn, run_id)
            assert run is not None
            self._payroll.add_history(
                conn, run_id=run_id, event_type="GENERATED",
                from_status="Draft", to_status="Calculated",
                summary=f"Generated payroll for {run.employee_count} employee(s) ({run.error_count} error(s), {run.warning_count} warning(s))",
                details={"total_net": format_inr(run.total_net_paise), "calc_method": run.calc_method},
                actor_user_id=actor.user.id, actor_username=actor.user.username, now=now,
            )
            self._audit.log(
                conn,
                action="PAYROLL_GENERATED",
                actor_user_id=actor.user.id,
                actor_username=actor.user.username,
                entity_type="payroll_run",
                entity_id=run.run_code,
                details={"period": f"{year}-{month:02d}", "employees": run.employee_count, "net": format_inr(run.total_net_paise)},
            )
            return run

    def recalculate_run(self, session: SessionContext | None, run_id: int) -> PayrollRun:
        actor = require_permission(session, Permission.PAYROLL_PREPARE)
        now = utc_now_iso()
        with self._db.transaction() as conn:
            run = self._payroll.get_run(conn, run_id)
            if not run:
                raise NotFoundError("Payroll run not found.")
            if run.status not in ("Draft", "Calculated", "Reopened"):
                raise ValidationError(
                    f"Cannot recalculate payroll run {run.run_code} in status '{run.status}'. "
                    "Only Draft, Calculated, or Reopened runs can be recalculated."
                )
            existing_recs = self._payroll.list_records(conn, run_id=run_id)
            manual_map = {r.employee_id: r.advance_recovery_paise for r in existing_recs if r.manual_advance_override}
            emp_ids = [r.employee_id for r in existing_recs] if (run.department_id is None and existing_recs and len(existing_recs) == 1) else None
            settings = self._settings.get(conn)
            self._payroll.clear_run_draft_data(conn, run_id)
            self._compute_run_employees(
                conn,
                run_id=run_id,
                year=run.period_year,
                month=run.period_month,
                department_id=run.department_id,
                employee_ids=emp_ids,
                settings=settings,
                manual_adv_map=manual_map,
                now=now,
            )
            conn.execute(
                "UPDATE payroll_runs SET status = 'Calculated', calc_method = ?, rounding_mode = ?, updated_at = ? WHERE id = ?",
                (settings.calc_method, settings.rounding_mode, now, run_id),
            )
            self._payroll.refresh_run_totals(conn, run_id, now)
            updated = self._payroll.get_run(conn, run_id)
            assert updated is not None
            self._payroll.add_history(
                conn, run_id=run_id, event_type="RECALCULATED",
                from_status=run.status, to_status="Calculated",
                summary=f"Recalculated {updated.employee_count} employee(s)",
                details={"total_net": format_inr(updated.total_net_paise)},
                actor_user_id=actor.user.id, actor_username=actor.user.username, now=now,
            )
            self._audit.log(
                conn, action="PAYROLL_RECALCULATED",
                actor_user_id=actor.user.id, actor_username=actor.user.username,
                entity_type="payroll_run", entity_id=updated.run_code,
                details={"employees": updated.employee_count, "net": format_inr(updated.total_net_paise)},
            )
            return updated

    def set_manual_advance_recovery(
        self,
        session: SessionContext | None,
        record_id: int,
        amount_rupees: str | int | float,
        reason: str = "",
    ) -> PayrollRecord:
        actor = require_permission(session, Permission.PAYROLL_FINALIZE)
        amt_paise = to_paise(amount_rupees, field_label="Advance Recovery Amount", allow_zero=True)
        now = utc_now_iso()
        with self._db.transaction() as conn:
            rec = self._payroll.get_record(conn, record_id)
            if not rec:
                raise NotFoundError("Payroll record not found.")
            run = self._payroll.get_run(conn, rec.run_id)
            assert run is not None
            if run.status not in ("Draft", "Calculated", "Reopened"):
                raise ValidationError(f"Payroll run {run.run_code} is locked ({run.status}) and cannot be edited.")
            _, _, outstanding = self._advances.employee_totals(conn, rec.employee_id)
            if amt_paise > outstanding:
                raise ValidationError(
                    f"Recovery amount ({format_inr(amt_paise)}) exceeds outstanding balance ({format_inr(outstanding)})."
                )
            new_total_ded = (rec.total_deductions_paise - rec.advance_recovery_paise) + amt_paise
            raw_net = rec.gross_earnings_paise - new_total_ded
            rounded_net, round_diff = apply_rounding(raw_net, run.rounding_mode)
            conn.execute(
                """
                UPDATE payroll_records
                SET advance_recovery_paise = ?, total_deductions_paise = ?,
                    net_salary_paise = ?, rounding_diff_paise = ?,
                    manual_advance_override = 1, updated_at = ?
                WHERE id = ?
                """,
                (amt_paise, new_total_ded, rounded_net, round_diff, now, rec.id),
            )
            self._payroll.refresh_run_totals(conn, run.id, now)
            self._payroll.add_history(
                conn, run_id=run.id, event_type="ADVANCE_ADJUSTED",
                from_status=run.status, to_status=run.status,
                summary=f"Manual advance recovery adjusted for {rec.emp_code} to {format_inr(amt_paise)}",
                details={"emp_code": rec.emp_code, "amount": format_inr(amt_paise), "reason": reason.strip()},
                actor_user_id=actor.user.id, actor_username=actor.user.username, now=now,
            )
            self._audit.log(
                conn, action="PAYROLL_ADVANCE_ADJUSTED",
                actor_user_id=actor.user.id, actor_username=actor.user.username,
                entity_type="payroll_record", entity_id=f"{run.run_code}:{rec.emp_code}",
                details={"amount": format_inr(amt_paise), "reason": reason.strip()},
            )
            updated = self._payroll.get_record(conn, rec.id)
            assert updated is not None
            return updated

    # ------------------------------------------------------------------
    # Validation Override & Workflow Transitions
    # ------------------------------------------------------------------
    def override_warning(
        self, session: SessionContext | None, validation_id: int, remarks: str
    ) -> None:
        actor = require_permission(session, Permission.PAYROLL_FINALIZE)
        clean = remarks.strip()
        if len(clean) < 3:
            raise ValidationError("Override remarks (at least 3 characters) are required.")
        now = utc_now_iso()
        with self._db.transaction() as conn:
            row = conn.execute("SELECT * FROM payroll_record_validations WHERE id = ?", (validation_id,)).fetchone()
            if not row:
                raise NotFoundError("Validation entry not found.")
            if str(row["severity"]) == "ERROR":
                raise ValidationError("Critical ERROR validations cannot be overridden. Fix the underlying data and recalculate.")
            self._payroll.override_validation(conn, validation_id, clean, actor.user.id, now)
            run_id = int(row["run_id"])
            self._payroll.refresh_run_totals(conn, run_id, now)
            self._payroll.add_history(
                conn, run_id=run_id, event_type="WARNING_OVERRIDDEN",
                from_status="", to_status="",
                summary=f"Overrode warning {row['code']} ({row['emp_code']}): {clean}",
                details={"validation_id": validation_id, "remarks": clean},
                actor_user_id=actor.user.id, actor_username=actor.user.username, now=now,
            )

    def submit_for_approval(self, session: SessionContext | None, run_id: int) -> PayrollRun:
        actor = require_permission(session, Permission.PAYROLL_PREPARE)
        now = utc_now_iso()
        with self._db.transaction() as conn:
            run = self._payroll.get_run(conn, run_id)
            if not run:
                raise NotFoundError("Payroll run not found.")
            if run.status not in ("Calculated", "Reopened"):
                raise ValidationError(f"Only Calculated or Reopened runs can be submitted (current: {run.status}).")
            if run.employee_count == 0:
                raise ValidationError("Cannot submit an empty payroll run.")
            conn.execute(
                "UPDATE payroll_runs SET status = 'Pending Approval', updated_at = ? WHERE id = ?",
                (now, run_id),
            )
            self._payroll.add_history(
                conn, run_id=run_id, event_type="SUBMITTED",
                from_status=run.status, to_status="Pending Approval",
                summary="Submitted payroll for approval",
                details={}, actor_user_id=actor.user.id, actor_username=actor.user.username, now=now,
            )
            updated = self._payroll.get_run(conn, run_id)
            assert updated is not None
            return updated

    def approve_run(self, session: SessionContext | None, run_id: int, remarks: str = "") -> PayrollRun:
        actor = require_permission(session, Permission.PAYROLL_FINALIZE)
        now = utc_now_iso()
        with self._db.transaction() as conn:
            run = self._payroll.get_run(conn, run_id)
            if not run:
                raise NotFoundError("Payroll run not found.")
            if run.status != "Pending Approval":
                raise ValidationError(f"Only Pending Approval runs can be approved (current: {run.status}).")
            if run.error_count > 0:
                raise ValidationError(
                    f"Cannot approve payroll run {run.run_code}: {run.error_count} critical error(s) remain unresolved."
                )
            conn.execute(
                "UPDATE payroll_runs SET status = 'Approved', approved_by = ?, approved_at = ?, updated_at = ? WHERE id = ?",
                (actor.user.id, now, now, run_id),
            )
            self._payroll.add_history(
                conn, run_id=run_id, event_type="APPROVED",
                from_status="Pending Approval", to_status="Approved",
                summary=remarks.strip() or "Payroll approved",
                details={}, actor_user_id=actor.user.id, actor_username=actor.user.username, now=now,
            )
            self._audit.log(
                conn, action="PAYROLL_APPROVED",
                actor_user_id=actor.user.id, actor_username=actor.user.username,
                entity_type="payroll_run", entity_id=run.run_code,
                details={"net": format_inr(run.total_net_paise)},
            )
            updated = self._payroll.get_run(conn, run_id)
            assert updated is not None
            return updated

    def finalize_run(self, session: SessionContext | None, run_id: int) -> PayrollRun:
        actor = require_permission(session, Permission.PAYROLL_FINALIZE)
        now = utc_now_iso()
        with self._db.transaction() as conn:
            run = self._payroll.get_run(conn, run_id)
            if not run:
                raise NotFoundError("Payroll run not found.")
            if run.status != "Approved":
                raise ValidationError(f"Only Approved runs can be finalized (current: {run.status}).")
            if run.error_count > 0:
                raise ValidationError("Cannot finalize payroll with unresolved critical errors.")
            conn.execute(
                "UPDATE payroll_runs SET status = 'Finalized', finalized_by = ?, finalized_at = ?, updated_at = ? WHERE id = ?",
                (actor.user.id, now, now, run_id),
            )
            self._payroll.add_history(
                conn, run_id=run_id, event_type="FINALIZED",
                from_status="Approved", to_status="Finalized",
                summary="Payroll finalized and locked against silent edits",
                details={}, actor_user_id=actor.user.id, actor_username=actor.user.username, now=now,
            )
            self._audit.log(
                conn, action="PAYROLL_FINALIZED",
                actor_user_id=actor.user.id, actor_username=actor.user.username,
                entity_type="payroll_run", entity_id=run.run_code,
                details={"net": format_inr(run.total_net_paise)},
            )
            updated = self._payroll.get_run(conn, run_id)
            assert updated is not None
            return updated

    def record_payment(
        self,
        session: SessionContext | None,
        run_id: int,
        *,
        payment_date: str,
        payment_mode_id: int,
        payment_reference: str,
    ) -> PayrollRun:
        """Mark Finalized payroll as Paid, lock OT as Paid, and post advance recoveries into the Ledger."""
        actor = require_permission(session, Permission.PAYROLL_FINALIZE)
        try:
            pay_date = date.fromisoformat(payment_date.strip()).isoformat()
        except ValueError as exc:
            raise ValidationError("Payment date must be a valid YYYY-MM-DD date.") from exc
        clean_ref = payment_reference.strip()
        if not clean_ref:
            raise ValidationError("Payment reference is required.")
        now = utc_now_iso()

        with self._db.transaction() as conn:
            run = self._payroll.get_run(conn, run_id)
            if not run:
                raise NotFoundError("Payroll run not found.")
            if run.status != "Finalized":
                raise ValidationError(f"Only Finalized runs can be marked Paid (current: {run.status}).")
            pm = self._modes.get_by_id(conn, payment_mode_id)
            if not pm or not pm.is_active:
                raise ValidationError("Select an active payment mode.")

            recs = self._payroll.list_records(conn, run_id=run_id)
            posted_recoveries = 0
            for rec in recs:
                # 1) Mark linked OT records as Paid
                ot_links = conn.execute(
                    "SELECT overtime_id FROM payroll_record_overtime_links WHERE payroll_record_id = ?",
                    (rec.id,),
                ).fetchall()
                for link in ot_links:
                    conn.execute(
                        "UPDATE overtime_records SET status = 'Paid', updated_at = ? WHERE id = ? AND status = 'Approved'",
                        (now, int(link["overtime_id"])),
                    )

                # 2) Post advance recovery into immutable advance_recoveries + allocations (syncs Financial Ledger!)
                recovery_id: int | None = None
                if rec.advance_recovery_paise > 0 and rec.recovery_posted_id is None:
                    _, _, outstanding = self._advances.employee_totals(conn, rec.employee_id)
                    take_total = min(rec.advance_recovery_paise, outstanding)
                    if take_total > 0:
                        allocations: list[tuple[int, int]] = []
                        rem = take_total
                        for adv in self._advances.list_recoverable_for_employee(conn, rec.employee_id):
                            if rem <= 0:
                                break
                            avail = adv.amount_paise - adv.recovered_paise
                            take = min(avail, rem)
                            new_rec = adv.recovered_paise + take
                            new_st = "Fully Recovered" if new_rec >= adv.amount_paise else "Partially Recovered"
                            self._advances.apply_recovery(
                                conn, adv_id=adv.id, new_recovered_paise=new_rec, new_status=new_st, now=now
                            )
                            allocations.append((adv.id, take))
                            rem -= take

                        rcv_code = self._recoveries.allocate_code(conn, RECOVERY_CODE_PREFIX)
                        ref_tag = f"{run.run_code}-{rec.emp_code}"
                        recovery_id = self._recoveries.create(
                            conn,
                            recovery_number=rcv_code,
                            employee_id=rec.employee_id,
                            recovery_date=pay_date,
                            amount_paise=take_total,
                            recovery_reference=ref_tag,
                            remarks=f"Payroll deduction ({run.period_year}-{run.period_month:02d})",
                            recorded_by=actor.user.id,
                            now=now,
                            allocations=allocations,
                        )
                        posted_recoveries += 1
                        _, _, new_out = self._advances.employee_totals(conn, rec.employee_id)
                        if new_out <= 0:
                            conn.execute(
                                "UPDATE advance_recovery_schedules SET status = 'Completed', updated_at = ? WHERE employee_id = ? AND status = 'Approved'",
                                (now, rec.employee_id),
                            )

                conn.execute(
                    """
                    UPDATE payroll_records
                    SET payment_status = 'Paid', payment_date = ?, payment_mode_id = ?,
                        payment_reference = ?, recovery_posted_id = COALESCE(?, recovery_posted_id), updated_at = ?
                    WHERE id = ?
                    """,
                    (pay_date, pm.id, clean_ref, recovery_id, now, rec.id),
                )

            conn.execute(
                """
                UPDATE payroll_runs
                SET status = 'Paid', payment_date = ?, payment_mode_id = ?, payment_reference = ?,
                    paid_by = ?, paid_at = ?, updated_at = ?
                WHERE id = ?
                """,
                (pay_date, pm.id, clean_ref, actor.user.id, now, now, run_id),
            )
            self._payroll.add_history(
                conn, run_id=run_id, event_type="PAID",
                from_status="Finalized", to_status="Paid",
                summary=f"Recorded payment on {pay_date} via {pm.name} (ref: {clean_ref}); {posted_recoveries} advance recovery(ies) posted to ledger",
                details={"payment_date": pay_date, "mode": pm.name, "reference": clean_ref, "recoveries_posted": posted_recoveries},
                actor_user_id=actor.user.id, actor_username=actor.user.username, now=now,
            )
            self._audit.log(
                conn, action="PAYROLL_PAID",
                actor_user_id=actor.user.id, actor_username=actor.user.username,
                entity_type="payroll_run", entity_id=run.run_code,
                details={"payment_date": pay_date, "mode": pm.name, "reference": clean_ref, "net": format_inr(run.total_net_paise)},
            )
            updated = self._payroll.get_run(conn, run_id)
            assert updated is not None
            return updated

    def reopen_run(self, session: SessionContext | None, run_id: int, reason: str) -> PayrollRun:
        actor = require_permission(session, Permission.PAYROLL_REOPEN)
        clean_reason = reason.strip()
        if len(clean_reason) < 5:
            raise ValidationError("A detailed reopening reason (at least 5 characters) is mandatory.")
        now = utc_now_iso()
        with self._db.transaction() as conn:
            run = self._payroll.get_run(conn, run_id)
            if not run:
                raise NotFoundError("Payroll run not found.")
            if run.status not in ("Approved", "Finalized"):
                raise ValidationError(
                    f"Only Approved or Finalized runs can be reopened (current: {run.status}). Paid runs cannot be altered."
                )
            conn.execute(
                """
                UPDATE payroll_runs
                SET status = 'Reopened', reopen_reason = ?, reopened_by = ?, reopened_at = ?, updated_at = ?
                WHERE id = ?
                """,
                (clean_reason, actor.user.id, now, now, run_id),
            )
            self._payroll.add_history(
                conn, run_id=run_id, event_type="REOPENED",
                from_status=run.status, to_status="Reopened",
                summary=f"Controlled reopen: {clean_reason}",
                details={"reason": clean_reason},
                actor_user_id=actor.user.id, actor_username=actor.user.username, now=now,
            )
            self._audit.log(
                conn, action="PAYROLL_REOPENED",
                actor_user_id=actor.user.id, actor_username=actor.user.username,
                entity_type="payroll_run", entity_id=run.run_code,
                details={"from": run.status, "reason": clean_reason},
            )
            updated = self._payroll.get_run(conn, run_id)
            assert updated is not None
            return updated

    # ------------------------------------------------------------------
    # Queries
    # ------------------------------------------------------------------
    def list_runs(
        self, session: SessionContext | None, *, year: int | None = None, month: int | None = None, status: str = ""
    ) -> list[PayrollRun]:
        require_permission(session, Permission.PAYROLL_VIEW)
        with self._db.connection() as conn:
            return self._payroll.list_runs(conn, year=year, month=month, status=status)

    def get_run(self, session: SessionContext | None, run_id: int) -> PayrollRun | None:
        require_permission(session, Permission.PAYROLL_VIEW)
        with self._db.connection() as conn:
            return self._payroll.get_run(conn, run_id)

    def list_records(
        self,
        session: SessionContext | None,
        *,
        run_id: int | None = None,
        year: int | None = None,
        month: int | None = None,
        department_id: int | None = None,
        employee_id: int | None = None,
        search: str = "",
    ) -> list[PayrollRecord]:
        require_permission(session, Permission.PAYROLL_VIEW)
        with self._db.connection() as conn:
            return self._payroll.list_records(
                conn, run_id=run_id, year=year, month=month,
                department_id=department_id, employee_id=employee_id, search=search.strip(),
            )

    def list_validations(self, session: SessionContext | None, run_id: int) -> list[PayrollValidationIssue]:
        require_permission(session, Permission.PAYROLL_VIEW)
        with self._db.connection() as conn:
            return self._payroll.list_validations(conn, run_id)

    def list_history(self, session: SessionContext | None, run_id: int) -> list[PayrollHistoryEntry]:
        require_permission(session, Permission.PAYROLL_VIEW)
        with self._db.connection() as conn:
            return self._payroll.list_history(conn, run_id)
