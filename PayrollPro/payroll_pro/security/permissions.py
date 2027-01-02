"""Role-based access control (RBAC) permission registry and guards."""

from __future__ import annotations

from payroll_pro.exceptions import AuthorizationError
from payroll_pro.models import PermissionDef, SessionContext


class RoleCode:
    ADMIN = "ADMIN"
    PAYROLL_MANAGER = "PAYROLL_MANAGER"
    DATA_ENTRY = "DATA_ENTRY"
    VIEWER = "VIEWER"


class Permission:
    # Phase 1 active permissions
    DASHBOARD_VIEW = "dashboard.view"
    PASSWORD_CHANGE_OWN = "password.change_own"
    SETTINGS_VIEW = "settings.view"
    USERS_VIEW = "users.view"
    USERS_MANAGE = "users.manage"
    ROLES_VIEW = "roles.view"
    AUDIT_VIEW = "audit.view"
    BACKUP_CREATE = "backup.create"
    BACKUP_RESTORE = "backup.restore"

    # Phase 2 & 3 active permissions
    MASTERS_MANAGE = "masters.manage"
    EMPLOYEES_VIEW = "employees.view"
    EMPLOYEES_MANAGE = "employees.manage"
    SALARY_VIEW = "salary.view"
    SALARY_MANAGE = "salary.manage"
    ADVANCES_VIEW = "advances.view"
    ADVANCES_MANAGE = "advances.manage"
    ATTENDANCE_VIEW = "attendance.view"
    ATTENDANCE_MANAGE = "attendance.manage"
    ATTENDANCE_SETTINGS_MANAGE = "attendance.settings"
    OVERTIME_APPROVE = "overtime.approve"
    PAYROLL_VIEW = "payroll.view"
    PAYROLL_PREPARE = "payroll.prepare"
    PAYROLL_FINALIZE = "payroll.finalize"
    PAYROLL_SETTINGS_MANAGE = "payroll.settings"
    PAYROLL_REOPEN = "payroll.reopen"
    PAYSLIP_VIEW = "payslip.view"
    PAYSLIP_GENERATE = "payslip.generate"
    PAYSLIP_SETTINGS_MANAGE = "payslip.settings"
    PAYMENTS_MANAGE = "payments.manage"
    BANK_DETAILS_MANAGE = "bank.manage"
    BANK_EXPORT = "bank.export"
    REPORTS_VIEW = "reports.view"
    REPORTS_EXPORT = "reports.export"


