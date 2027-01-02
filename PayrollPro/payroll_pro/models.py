"""Typed domain models (dataclasses) shared across layers."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


@dataclass(frozen=True)
class PermissionDef:
    """Definition of a system permission."""

    code: str
    name: str
    module: str
    description: str
    phase: int = 1


@dataclass(frozen=True)
class Role:
    """User role entity."""

    id: int
    code: str
    name: str
    description: str
    is_system: bool
    created_at: str
    permissions: frozenset[str] = field(default_factory=frozenset)


@dataclass(frozen=True)
class User:
    """User account entity (never exposes password hash to UI callers)."""

    id: int
    username: str
    full_name: str
    role_id: int
    role_code: str
    role_name: str
    is_active: bool
    must_change_password: bool
    failed_login_attempts: int
    locked_until: str | None
    last_login_at: str | None
    password_changed_at: str | None
    created_by: int | None
    created_at: str
    updated_at: str

    def is_locked(self, now: datetime | None = None) -> bool:
        if not self.locked_until:
            return False
        from payroll_pro.time_utils import parse_iso_utc, utc_now

        lock_dt = parse_iso_utc(self.locked_until)
        if lock_dt is None:
            return False
        ref = now if now is not None else utc_now()
        if ref.tzinfo is None:
            from datetime import timezone

            ref = ref.replace(tzinfo=timezone.utc)
        return lock_dt > ref

    @property
    def status_label(self) -> str:
        if not self.is_active:
            return "Inactive"
        if self.is_locked():
            return "Locked"
        if self.must_change_password:
            return "Password Reset"
        return "Active"


@dataclass(frozen=True)
class SessionContext:
    """Represents the currently authenticated desktop user session."""

    user: User
    permissions: frozenset[str]
    login_at: str

    def has_permission(self, permission_code: str) -> bool:
        return permission_code in self.permissions


@dataclass(frozen=True)
class AuditLogEntry:
    """Immutable audit log entry."""

    id: int
    timestamp: str
    actor_user_id: int | None
    actor_username: str
    action: str
    entity_type: str | None
    entity_id: str | None
    status: str
    details: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class AuditFilter:
    """Filter criteria for querying audit logs."""

    search: str = ""
    action: str = ""
    status: str = ""
    actor_username: str = ""
    date_from: str = ""
    date_to: str = ""
    limit: int = 100
    offset: int = 0


@dataclass(frozen=True)
class BackupInfo:
    """Metadata describing a database backup file."""

    file_name: str
    file_path: str
    backup_type: str
    size_bytes: int
    sha256: str
    integrity_status: str
    created_at: str
    created_by_name: str = ""
    notes: str = ""


@dataclass(frozen=True)
class DashboardSummary:
    """Aggregated Phase 1 metrics shown on the dashboard."""

    company_name: str
    salary_period_label: str
    max_employees: int
    deployment_mode: str
    schema_version: int
    total_users: int
    active_users: int
    inactive_users: int
    locked_users: int
    active_admins: int
    total_audit_events: int
    today_audit_events: int
    db_path: str
    db_size_bytes: int
    db_integrity: str
    last_backup_at: str | None
    last_backup_file: str | None
    total_backups: int
    recent_logs: list[AuditLogEntry]
    total_employees: int = 0
    active_employees: int = 0
    inactive_employees: int = 0
    total_departments: int = 0
    active_departments: int = 0
    total_categories: int = 0
    total_payment_modes: int = 0


@dataclass(frozen=True)
class MasterItem:
    """Shared domain entity for Department, Employee Category, and Payment Mode."""

    id: int
    name: str
    description: str
    is_active: bool
    created_by: int | None
    created_at: str
    updated_at: str
    is_system: bool = False
    usage_count: int = 0


@dataclass(frozen=True)
class Employee:
    """Employee master record (Phase 2 scope — excludes bank/salary/docs)."""

    id: int
    emp_code: str
    full_name: str
    gender: str
    date_of_birth: str
    date_of_joining: str
    department_id: int
    department_name: str
    designation: str
    category_id: int
    category_name: str
    mobile_number: str
    address: str
    is_active: bool
    deactivated_at: str | None
    created_by: int | None
    created_at: str
    updated_at: str

    @property
    def status_label(self) -> str:
        return "Active" if self.is_active else "Inactive"


@dataclass(frozen=True)
class EmployeeHistoryEntry:
    """Immutable change history record for an employee."""

    id: int
    employee_id: int
    event_type: str
    summary: str
    changes: dict[str, Any]
    actor_user_id: int | None
    actor_username: str
    created_at: str


@dataclass(frozen=True)
class EmployeeFilter:
    """Filter and pagination parameters for querying employees."""

    search: str = ""
    department_id: int | None = None
    category_id: int | None = None
    status: str = ""  # "", "Active", "Inactive"
    limit: int = 50
    offset: int = 0


@dataclass(frozen=True)
class EmployeeReportData:
    """Structured report dataset ready for UI preview, Excel, PDF, and Print."""

    report_key: str
    title: str
    subtitle: str
    generated_at: str
    filter_summary: str
    employees: list[Employee]
    group_counts: list[tuple[str, int, int, int]]  # (label, total, active, inactive)
    total_count: int
    active_count: int
    inactive_count: int
