"""Dashboard aggregation service pulling live Phase 1 data from SQLite."""

from __future__ import annotations

from datetime import date, datetime, timezone
from pathlib import Path

from payroll_pro.config import COMPANY_NAME, DEPLOYMENT_MODE, MAX_EMPLOYEES
from payroll_pro.database.connection import DatabaseManager
from payroll_pro.database.repositories import (
    AuditRepository,
    SettingsRepository,
    UserRepository,
)
from payroll_pro.database.repositories_phase2 import (
    CategoryRepository,
    DepartmentRepository,
    EmployeeRepository,
    PaymentModeRepository,
)
from payroll_pro.database.repositories_phase3 import (
    AdvanceRepository,
    SalaryRevisionRepository,
    SalaryStructureRepository,
)
from payroll_pro.database.repositories_phase4 import (
    AttendanceRepository,
    OvertimeRepository,
)
from payroll_pro.database.repositories_phase5 import PayrollRepository
from payroll_pro.database.schema import get_schema_version
from payroll_pro.models import DashboardSummary, SessionContext
from payroll_pro.security.permissions import Permission, RoleCode, require_permission
from payroll_pro.time_utils import current_salary_period_label


class DashboardService:
    """Computes real Phase 1–5 dashboard KPIs and system status."""

    def __init__(
        self,
        db: DatabaseManager,
        backup_dir: Path,
        user_repo: UserRepository | None = None,
        audit_repo: AuditRepository | None = None,
        settings_repo: SettingsRepository | None = None,
        employee_repo: EmployeeRepository | None = None,
        department_repo: DepartmentRepository | None = None,
        category_repo: CategoryRepository | None = None,
        payment_mode_repo: PaymentModeRepository | None = None,
        structure_repo: SalaryStructureRepository | None = None,
        revision_repo: SalaryRevisionRepository | None = None,
        advance_repo: AdvanceRepository | None = None,
        attendance_repo: AttendanceRepository | None = None,
        overtime_repo: OvertimeRepository | None = None,
        payroll_repo: PayrollRepository | None = None,
    ) -> None:
        self._db = db
        self._backup_dir = Path(backup_dir)
        self._users = user_repo or UserRepository()
        self._audit = audit_repo or AuditRepository()
        self._settings = settings_repo or SettingsRepository()
        self._employees = employee_repo or EmployeeRepository()
        self._departments = department_repo or DepartmentRepository()
        self._categories = category_repo or CategoryRepository()
        self._payment_modes = payment_mode_repo or PaymentModeRepository()
        self._structures = structure_repo or SalaryStructureRepository()
        self._revisions = revision_repo or SalaryRevisionRepository()
        self._advances = advance_repo or AdvanceRepository()
        self._attendance = attendance_repo or AttendanceRepository()
        self._overtime = overtime_repo or OvertimeRepository()
        self._payroll = payroll_repo or PayrollRepository()

    def get_summary(self, session: SessionContext | None) -> DashboardSummary:
        actor = require_permission(session, Permission.DASHBOARD_VIEW)
        today_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        today_obj = date.today()
        today_local = today_obj.isoformat()
        can_view_audit = actor.has_permission(Permission.AUDIT_VIEW)

        with self._db.connection() as conn:
            settings = self._settings.get_all(conn)
            users = self._users.list_users(conn)
            total_users = len(users)
            active_users = sum(1 for u in users if u.is_active)
            inactive_users = total_users - active_users
            locked_users = sum(1 for u in users if u.is_active and u.is_locked())
            active_admins = self._users.count_active_by_role_code(conn, RoleCode.ADMIN)
            total_audit = self._audit.count_all(conn)
            today_audit = self._audit.count_since_date(conn, today_utc)
            recent_logs = self._audit.recent(conn, limit=8) if can_view_audit else []

            total_emp, active_emp, inactive_emp = self._employees.counts(conn)
            total_depts = self._departments.count(conn)
            active_depts = self._departments.count(conn, active_only=True)
            total_cats = self._categories.count(conn)
            total_modes = self._payment_modes.count(conn)

            emp_with_sal = self._structures.count_current(conn)
            pending_revs = self._revisions.count_pending(conn)
            pending_advs, outstanding_paise = self._advances.global_summary(conn)

            att_today = self._attendance.today_summary(conn, today_local)
            pending_ot = self._overtime.count_pending(conn)
            pr_status, pr_net, pr_count = self._payroll.dashboard_period_summary(
                conn, today_obj.year, today_obj.month
            )

        ok, integrity = self._db.check_integrity()
        total_backups = len(list(self._backup_dir.glob("*.db"))) if self._backup_dir.exists() else 0

        try:
            max_emp = int(settings.get("max_employees", str(MAX_EMPLOYEES)))
        except ValueError:
            max_emp = MAX_EMPLOYEES

        return DashboardSummary(
            company_name=settings.get("company_name", COMPANY_NAME),
            salary_period_label=current_salary_period_label(),
            max_employees=max_emp,
            deployment_mode=settings.get("deployment_mode", DEPLOYMENT_MODE),
            schema_version=get_schema_version(self._db),
            total_users=total_users,
            active_users=active_users,
            inactive_users=inactive_users,
            locked_users=locked_users,
            active_admins=active_admins,
            total_audit_events=total_audit,
            today_audit_events=today_audit,
            db_path=str(self._db.db_path.resolve()),
            db_size_bytes=self._db.file_size_bytes(),
            db_integrity="Healthy" if ok else f"Issue: {integrity}",
            last_backup_at=settings.get("last_backup_at") or None,
            last_backup_file=settings.get("last_backup_file") or None,
            total_backups=total_backups,
            recent_logs=recent_logs,
            total_employees=total_emp,
            active_employees=active_emp,
            inactive_employees=inactive_emp,
            total_departments=total_depts,
            active_departments=active_depts,
            total_categories=total_cats,
            total_payment_modes=total_modes,
            employees_with_salary=emp_with_sal,
            pending_revisions=pending_revs,
            pending_advances=pending_advs,
            outstanding_advance_paise=outstanding_paise,
            present_today=att_today["present"],
            absent_today=att_today["absent"],
            on_leave_today=att_today["leave"],
            weekly_off_today=att_today["weekly_off"],
            holiday_today=att_today["holiday"],
            pending_overtime=pending_ot,
            current_payroll_status=pr_status,
            current_payroll_net_paise=pr_net,
            current_payroll_count=pr_count,
        )