PERMISSION_DEFINITIONS: tuple[PermissionDef, ...] = (
    # Phase 1
    PermissionDef(Permission.DASHBOARD_VIEW, "View Dashboard", "Core", "Access the main workspace dashboard.", 1),
    PermissionDef(Permission.PASSWORD_CHANGE_OWN, "Change Own Password", "Account", "Update own login password.", 1),
    PermissionDef(Permission.SETTINGS_VIEW, "View Company Settings", "Core", "View company and system configuration.", 1),
    PermissionDef(Permission.USERS_VIEW, "View Users", "Administration", "View user accounts and account status.", 1),
    PermissionDef(Permission.USERS_MANAGE, "Manage Users", "Administration", "Create, edit, reset passwords, and activate/deactivate users.", 1),
    PermissionDef(Permission.ROLES_VIEW, "View Roles & Permissions", "Administration", "Inspect the role-based permission matrix.", 1),
    PermissionDef(Permission.AUDIT_VIEW, "View Audit Logs", "Administration", "Browse and filter system audit logs.", 1),
    PermissionDef(Permission.BACKUP_CREATE, "Create Backup", "Database", "Create and verify manual database backups.", 1),
    PermissionDef(Permission.BACKUP_RESTORE, "Restore Backup", "Database", "Restore payroll_pro.db from a verified backup file.", 1),
    # Phase 2
    PermissionDef(Permission.MASTERS_MANAGE, "Manage Masters", "Phase 2: Masters", "Manage departments, categories, and payment modes.", 2),
    PermissionDef(Permission.EMPLOYEES_VIEW, "View Employees", "Phase 2: Employees", "View employee master records.", 2),
    PermissionDef(Permission.EMPLOYEES_MANAGE, "Manage Employees", "Phase 2: Employees", "Add and edit employee master records.", 2),
    # Phase 3
    PermissionDef(Permission.SALARY_VIEW, "View Salary & Revisions", "Phase 3: Compensation", "View salary structures, revisions, and employee financial ledger.", 3),
    PermissionDef(Permission.SALARY_MANAGE, "Manage Salary & Revisions", "Phase 3: Compensation", "Configure components, statutory rules, salary structures, and revisions.", 3),
    PermissionDef(Permission.ADVANCES_VIEW, "View Advances", "Phase 3: Compensation", "View employee salary advances and recoveries.", 3),
    PermissionDef(Permission.ADVANCES_MANAGE, "Manage Advances & Recoveries", "Phase 3: Compensation", "Request, approve, pay, and recover employee advances.", 3),
    # Phase 4
    PermissionDef(Permission.ATTENDANCE_VIEW, "View Attendance & OT", "Phase 4: Attendance", "View shifts, attendance, holidays, leaves, overtime, and reports.", 4),
    PermissionDef(Permission.ATTENDANCE_MANAGE, "Enter Attendance & OT", "Phase 4: Attendance", "Record attendance, import biometric logs, and submit overtime/leaves.", 4),
    PermissionDef(Permission.ATTENDANCE_SETTINGS_MANAGE, "Configure Attendance Settings", "Phase 4: Attendance", "Configure working days, weekly offs, hours, grace period, and OT rates.", 4),
    PermissionDef(Permission.OVERTIME_APPROVE, "Approve Attendance, OT & Leaves", "Phase 4: Attendance", "Manage shifts/holidays and approve attendance, overtime, and leaves.", 4),
    # Phase 5
    PermissionDef(Permission.PAYROLL_VIEW, "View Payroll", "Phase 5: Payroll", "View monthly payroll registers, validations, and reports.", 5),
    PermissionDef(Permission.PAYROLL_PREPARE, "Prepare Monthly Payroll", "Phase 5: Payroll", "Generate, recalculate, submit, and manage recovery schedules for payroll.", 5),
    PermissionDef(Permission.PAYROLL_FINALIZE, "Approve & Finalize Payroll", "Phase 5: Payroll", "Approve, finalize, override eligible warnings, and record payroll payments.", 5),
    PermissionDef(Permission.PAYROLL_SETTINGS_MANAGE, "Configure Payroll & Statutory", "Phase 5: Payroll", "Configure payroll settings and employee/employer statutory deduction rules.", 5),
    PermissionDef(Permission.PAYROLL_REOPEN, "Reopen Finalized Payroll", "Phase 5: Payroll", "Controlled reopening of finalized payroll with mandatory reason.", 5),
    # Phase 6
    PermissionDef(Permission.PAYSLIP_VIEW, "View Payslips & Archive", "Phase 6: Documents", "View payslip history, payment register, and management reports.", 6),
    PermissionDef(Permission.PAYSLIP_GENERATE, "Generate Payslips", "Phase 6: Documents", "Generate, preview, print, and regenerate finalized payslip PDFs.", 6),
    PermissionDef(Permission.PAYSLIP_SETTINGS_MANAGE, "Configure Payslips & Templates", "Phase 6: Documents", "Edit company payslip branding, archive directory, and bank export templates.", 6),
    PermissionDef(Permission.PAYMENTS_MANAGE, "Manage Salary Payments", "Phase 6: Documents", "Record and update Cash/Bank salary payment statuses and references.", 6),
    PermissionDef(Permission.BANK_DETAILS_MANAGE, "Manage Employee Bank Details", "Phase 6: Documents", "Store and update employee bank account details (masked in views).", 6),
    PermissionDef(Permission.BANK_EXPORT, "Export Bank Transfer Files", "Phase 6: Documents", "Export bank salary transfer sheets to Excel or CSV.", 6),
    PermissionDef(Permission.REPORTS_VIEW, "View Reports", "Phase 6: Reports", "View salary, advance, and statutory/register reports.", 6),
    PermissionDef(Permission.REPORTS_EXPORT, "Export Reports", "Phase 6: Reports", "Export reports to Excel or PDF.", 6),
)

