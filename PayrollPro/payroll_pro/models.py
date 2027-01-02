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
    employees_with_salary: int = 0
    pending_revisions: int = 0
    pending_advances: int = 0
    outstanding_advance_paise: int = 0
    present_today: int = 0
    absent_today: int = 0
    on_leave_today: int = 0
    weekly_off_today: int = 0
    holiday_today: int = 0
    pending_overtime: int = 0
    current_payroll_status: str = "Not Started"
    current_payroll_net_paise: int = 0
    current_payroll_count: int = 0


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


# ---------------------------------------------------------------------------
# Phase 3: Salary Structure, Revisions, Advances, Recoveries & Ledger
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SalaryComponent:
    id: int
    code: str
    name: str
    component_type: str  # "EARNING" | "DEDUCTION"
    is_statutory: bool
    is_system: bool
    is_active: bool
    display_order: int
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class StatutoryRule:
    id: int
    code: str
    name: str
    description: str
    calculation_basis: str  # "BASIC" | "GROSS" | "FIXED"
    rate_percent: str
    wage_ceiling_paise: int
    fixed_amount_paise: int
    is_enabled: bool
    updated_by: int | None
    updated_at: str


@dataclass(frozen=True)
class SalaryStructureItem:
    component_id: int
    component_code: str
    component_name: str
    component_type: str
    is_statutory: bool
    entry_mode: str  # "MANUAL" | "STATUTORY"
    amount_paise: int