PERMISSION_PHASE_MAP: dict[str, int] = {p.code: p.phase for p in PERMISSION_DEFINITIONS}

ROLE_DEFINITIONS: tuple[tuple[str, str, str], ...] = (
    (
        RoleCode.ADMIN,
        "Administrator",
        "Full system access including settings, user management, approvals, audit logs, and restore.",
    ),
    (
        RoleCode.PAYROLL_MANAGER,
        "Payroll Manager",
        "Manages employees, compensation, advances, shifts, attendance approvals, payroll, payslips, and reports.",
    ),
    (
        RoleCode.DATA_ENTRY,
        "Data Entry",
        "Operational data entry access for attendance, imports, overtime/leave requests, and views.",
    ),
    (
        RoleCode.VIEWER,
        "Viewer",
        "Read-only access to dashboard, permissions matrix, employees, salary, attendance, payroll, and reports.",
    ),
)

ROLE_PERMISSION_MATRIX: dict[str, frozenset[str]] = {
    RoleCode.ADMIN: frozenset(p.code for p in PERMISSION_DEFINITIONS),
    RoleCode.PAYROLL_MANAGER: frozenset(
        {
            # Phase 1
            Permission.DASHBOARD_VIEW,
            Permission.PASSWORD_CHANGE_OWN,
            Permission.SETTINGS_VIEW,
            Permission.USERS_VIEW,
            Permission.ROLES_VIEW,
            Permission.AUDIT_VIEW,
            Permission.BACKUP_CREATE,
            # Phase 2 & 3
            Permission.MASTERS_MANAGE,
            Permission.EMPLOYEES_VIEW,
            Permission.EMPLOYEES_MANAGE,
            Permission.SALARY_VIEW,
            Permission.SALARY_MANAGE,
            Permission.ADVANCES_VIEW,
            Permission.ADVANCES_MANAGE,
            # Phase 4
            Permission.ATTENDANCE_VIEW,
            Permission.ATTENDANCE_MANAGE,
            Permission.OVERTIME_APPROVE,
            # Phase 5
            Permission.PAYROLL_VIEW,
            Permission.PAYROLL_PREPARE,
            Permission.PAYROLL_FINALIZE,
            # Phase 6
            Permission.PAYSLIP_VIEW,
            Permission.PAYSLIP_GENERATE,
            Permission.PAYMENTS_MANAGE,
            Permission.BANK_DETAILS_MANAGE,
            Permission.BANK_EXPORT,
            Permission.REPORTS_VIEW,
            Permission.REPORTS_EXPORT,
        }
    ),
    RoleCode.DATA_ENTRY: frozenset(
        {
            # Phase 1
            Permission.DASHBOARD_VIEW,
            Permission.PASSWORD_CHANGE_OWN,
            Permission.SETTINGS_VIEW,
            # Phase 2, 3 & 4
            Permission.EMPLOYEES_VIEW,
            Permission.ADVANCES_VIEW,
            Permission.ATTENDANCE_VIEW,
            Permission.ATTENDANCE_MANAGE,
        }
    ),
    RoleCode.VIEWER: frozenset(
        {
            # Phase 1
            Permission.DASHBOARD_VIEW,
            Permission.PASSWORD_CHANGE_OWN,
            Permission.SETTINGS_VIEW,
            Permission.ROLES_VIEW,
            # Phase 2, 3, 4, 5 & 6 (read-only)
            Permission.EMPLOYEES_VIEW,
            Permission.SALARY_VIEW,
            Permission.ATTENDANCE_VIEW,
            Permission.PAYROLL_VIEW,
            Permission.PAYSLIP_VIEW,
            Permission.REPORTS_VIEW,
        }
    ),
}


def get_permission_label(code: str) -> str:
    for p in PERMISSION_DEFINITIONS:
        if p.code == code:
            return p.name
    return code


def require_permission(session: SessionContext | None, permission_code: str) -> SessionContext:
    """Enforce that a valid session holds the requested permission."""
    if session is None:
        raise AuthorizationError("Authentication is required to perform this action.")
    if not session.has_permission(permission_code):
        label = get_permission_label(permission_code)
        raise AuthorizationError(
            f"Access denied: your role ({session.user.role_name}) does not have permission to '{label}'."
        )
    return session