@dataclass(frozen=True)
class SalaryStructure:
    id: int
    structure_code: str
    employee_id: int
    emp_code: str
    employee_name: str
    department_name: str
    designation: str
    effective_date: str
    gross_paise: int
    total_deductions_paise: int
    net_paise: int
    is_current: bool
    source_type: str  # "INITIAL" | "EDIT" | "REVISION"
    remarks: str
    created_by: int | None
    created_by_name: str
    created_at: str
    updated_at: str
    items: tuple[SalaryStructureItem, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class SalaryRevision:
    id: int
    revision_code: str
    employee_id: int
    emp_code: str
    employee_name: str
    department_name: str
    previous_structure_id: int
    revised_structure_id: int | None
    effective_date: str
    previous_gross_paise: int
    revised_gross_paise: int
    increment_amount_paise: int
    increment_percent: str
    previous_net_paise: int
    revised_net_paise: int
    reason: str
    status: str  # "Pending" | "Approved" | "Rejected"
    proposed_items: tuple[SalaryStructureItem, ...]
    requested_by: int | None
    requested_by_name: str
    approved_by: int | None
    approved_by_name: str
    approved_at: str | None
    decision_remarks: str
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class EmployeeAdvance:
    id: int
    advance_number: str
    employee_id: int
    emp_code: str
    employee_name: str
    department_name: str
    advance_date: str
    amount_paise: int
    recovered_paise: int
    reason: str
    payment_mode_id: int
    payment_mode_name: str
    reference_number: str
    status: str  # Pending | Approved | Rejected | Paid | Partially Recovered | Fully Recovered
    remarks: str
    requested_by: int | None
    requested_by_name: str
    approved_by: int | None
    approved_by_name: str
    approved_at: str | None
    paid_by: int | None
    paid_by_name: str
    paid_at: str | None
    paid_reference: str
    decision_remarks: str
    created_at: str
    updated_at: str

    @property
    def outstanding_paise(self) -> int:
        if self.status in ("Paid", "Partially Recovered", "Fully Recovered"):
            return max(0, self.amount_paise - self.recovered_paise)
        return 0


@dataclass(frozen=True)
class AdvanceRecoveryAllocation:
    recovery_id: int
    advance_id: int
    advance_number: str
    amount_paise: int


@dataclass(frozen=True)
class AdvanceRecovery:
    id: int
    recovery_number: str
    employee_id: int
    emp_code: str
    employee_name: str
    department_name: str
    recovery_date: str
    amount_paise: int
    recovery_reference: str
    remarks: str
    recorded_by: int | None
    recorded_by_name: str
    created_at: str
    allocations: tuple[AdvanceRecoveryAllocation, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class LedgerTransaction:
    date: str
    tx_type: str
    reference: str
    description: str
    debit_paise: int  # Advance paid (increases balance owed)
    credit_paise: int  # Recovery recorded (reduces balance owed)
    running_balance_paise: int


@dataclass(frozen=True)
class EmployeeFinancialLedger:
    employee: Employee
    current_salary: SalaryStructure | None
    salary_history: list[SalaryStructure]
    revisions: list[SalaryRevision]
    advances: list[EmployeeAdvance]
    recoveries: list[AdvanceRecovery]
    total_paid_advances_paise: int
    total_recovered_paise: int
    outstanding_balance_paise: int
    transactions: list[LedgerTransaction]


@dataclass(frozen=True)
class TabularReportData:
    """Generic tabular report structure for Phase 3 Salary & Advance reports."""

    report_key: str
    title: str
    subtitle: str
    generated_at: str
    filter_summary: str
    headers: list[str]
    rows: list[list[str]]
    numeric_cols: frozenset[int]  # 0-based column indices aligned right / numeric in Excel
    summary_pairs: list[tuple[str, str]]
    # Optional raw values matrix for Excel numeric formatting (parallel to rows)
    excel_rows: list[list[Any]] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Phase 4: Attendance, Shifts, Holidays, Leaves, Biometric Import & Overtime
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class AttendanceSettings:
    working_days: tuple[str, ...]
    weekly_off_days: tuple[str, ...]
    full_day_minutes: int
    half_day_minutes: int
    grace_period_minutes: int
    duplicate_punch_window_seconds: int
    ot_enabled: bool
    ot_min_minutes: int
    ot_rate_normal_paise: int
    ot_rate_weekly_off_paise: int
    ot_rate_holiday_paise: int
    updated_by: int | None
    updated_at: str


@dataclass(frozen=True)
class Shift:
    id: int
    shift_code: str
    name: str
    start_time: str
    end_time: str
    break_minutes: int
    total_working_minutes: int
    grace_period_minutes: int
    is_overnight: bool
    is_active: bool
    created_by: int | None
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class ShiftAssignment:
    id: int
    employee_id: int
    emp_code: str
    employee_name: str
    department_name: str
    shift_id: int
    shift_code: str
    shift_name: str
    effective_from: str
    is_current: bool
    assigned_by_name: str
    created_at: str


@dataclass(frozen=True)
class Holiday:
    id: int
    name: str
    holiday_date: str
    holiday_type: str
    remarks: str
    is_active: bool
    created_by: int | None
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class AttendanceRecord:
    id: int
    employee_id: int
    emp_code: str
    employee_name: str
    department_name: str
    attendance_date: str
    shift_id: int
    shift_code: str
    shift_name: str
    in_time: str
    out_time: str
    break_minutes: int
    gross_minutes: int
    net_minutes: int
    late_minutes: int
    early_departure_minutes: int
    shortage_minutes: int
    extra_minutes: int
    status: str
    is_missing_punch: bool
    is_holiday: bool
    is_weekly_off: bool
    source: str
    approval_status: str
    approved_by_name: str
    approved_at: str | None
    remarks: str
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class AttendanceHistoryEntry:
    id: int
    attendance_id: int
    event_type: str
    summary: str
    changes: dict[str, Any]
    actor_user_id: int | None
    actor_username: str
    created_at: str


@dataclass(frozen=True)
class ImportRowIssue:
    row_number: int
    emp_code: str
    raw_value: str
    issue_type: str  # ERROR | DUPLICATE | MISSING_PUNCH
    message: str


@dataclass(frozen=True)
class ImportPreview:
    file_name: str
    file_type: str  # CSV | EXCEL
    total_rows: int
    valid_punches: list[tuple[int, str, str, str]]  # (employee_id, emp_code, punch_datetime_str, device_id)
    duplicate_count: int
    missing_punch_days: int
    issues: list[ImportRowIssue]
    daily_summaries: list[dict[str, Any]]


@dataclass(frozen=True)
class ImportBatch:
    id: int
    batch_code: str
    file_name: str
    file_type: str
    total_rows: int
    valid_punches: int
    duplicate_punches: int
    missing_punch_days: int
    error_count: int
    imported_by_name: str
    created_at: str


@dataclass(frozen=True)
class OvertimeRecord:
    id: int
    ot_code: str
    employee_id: int
    emp_code: str
    employee_name: str
    department_name: str
    ot_date: str
    ot_type: str  # Normal Day | Weekly Off | Holiday
    regular_minutes: int
    ot_minutes: int
    rate_paise_per_hr: int
    amount_paise: int
    reason: str
    status: str  # Pending | Approved | Rejected | Paid
    remarks: str
    requested_by_name: str
    approved_by_name: str
    approved_at: str | None
    decision_remarks: str
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class LeaveRecord:
    id: int
    leave_code: str
    employee_id: int
    emp_code: str
    employee_name: str
    department_name: str
    leave_date: str
    leave_type: str
    num_days: str
    reason: str
    approval_status: str  # Pending | Approved | Rejected
    requested_by_name: str
    approved_by_name: str
    approved_at: str | None
    decision_remarks: str
    created_at: str
    updated_at: str


# ---------------------------------------------------------------------------
# Phase 5: Monthly Payroll Processing, Statutory Config & Recovery Schedules
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class PayrollSettings:
    payroll_month: int
    payroll_year: int
    calc_method: str  # CALENDAR_DAYS | FIXED_DAYS | WORKING_DAYS
    standard_working_days: int
    rounding_mode: str  # NONE | NEAREST_RUPEE | ROUND_UP | ROUND_DOWN
    cutoff_day: int
    default_payment_mode_id: int | None
    default_payment_mode_name: str
    require_approval: bool
    auto_include_approved_ot: bool
    auto_apply_advance_schedule: bool
    updated_by: int | None
    updated_at: str


@dataclass(frozen=True)
class PayrollStatutoryConfig:
    id: int
    rule_code: str  # PF | ESI | PT
    name: str
    effective_from: str
    calc_basis: str  # BASIC | GROSS | FIXED
    eligible_categories: tuple[str, ...]
    wage_ceiling_paise: int
    employee_rate_percent: str
    employer_rate_percent: str
    fixed_employee_paise: int
    fixed_employer_paise: int
    is_enabled: bool
    updated_by: int | None
    updated_at: str


@dataclass(frozen=True)
class PayrollStatutoryHistoryEntry:
    id: int
    config_id: int
    rule_code: str
    snapshot: dict[str, Any]
    actor_username: str
    created_at: str


@dataclass(frozen=True)
class AdvanceRecoverySchedule:
    id: int
    schedule_code: str
    employee_id: int
    emp_code: str
    employee_name: str
    department_name: str
    monthly_amount_paise: int
    effective_from: str
    status: str  # Pending | Approved | Paused | Completed
    remarks: str
    requested_by_name: str
    approved_by_name: str
    approved_at: str | None
    outstanding_balance_paise: int
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class PayrollRun:
    id: int
    run_code: str
    period_year: int
    period_month: int
    department_id: int | None
    department_name: str
    status: str  # Draft | Calculated | Pending Approval | Approved | Finalized | Paid | Reopened
    calc_method: str
    rounding_mode: str
    employee_count: int
    total_gross_paise: int
    total_deductions_paise: int
    total_net_paise: int
    total_employer_pf_paise: int
    total_employer_esi_paise: int
    total_employer_pt_paise: int
    error_count: int
    warning_count: int
    payment_date: str | None
    payment_mode_id: int | None
    payment_mode_name: str
    payment_reference: str
    reopen_reason: str
    remarks: str
    created_by_name: str
    approved_by_name: str
    approved_at: str | None
    finalized_by_name: str
    finalized_at: str | None
    paid_by_name: str
    paid_at: str | None
    reopened_by_name: str
    reopened_at: str | None
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class PayrollRecord:
    id: int
    run_id: int
    period_year: int
    period_month: int
    employee_id: int
    emp_code: str
    employee_name: str
    department_id: int
    department_name: str
    designation: str
    category_name: str
    salary_structure_id: int | None
    salary_structure_code: str
    calendar_days: int
    scheduled_working_days: str
    divisor_days: str
    active_days_in_period: str
    present_days: str
    paid_leave_days: str
    lop_days: str
    weekly_off_days: str
    holiday_days: str
    payable_days: str
    basic_paise: int
    hra_paise: int
    conveyance_paise: int
    other_allowance_paise: int
    special_allowance_paise: int
    other_earnings_paise: int
    overtime_minutes: int
    overtime_paise: int
    gross_earnings_paise: int
    employee_pf_paise: int
    employee_esi_paise: int
    employee_pt_paise: int
    lop_deduction_paise: int
    advance_recovery_paise: int
    other_deductions_paise: int
    total_deductions_paise: int
    net_salary_paise: int
    rounding_diff_paise: int
    employer_pf_paise: int
    employer_esi_paise: int
    employer_pt_paise: int
    manual_advance_override: bool
    recovery_posted_id: int | None
    payment_status: str  # Unpaid | Paid
    payment_date: str | None
    payment_mode_id: int | None
    payment_mode_name: str
    payment_reference: str
    snapshot: dict[str, Any]
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class PayrollValidationIssue:
    id: int
    run_id: int
    employee_id: int | None
    emp_code: str
    severity: str  # ERROR | WARNING
    code: str
    message: str
    is_overridden: bool
    override_remarks: str
    overridden_by_name: str
    overridden_at: str | None
    created_at: str


@dataclass(frozen=True)
class PayrollHistoryEntry:
    id: int
    run_id: int
    event_type: str
    from_status: str
    to_status: str
    summary: str
    details: dict[str, Any]
    actor_username: str
    created_at: str


# ---------------------------------------------------------------------------
# Phase 6: Payslips, Document Archive, Salary Payments & Bank Transfer Export
# ---------------------------------------------------------------------------


def mask_account_number(account_number: str) -> str:
    """Mask bank account number keeping only the last 4 digits visible."""
    clean = (account_number or "").strip()
    if not clean:
        return ""
    if len(clean) <= 4:
        return "*" * len(clean)
    return "*" * (len(clean) - 4) + clean[-4:]


@dataclass(frozen=True)
class PayslipSettings:
    company_name: str
    company_address: str
    company_logo_path: str
    company_phone: str
    company_email: str
    payslip_title: str
    currency_symbol: str
    signatory_name: str
    signatory_designation: str
    footer_text: str
    archive_dir: str
    paper_size: str  # A4 | LETTER
    show_employer_contrib: bool
    updated_by: int | None
    updated_at: str


@dataclass(frozen=True)
class EmployeeBankDetail:
    id: int
    employee_id: int
    emp_code: str
    employee_name: str
    department_name: str
    account_holder_name: str
    bank_name: str
    account_number: str  # raw value only for authorized bank export; UI shows masked_account_number
    ifsc_code: str
    branch: str
    updated_at: str

    @property
    def masked_account_number(self) -> str:
        return mask_account_number(self.account_number)


@dataclass(frozen=True)
class BankExportTemplate:
    id: int
    template_name: str
    file_format: str  # EXCEL | CSV
    columns: tuple[tuple[str, str], ...]  # (output_header, source_field_key)
    is_default: bool
    updated_at: str


@dataclass(frozen=True)
class PayslipRecord:
    id: int
    payslip_code: str
    payroll_record_id: int | None
    run_id: int
    run_code: str
    employee_id: int
    emp_code: str
    employee_name: str
    department_name: str
    designation: str
    period_year: int
    period_month: int
    financial_year: str
    version: int
    is_latest: bool
    gross_earnings_paise: int
    total_deductions_paise: int
    net_salary_paise: int
    file_path: str
    sha256: str
    generated_by_name: str
    generated_at: str
    remarks: str


@dataclass(frozen=True)
class SalaryPaymentRecord:
    id: int
    payroll_record_id: int | None
    employee_id: int
    emp_code: str
    employee_name: str
    department_name: str
    period_year: int
    period_month: int
    net_salary_paise: int
    payment_mode_id: int | None
    payment_mode_name: str
    payment_date: str | None
    transaction_reference: str
    status: str  # Pending | Paid | Failed | Cancelled
    remarks: str
    updated_by_name: str
    created_at: str
    updated_at: str


