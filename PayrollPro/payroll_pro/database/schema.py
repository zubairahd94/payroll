"""Database schema creation, migrations, and initial seed data."""

from __future__ import annotations

import json
import sqlite3

from payroll_pro.config import (
    COMPANY_NAME,
    CURRENT_PHASE,
    DEPLOYMENT_MODE,
    MAX_EMPLOYEES,
    SALARY_PERIOD_TYPE,
)
from payroll_pro.database.connection import DatabaseManager
from payroll_pro.exceptions import DatabaseError
from payroll_pro.security.permissions import (
    PERMISSION_DEFINITIONS,
    ROLE_DEFINITIONS,
    ROLE_PERMISSION_MATRIX,
)
from payroll_pro.time_utils import utc_now_iso

LATEST_SCHEMA_VERSION = 6

REQUIRED_TABLES: frozenset[str] = frozenset(
    {
        "schema_migrations",
        "roles",
        "permissions",
        "role_permissions",
        "users",
        "audit_logs",
        "app_settings",
        "backup_history",
    }
)

PHASE2_TABLES: frozenset[str] = frozenset(
    {
        "id_sequences",
        "departments",
        "employee_categories",
        "payment_modes",
        "employees",
        "employee_history",
    }
)

PHASE3_TABLES: frozenset[str] = frozenset(
    {
        "salary_components",
        "statutory_rules",
        "salary_structures",
        "salary_structure_items",
        "salary_revisions",
        "employee_advances",
        "advance_recoveries",
        "advance_recovery_allocations",
    }
)

PHASE4_TABLES: frozenset[str] = frozenset(
    {
        "attendance_settings",
        "shifts",
        "employee_shift_assignments",
        "holidays",
        "attendance_records",
        "attendance_history",
        "attendance_import_batches",
        "attendance_punches",
        "overtime_records",
        "leave_records",
    }
)

PHASE5_TABLES: frozenset[str] = frozenset(
    {
        "payroll_settings",
        "payroll_statutory_configs",
        "payroll_statutory_history",
        "advance_recovery_schedules",
        "payroll_runs",
        "payroll_records",
        "payroll_record_overtime_links",
        "payroll_record_validations",
        "payroll_history",
    }
)

PHASE6_TABLES: frozenset[str] = frozenset(
    {
        "payslip_settings",
        "employee_bank_details",
        "bank_export_templates",
        "payslips",
        "salary_payments",
    }
)

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version      INTEGER PRIMARY KEY,
    description  TEXT NOT NULL,
    applied_at   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS roles (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    code         TEXT NOT NULL UNIQUE,
    name         TEXT NOT NULL,
    description  TEXT NOT NULL,
    is_system    INTEGER NOT NULL DEFAULT 1 CHECK (is_system IN (0, 1)),
    created_at   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS permissions (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    code         TEXT NOT NULL UNIQUE,
    name         TEXT NOT NULL,
    module       TEXT NOT NULL,
    description  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS role_permissions (
    role_id        INTEGER NOT NULL,
    permission_id  INTEGER NOT NULL,
    PRIMARY KEY (role_id, permission_id),
    FOREIGN KEY (role_id) REFERENCES roles(id) ON DELETE CASCADE,
    FOREIGN KEY (permission_id) REFERENCES permissions(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS users (
    id                     INTEGER PRIMARY KEY AUTOINCREMENT,
    username               TEXT NOT NULL UNIQUE COLLATE NOCASE,
    full_name              TEXT NOT NULL,
    password_hash          TEXT NOT NULL,
    role_id                INTEGER NOT NULL,
    is_active              INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    must_change_password   INTEGER NOT NULL DEFAULT 0 CHECK (must_change_password IN (0, 1)),
    failed_login_attempts  INTEGER NOT NULL DEFAULT 0,
    locked_until           TEXT,
    last_login_at          TEXT,
    password_changed_at    TEXT,
    created_by             INTEGER,
    created_at             TEXT NOT NULL,
    updated_at             TEXT NOT NULL,
    FOREIGN KEY (role_id) REFERENCES roles(id),
    FOREIGN KEY (created_by) REFERENCES users(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS audit_logs (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp       TEXT NOT NULL,
    actor_user_id   INTEGER,
    actor_username  TEXT NOT NULL,
    action          TEXT NOT NULL,
    entity_type     TEXT,
    entity_id       TEXT,
    status          TEXT NOT NULL,
    details_json    TEXT,
    FOREIGN KEY (actor_user_id) REFERENCES users(id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_audit_logs_timestamp ON audit_logs(timestamp DESC);
CREATE INDEX IF NOT EXISTS idx_audit_logs_action ON audit_logs(action);
CREATE INDEX IF NOT EXISTS idx_audit_logs_actor ON audit_logs(actor_username);
CREATE INDEX IF NOT EXISTS idx_users_role_active ON users(role_id, is_active);

CREATE TABLE IF NOT EXISTS app_settings (
    key         TEXT PRIMARY KEY,
    value       TEXT NOT NULL,
    updated_at  TEXT NOT NULL,
    updated_by  INTEGER,
    FOREIGN KEY (updated_by) REFERENCES users(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS backup_history (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    file_name         TEXT NOT NULL,
    file_path         TEXT NOT NULL,
    backup_type       TEXT NOT NULL,
    size_bytes        INTEGER NOT NULL,
    sha256            TEXT NOT NULL,
    integrity_status  TEXT NOT NULL,
    created_by        INTEGER,
    created_at        TEXT NOT NULL,
    notes             TEXT,
    FOREIGN KEY (created_by) REFERENCES users(id) ON DELETE SET NULL
);
"""

_MIGRATION_V2_SQL = """
CREATE TABLE IF NOT EXISTS id_sequences (
    name        TEXT PRIMARY KEY,
    last_value  INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS departments (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    name         TEXT NOT NULL UNIQUE COLLATE NOCASE,
    description  TEXT NOT NULL DEFAULT '',
    is_active    INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    created_by   INTEGER,
    created_at   TEXT NOT NULL,
    updated_at   TEXT NOT NULL,
    FOREIGN KEY (created_by) REFERENCES users(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS employee_categories (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    name         TEXT NOT NULL UNIQUE COLLATE NOCASE,
    description  TEXT NOT NULL DEFAULT '',
    is_system    INTEGER NOT NULL DEFAULT 0 CHECK (is_system IN (0, 1)),
    is_active    INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    created_by   INTEGER,
    created_at   TEXT NOT NULL,
    updated_at   TEXT NOT NULL,
    FOREIGN KEY (created_by) REFERENCES users(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS payment_modes (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    name         TEXT NOT NULL UNIQUE COLLATE NOCASE,
    description  TEXT NOT NULL DEFAULT '',
    is_system    INTEGER NOT NULL DEFAULT 0 CHECK (is_system IN (0, 1)),
    is_active    INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    created_by   INTEGER,
    created_at   TEXT NOT NULL,
    updated_at   TEXT NOT NULL,
    FOREIGN KEY (created_by) REFERENCES users(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS employees (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    emp_code        TEXT NOT NULL UNIQUE COLLATE NOCASE,
    full_name       TEXT NOT NULL,
    gender          TEXT NOT NULL CHECK (gender IN ('Male', 'Female', 'Other')),
    date_of_birth   TEXT NOT NULL,
    date_of_joining TEXT NOT NULL,
    department_id   INTEGER NOT NULL,
    designation     TEXT NOT NULL,
    category_id     INTEGER NOT NULL,
    mobile_number   TEXT NOT NULL DEFAULT '',
    address         TEXT NOT NULL DEFAULT '',
    is_active       INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    deactivated_at  TEXT,
    created_by      INTEGER,
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL,
    FOREIGN KEY (department_id) REFERENCES departments(id),
    FOREIGN KEY (category_id) REFERENCES employee_categories(id),
    FOREIGN KEY (created_by) REFERENCES users(id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_employees_name ON employees(full_name COLLATE NOCASE);
CREATE INDEX IF NOT EXISTS idx_employees_department ON employees(department_id);
CREATE INDEX IF NOT EXISTS idx_employees_category ON employees(category_id);
CREATE INDEX IF NOT EXISTS idx_employees_active ON employees(is_active);

CREATE TABLE IF NOT EXISTS employee_history (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    employee_id     INTEGER NOT NULL,
    event_type      TEXT NOT NULL,
    summary         TEXT NOT NULL,
    changes_json    TEXT,
    actor_user_id   INTEGER,
    actor_username  TEXT NOT NULL,
    created_at      TEXT NOT NULL,
    FOREIGN KEY (employee_id) REFERENCES employees(id) ON DELETE CASCADE,
    FOREIGN KEY (actor_user_id) REFERENCES users(id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_employee_history_emp ON employee_history(employee_id, id DESC);
"""

PREDEFINED_CATEGORIES: tuple[tuple[str, str], ...] = (
    ("ESI", "Covered under Employees' State Insurance (ESI)."),
    ("PF", "Covered under Provident Fund (PF)."),
    ("ESI + PF", "Covered under both ESI and Provident Fund."),
    ("Non", "Non-statutory employee category (neither ESI nor PF)."),
)

PREDEFINED_PAYMENT_MODES: tuple[tuple[str, str], ...] = (
    ("Cash", "Salary disbursement by cash."),
    ("Bank", "Salary disbursement via bank transfer."),
)

_MIGRATION_V3_SQL = """
CREATE TABLE IF NOT EXISTS salary_components (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    code            TEXT NOT NULL UNIQUE COLLATE NOCASE,
    name            TEXT NOT NULL UNIQUE COLLATE NOCASE,
    component_type  TEXT NOT NULL CHECK (component_type IN ('EARNING', 'DEDUCTION')),
    is_statutory    INTEGER NOT NULL DEFAULT 0 CHECK (is_statutory IN (0, 1)),
    is_system       INTEGER NOT NULL DEFAULT 0 CHECK (is_system IN (0, 1)),
    is_active       INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    display_order   INTEGER NOT NULL DEFAULT 100,
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS statutory_rules (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    code               TEXT NOT NULL UNIQUE COLLATE NOCASE,
    name               TEXT NOT NULL,
    description        TEXT NOT NULL DEFAULT '',
    calculation_basis  TEXT NOT NULL DEFAULT 'BASIC' CHECK (calculation_basis IN ('BASIC', 'GROSS', 'FIXED')),
    rate_percent       TEXT NOT NULL DEFAULT '0.00',
    wage_ceiling_paise INTEGER NOT NULL DEFAULT 0 CHECK (wage_ceiling_paise >= 0),
    fixed_amount_paise INTEGER NOT NULL DEFAULT 0 CHECK (fixed_amount_paise >= 0),
    is_enabled         INTEGER NOT NULL DEFAULT 0 CHECK (is_enabled IN (0, 1)),
    updated_by         INTEGER,
    updated_at         TEXT NOT NULL,
    FOREIGN KEY (updated_by) REFERENCES users(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS salary_structures (
    id                      INTEGER PRIMARY KEY AUTOINCREMENT,
    structure_code          TEXT NOT NULL UNIQUE COLLATE NOCASE,
    employee_id             INTEGER NOT NULL,
    effective_date          TEXT NOT NULL,
    gross_paise             INTEGER NOT NULL CHECK (gross_paise >= 0),
    total_deductions_paise  INTEGER NOT NULL CHECK (total_deductions_paise >= 0),
    net_paise               INTEGER NOT NULL,
    is_current              INTEGER NOT NULL DEFAULT 1 CHECK (is_current IN (0, 1)),
    source_type             TEXT NOT NULL CHECK (source_type IN ('INITIAL', 'EDIT', 'REVISION')),
    remarks                 TEXT NOT NULL DEFAULT '',
    created_by              INTEGER,
    created_at              TEXT NOT NULL,
    updated_at              TEXT NOT NULL,
    FOREIGN KEY (employee_id) REFERENCES employees(id),
    FOREIGN KEY (created_by) REFERENCES users(id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_salary_structures_emp ON salary_structures(employee_id, id DESC);
CREATE INDEX IF NOT EXISTS idx_salary_structures_current ON salary_structures(employee_id, is_current);

CREATE TABLE IF NOT EXISTS salary_structure_items (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    structure_id    INTEGER NOT NULL,
    component_id    INTEGER NOT NULL,
    component_code  TEXT NOT NULL,
    component_name  TEXT NOT NULL,
    component_type  TEXT NOT NULL CHECK (component_type IN ('EARNING', 'DEDUCTION')),
    is_statutory    INTEGER NOT NULL DEFAULT 0 CHECK (is_statutory IN (0, 1)),
    entry_mode      TEXT NOT NULL DEFAULT 'MANUAL' CHECK (entry_mode IN ('MANUAL', 'STATUTORY')),
    amount_paise    INTEGER NOT NULL CHECK (amount_paise >= 0),
    UNIQUE (structure_id, component_id),
    FOREIGN KEY (structure_id) REFERENCES salary_structures(id) ON DELETE CASCADE,
    FOREIGN KEY (component_id) REFERENCES salary_components(id)
);

CREATE TABLE IF NOT EXISTS salary_revisions (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    revision_code         TEXT NOT NULL UNIQUE COLLATE NOCASE,
    employee_id           INTEGER NOT NULL,
    previous_structure_id INTEGER NOT NULL,
    revised_structure_id  INTEGER,
    effective_date        TEXT NOT NULL,
    previous_gross_paise  INTEGER NOT NULL CHECK (previous_gross_paise >= 0),
    revised_gross_paise   INTEGER NOT NULL CHECK (revised_gross_paise >= 0),
    increment_amount_paise INTEGER NOT NULL,
    increment_percent     TEXT NOT NULL,
    previous_net_paise    INTEGER NOT NULL,
    revised_net_paise     INTEGER NOT NULL,
    reason                TEXT NOT NULL,
    status                TEXT NOT NULL CHECK (status IN ('Pending', 'Approved', 'Rejected')),
    proposed_items_json   TEXT NOT NULL,
    requested_by          INTEGER,
    approved_by           INTEGER,
    approved_at           TEXT,
    decision_remarks      TEXT NOT NULL DEFAULT '',
    created_at            TEXT NOT NULL,
    updated_at            TEXT NOT NULL,
    FOREIGN KEY (employee_id) REFERENCES employees(id),
    FOREIGN KEY (previous_structure_id) REFERENCES salary_structures(id),
    FOREIGN KEY (revised_structure_id) REFERENCES salary_structures(id),
    FOREIGN KEY (requested_by) REFERENCES users(id) ON DELETE SET NULL,
    FOREIGN KEY (approved_by) REFERENCES users(id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_salary_revisions_emp ON salary_revisions(employee_id, id DESC);
CREATE INDEX IF NOT EXISTS idx_salary_revisions_status ON salary_revisions(status);
CREATE INDEX IF NOT EXISTS idx_salary_revisions_date ON salary_revisions(effective_date);

CREATE TABLE IF NOT EXISTS employee_advances (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    advance_number    TEXT NOT NULL UNIQUE COLLATE NOCASE,
    employee_id       INTEGER NOT NULL,
    advance_date      TEXT NOT NULL,
    amount_paise      INTEGER NOT NULL CHECK (amount_paise > 0),
    recovered_paise   INTEGER NOT NULL DEFAULT 0 CHECK (recovered_paise >= 0 AND recovered_paise <= amount_paise),
    reason            TEXT NOT NULL,
    payment_mode_id   INTEGER NOT NULL,
    reference_number  TEXT NOT NULL DEFAULT '',
    status            TEXT NOT NULL CHECK (status IN (
                          'Pending', 'Approved', 'Rejected',
                          'Paid', 'Partially Recovered', 'Fully Recovered'
                      )),
    remarks           TEXT NOT NULL DEFAULT '',
    requested_by      INTEGER,
    approved_by       INTEGER,
    approved_at       TEXT,
    paid_by           INTEGER,
    paid_at           TEXT,
    paid_reference    TEXT NOT NULL DEFAULT '',
    decision_remarks  TEXT NOT NULL DEFAULT '',
    created_at        TEXT NOT NULL,
    updated_at        TEXT NOT NULL,
    FOREIGN KEY (employee_id) REFERENCES employees(id),
    FOREIGN KEY (payment_mode_id) REFERENCES payment_modes(id),
    FOREIGN KEY (requested_by) REFERENCES users(id) ON DELETE SET NULL,
    FOREIGN KEY (approved_by) REFERENCES users(id) ON DELETE SET NULL,
    FOREIGN KEY (paid_by) REFERENCES users(id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_advances_emp ON employee_advances(employee_id, advance_date DESC);
CREATE INDEX IF NOT EXISTS idx_advances_status ON employee_advances(status);

CREATE TABLE IF NOT EXISTS advance_recoveries (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    recovery_number     TEXT NOT NULL UNIQUE COLLATE NOCASE,
    employee_id         INTEGER NOT NULL,
    recovery_date       TEXT NOT NULL,
    amount_paise        INTEGER NOT NULL CHECK (amount_paise > 0),
    recovery_reference  TEXT NOT NULL DEFAULT '',
    remarks             TEXT NOT NULL DEFAULT '',
    recorded_by         INTEGER,
    created_at          TEXT NOT NULL,
    FOREIGN KEY (employee_id) REFERENCES employees(id),
    FOREIGN KEY (recorded_by) REFERENCES users(id) ON DELETE SET NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_recovery_unique_ref
    ON advance_recoveries(recovery_reference COLLATE NOCASE)
    WHERE recovery_reference != '';
CREATE INDEX IF NOT EXISTS idx_recoveries_emp ON advance_recoveries(employee_id, recovery_date DESC);

CREATE TABLE IF NOT EXISTS advance_recovery_allocations (
    recovery_id   INTEGER NOT NULL,
    advance_id    INTEGER NOT NULL,
    amount_paise  INTEGER NOT NULL CHECK (amount_paise > 0),
    PRIMARY KEY (recovery_id, advance_id),
    FOREIGN KEY (recovery_id) REFERENCES advance_recoveries(id) ON DELETE CASCADE,
    FOREIGN KEY (advance_id) REFERENCES employee_advances(id)
);
"""

PREDEFINED_SALARY_COMPONENTS: tuple[tuple[str, str, str, int, int], ...] = (
    # (code, name, type, is_statutory, display_order)
    ("BASIC", "Basic Salary", "EARNING", 0, 10),
    ("HRA", "House Rent Allowance (HRA)", "EARNING", 0, 20),
    ("CONVEYANCE", "Conveyance Allowance", "EARNING", 0, 30),
    ("OTHER_ALLOW", "Other Allowance", "EARNING", 0, 40),
    ("SPECIAL_ALLOW", "Special Allowance", "EARNING", 0, 50),
    ("PF", "PF", "DEDUCTION", 1, 60),
    ("ESI", "ESI", "DEDUCTION", 1, 70),
    ("PT", "Professional Tax", "DEDUCTION", 1, 80),
    ("OTHER_DED", "Other Deductions", "DEDUCTION", 0, 90),
)

PREDEFINED_STATUTORY_RULES: tuple[tuple[str, str, str, str], ...] = (
    ("PF", "Provident Fund (PF)", "Configurable PF employee deduction rule (disabled until rate is configured).", "BASIC"),
    ("ESI", "Employees' State Insurance (ESI)", "Configurable ESI employee deduction rule (disabled until rate is configured).", "GROSS"),
    ("PT", "Professional Tax (PT)", "Configurable fixed or percentage Professional Tax rule (disabled until configured).", "FIXED"),
)


def _seed_roles_and_permissions(conn: sqlite3.Connection, now: str) -> None:
    for code, name, description in ROLE_DEFINITIONS:
        conn.execute(
            """
            INSERT INTO roles (code, name, description, is_system, created_at)
            VALUES (?, ?, ?, 1, ?)
            ON CONFLICT(code) DO UPDATE SET
                name = excluded.name,
                description = excluded.description
            """,
            (code, name, description, now),
        )

    for perm in PERMISSION_DEFINITIONS:
        conn.execute(
            """
            INSERT INTO permissions (code, name, module, description)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(code) DO UPDATE SET
                name = excluded.name,
                module = excluded.module,
                description = excluded.description
            """,
            (perm.code, perm.name, perm.module, perm.description),
        )

    role_rows = conn.execute("SELECT id, code FROM roles").fetchall()
    role_ids = {str(r["code"]): int(r["id"]) for r in role_rows}

    perm_rows = conn.execute("SELECT id, code FROM permissions").fetchall()
    perm_ids = {str(p["code"]): int(p["id"]) for p in perm_rows}

    for role_code, granted_codes in ROLE_PERMISSION_MATRIX.items():
        role_id = role_ids[role_code]
        for perm_code in granted_codes:
            perm_id = perm_ids[perm_code]
            conn.execute(
                """
                INSERT OR IGNORE INTO role_permissions (role_id, permission_id)
                VALUES (?, ?)
                """,
                (role_id, perm_id),
            )


def _seed_default_settings(conn: sqlite3.Connection, now: str) -> None:
    defaults = {
        "company_name": COMPANY_NAME,
        "salary_period_type": SALARY_PERIOD_TYPE,
        "deployment_mode": DEPLOYMENT_MODE,
        "max_employees": str(MAX_EMPLOYEES),
        "app_phase": str(CURRENT_PHASE),
        "last_backup_at": "",
        "last_backup_file": "",
    }
    for key, value in defaults.items():
        conn.execute(
            """
            INSERT OR IGNORE INTO app_settings (key, value, updated_at, updated_by)
            VALUES (?, ?, ?, NULL)
            """,
            (key, value, now),
        )


def _seed_phase2_masters(conn: sqlite3.Connection, now: str) -> None:
    conn.execute(
        "INSERT OR IGNORE INTO id_sequences (name, last_value) VALUES ('employee', 0)"
    )
    for name, description in PREDEFINED_CATEGORIES:
        conn.execute(
            """
            INSERT OR IGNORE INTO employee_categories (
                name, description, is_system, is_active, created_by, created_at, updated_at
            ) VALUES (?, ?, 1, 1, NULL, ?, ?)
            """,
            (name, description, now, now),
        )
    for name, description in PREDEFINED_PAYMENT_MODES:
        conn.execute(
            """
            INSERT OR IGNORE INTO payment_modes (
                name, description, is_system, is_active, created_by, created_at, updated_at
            ) VALUES (?, ?, 1, 1, NULL, ?, ?)
            """,
            (name, description, now, now),
        )


def _seed_phase3_defaults(conn: sqlite3.Connection, now: str) -> None:
    for seq_name in ("salary_structure", "salary_revision", "advance", "recovery"):
        conn.execute(
            "INSERT OR IGNORE INTO id_sequences (name, last_value) VALUES (?, 0)",
            (seq_name,),
        )
    for code, name, comp_type, is_stat, order in PREDEFINED_SALARY_COMPONENTS:
        conn.execute(
            """
            INSERT OR IGNORE INTO salary_components (
                code, name, component_type, is_statutory, is_system, is_active,
                display_order, created_at, updated_at
            ) VALUES (?, ?, ?, ?, 1, 1, ?, ?, ?)
            """,
            (code, name, comp_type, is_stat, order, now, now),
        )
    for code, name, description, basis in PREDEFINED_STATUTORY_RULES:
        conn.execute(
            """
            INSERT OR IGNORE INTO statutory_rules (
                code, name, description, calculation_basis,
                rate_percent, wage_ceiling_paise, fixed_amount_paise,
                is_enabled, updated_by, updated_at
            ) VALUES (?, ?, ?, ?, '0.00', 0, 0, 0, NULL, ?)
            """,
            (code, name, description, basis, now),
        )


def _apply_migrations(db: DatabaseManager, now: str) -> None:
    with db.connection() as conn:
        row = conn.execute(
            "SELECT COALESCE(MAX(version), 0) AS v FROM schema_migrations"
        ).fetchone()
        current_version = int(row["v"]) if row else 0

    if current_version < 1:
        with db.transaction() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO schema_migrations (version, description, applied_at)
                VALUES (?, ?, ?)
                """,
                (
                    1,
                    "Phase 1 foundation: roles, permissions, users, audit_logs, settings, backup_history",
                    now,
                ),
            )

    if current_version < 2:
        with db.connection() as conn:
            conn.executescript(_MIGRATION_V2_SQL)
        with db.transaction() as conn:
            _seed_phase2_masters(conn, now)
            conn.execute(
                """
                INSERT INTO app_settings (key, value, updated_at, updated_by)
                VALUES ('app_phase', '2', ?, NULL)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
                """,
                (now,),
            )
            conn.execute(
                """
                INSERT OR IGNORE INTO schema_migrations (version, description, applied_at)
                VALUES (?, ?, ?)
                """,
                (
                    2,
                    "Phase 2 masters & employees: departments, employee_categories, payment_modes, employees, employee_history, id_sequences",
                    now,
                ),
            )

    if current_version < 3:
        with db.connection() as conn:
            conn.executescript(_MIGRATION_V3_SQL)
        with db.transaction() as conn:
            _seed_phase3_defaults(conn, now)
            conn.execute(
                """
                INSERT INTO app_settings (key, value, updated_at, updated_by)
                VALUES ('app_phase', '3', ?, NULL)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
                """,
                (now,),
            )
            conn.execute(
                """
                INSERT OR IGNORE INTO schema_migrations (version, description, applied_at)
                VALUES (?, ?, ?)
                """,
                (
                    3,
                    "Phase 3 compensation & advances: salary_components, statutory_rules, salary_structures, salary_structure_items, salary_revisions, employee_advances, advance_recoveries, advance_recovery_allocations",
                    now,
                ),
            )

    if current_version < 4:
        with db.connection() as conn:
            conn.executescript(_MIGRATION_V4_SQL)
        with db.transaction() as conn:
            _seed_phase4_defaults(conn, now)
            conn.execute(
                """
                INSERT INTO app_settings (key, value, updated_at, updated_by)
                VALUES ('app_phase', '4', ?, NULL)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
                """,
                (now,),
            )
            conn.execute(
                """
                INSERT OR IGNORE INTO schema_migrations (version, description, applied_at)
                VALUES (?, ?, ?)
                """,
                (
                    4,
                    "Phase 4 attendance, shifts & overtime: attendance_settings, shifts, employee_shift_assignments, holidays, attendance_records, attendance_history, attendance_import_batches, attendance_punches, overtime_records, leave_records",
                    now,
                ),
            )

    if current_version < 5:
        with db.connection() as conn:
            conn.executescript(_MIGRATION_V5_SQL)
        with db.transaction() as conn:
            _seed_phase5_defaults(conn, now)
            conn.execute(
                """
                INSERT INTO app_settings (key, value, updated_at, updated_by)
                VALUES ('app_phase', '5', ?, NULL)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
                """,
                (now,),
            )
            conn.execute(
                """
                INSERT OR IGNORE INTO schema_migrations (version, description, applied_at)
                VALUES (?, ?, ?)
                """,
                (
                    5,
                    "Phase 5 monthly payroll processing: payroll_settings, payroll_statutory_configs, payroll_statutory_history, advance_recovery_schedules, payroll_runs, payroll_records, payroll_record_overtime_links, payroll_record_validations, payroll_history",
                    now,
                ),
            )

    if current_version < 6:
        with db.connection() as conn:
            conn.executescript(_MIGRATION_V6_SQL)
        with db.transaction() as conn:
            _seed_phase6_defaults(conn, now)
            conn.execute(
                """
                INSERT INTO app_settings (key, value, updated_at, updated_by)
                VALUES ('app_phase', ?, ?, NULL)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
                """,
                (str(CURRENT_PHASE), now),
            )
            conn.execute(
                """
                INSERT OR IGNORE INTO schema_migrations (version, description, applied_at)
                VALUES (?, ?, ?)
                """,
                (
                    6,
                    "Phase 6 payslips, payments & bank export: payslip_settings, employee_bank_details, bank_export_templates, payslips, salary_payments",
                    now,
                ),
            )


_MIGRATION_V4_SQL = """
CREATE TABLE IF NOT EXISTS attendance_settings (
    id                              INTEGER PRIMARY KEY CHECK (id = 1),
    working_days_json               TEXT NOT NULL DEFAULT '["Monday","Tuesday","Wednesday","Thursday","Friday","Saturday"]',
    weekly_off_days_json            TEXT NOT NULL DEFAULT '["Sunday"]',
    full_day_minutes                INTEGER NOT NULL DEFAULT 0 CHECK (full_day_minutes >= 0),
    half_day_minutes                INTEGER NOT NULL DEFAULT 0 CHECK (half_day_minutes >= 0),
    grace_period_minutes            INTEGER NOT NULL DEFAULT 0 CHECK (grace_period_minutes >= 0),
    duplicate_punch_window_seconds  INTEGER NOT NULL DEFAULT 60 CHECK (duplicate_punch_window_seconds >= 0),
    ot_enabled                      INTEGER NOT NULL DEFAULT 0 CHECK (ot_enabled IN (0, 1)),
    ot_min_minutes                  INTEGER NOT NULL DEFAULT 0 CHECK (ot_min_minutes >= 0),
    ot_rate_normal_paise            INTEGER NOT NULL DEFAULT 0 CHECK (ot_rate_normal_paise >= 0),
    ot_rate_weekly_off_paise        INTEGER NOT NULL DEFAULT 0 CHECK (ot_rate_weekly_off_paise >= 0),
    ot_rate_holiday_paise           INTEGER NOT NULL DEFAULT 0 CHECK (ot_rate_holiday_paise >= 0),
    updated_by                      INTEGER,
    updated_at                      TEXT NOT NULL,
    FOREIGN KEY (updated_by) REFERENCES users(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS shifts (
    id                     INTEGER PRIMARY KEY AUTOINCREMENT,
    shift_code             TEXT NOT NULL UNIQUE COLLATE NOCASE,
    name                   TEXT NOT NULL UNIQUE COLLATE NOCASE,
    start_time             TEXT NOT NULL,
    end_time               TEXT NOT NULL,
    break_minutes          INTEGER NOT NULL DEFAULT 0 CHECK (break_minutes >= 0),
    total_working_minutes  INTEGER NOT NULL CHECK (total_working_minutes > 0),
    grace_period_minutes   INTEGER NOT NULL DEFAULT 0 CHECK (grace_period_minutes >= 0),
    is_overnight           INTEGER NOT NULL DEFAULT 0 CHECK (is_overnight IN (0, 1)),
    is_active              INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    created_by             INTEGER,
    created_at             TEXT NOT NULL,
    updated_at             TEXT NOT NULL,
    FOREIGN KEY (created_by) REFERENCES users(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS employee_shift_assignments (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    employee_id     INTEGER NOT NULL,
    shift_id        INTEGER NOT NULL,
    effective_from  TEXT NOT NULL,
    is_current      INTEGER NOT NULL DEFAULT 1 CHECK (is_current IN (0, 1)),
    assigned_by     INTEGER,
    created_at      TEXT NOT NULL,
    FOREIGN KEY (employee_id) REFERENCES employees(id),
    FOREIGN KEY (shift_id) REFERENCES shifts(id),
    FOREIGN KEY (assigned_by) REFERENCES users(id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_emp_shift_current ON employee_shift_assignments(employee_id, is_current);

CREATE TABLE IF NOT EXISTS holidays (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    name          TEXT NOT NULL,
    holiday_date  TEXT NOT NULL,
    holiday_type  TEXT NOT NULL CHECK (holiday_type IN ('Public', 'Company', 'Festival', 'Optional')),
    remarks       TEXT NOT NULL DEFAULT '',
    is_active     INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    created_by    INTEGER,
    created_at    TEXT NOT NULL,
    updated_at    TEXT NOT NULL,
    UNIQUE (holiday_date, name COLLATE NOCASE),
    FOREIGN KEY (created_by) REFERENCES users(id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_holidays_date ON holidays(holiday_date);

CREATE TABLE IF NOT EXISTS attendance_records (
    id                       INTEGER PRIMARY KEY AUTOINCREMENT,
    employee_id              INTEGER NOT NULL,
    attendance_date          TEXT NOT NULL,
    shift_id                 INTEGER NOT NULL,
    in_time                  TEXT NOT NULL DEFAULT '',
    out_time                 TEXT NOT NULL DEFAULT '',
    break_minutes            INTEGER NOT NULL DEFAULT 0 CHECK (break_minutes >= 0),
    gross_minutes            INTEGER NOT NULL DEFAULT 0 CHECK (gross_minutes >= 0),
    net_minutes              INTEGER NOT NULL DEFAULT 0 CHECK (net_minutes >= 0),
    late_minutes             INTEGER NOT NULL DEFAULT 0 CHECK (late_minutes >= 0),
    early_departure_minutes  INTEGER NOT NULL DEFAULT 0 CHECK (early_departure_minutes >= 0),
    shortage_minutes         INTEGER NOT NULL DEFAULT 0 CHECK (shortage_minutes >= 0),
    extra_minutes            INTEGER NOT NULL DEFAULT 0 CHECK (extra_minutes >= 0),
    status                   TEXT NOT NULL CHECK (status IN (
                                 'Present', 'Absent', 'Half Day',
                                 'Weekly Off', 'Holiday', 'Leave', 'Work From Home'
                             )),
    is_missing_punch         INTEGER NOT NULL DEFAULT 0 CHECK (is_missing_punch IN (0, 1)),
    is_holiday               INTEGER NOT NULL DEFAULT 0 CHECK (is_holiday IN (0, 1)),
    is_weekly_off            INTEGER NOT NULL DEFAULT 0 CHECK (is_weekly_off IN (0, 1)),
    source                   TEXT NOT NULL DEFAULT 'MANUAL' CHECK (source IN ('MANUAL', 'BULK', 'IMPORT')),
    approval_status          TEXT NOT NULL DEFAULT 'Pending' CHECK (approval_status IN ('Pending', 'Approved')),
    approved_by              INTEGER,
    approved_at              TEXT,
    remarks                  TEXT NOT NULL DEFAULT '',
    created_by               INTEGER,
    created_at               TEXT NOT NULL,
    updated_at               TEXT NOT NULL,
    UNIQUE (employee_id, attendance_date, shift_id),
    FOREIGN KEY (employee_id) REFERENCES employees(id),
    FOREIGN KEY (shift_id) REFERENCES shifts(id),
    FOREIGN KEY (approved_by) REFERENCES users(id) ON DELETE SET NULL,
    FOREIGN KEY (created_by) REFERENCES users(id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_attendance_date ON attendance_records(attendance_date);
CREATE INDEX IF NOT EXISTS idx_attendance_emp_date ON attendance_records(employee_id, attendance_date);
CREATE INDEX IF NOT EXISTS idx_attendance_status ON attendance_records(status);
CREATE INDEX IF NOT EXISTS idx_attendance_approval ON attendance_records(approval_status);

CREATE TABLE IF NOT EXISTS attendance_history (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    attendance_id   INTEGER NOT NULL,
    event_type      TEXT NOT NULL,
    summary         TEXT NOT NULL,
    changes_json    TEXT,
    actor_user_id   INTEGER,
    actor_username  TEXT NOT NULL,
    created_at      TEXT NOT NULL,
    FOREIGN KEY (attendance_id) REFERENCES attendance_records(id) ON DELETE CASCADE,
    FOREIGN KEY (actor_user_id) REFERENCES users(id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_attendance_history_att ON attendance_history(attendance_id, id DESC);

CREATE TABLE IF NOT EXISTS attendance_import_batches (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    batch_code          TEXT NOT NULL UNIQUE COLLATE NOCASE,
    file_name           TEXT NOT NULL,
    file_type           TEXT NOT NULL CHECK (file_type IN ('CSV', 'EXCEL')),
    total_rows          INTEGER NOT NULL DEFAULT 0,
    valid_punches       INTEGER NOT NULL DEFAULT 0,
    duplicate_punches   INTEGER NOT NULL DEFAULT 0,
    missing_punch_days  INTEGER NOT NULL DEFAULT 0,
    error_count         INTEGER NOT NULL DEFAULT 0,
    errors_json         TEXT NOT NULL DEFAULT '[]',
    imported_by         INTEGER,
    created_at          TEXT NOT NULL,
    FOREIGN KEY (imported_by) REFERENCES users(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS attendance_punches (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    import_batch_id  INTEGER,
    employee_id      INTEGER NOT NULL,
    emp_code         TEXT NOT NULL,
    punch_datetime   TEXT NOT NULL,
    punch_date       TEXT NOT NULL,
    punch_time       TEXT NOT NULL,
    device_id        TEXT NOT NULL DEFAULT '',
    source           TEXT NOT NULL DEFAULT 'CSV' CHECK (source IN ('CSV', 'EXCEL', 'MANUAL')),
    is_duplicate     INTEGER NOT NULL DEFAULT 0 CHECK (is_duplicate IN (0, 1)),
    created_at       TEXT NOT NULL,
    FOREIGN KEY (import_batch_id) REFERENCES attendance_import_batches(id) ON DELETE SET NULL,
    FOREIGN KEY (employee_id) REFERENCES employees(id)
);

CREATE INDEX IF NOT EXISTS idx_punches_emp_date ON attendance_punches(employee_id, punch_date);
CREATE INDEX IF NOT EXISTS idx_punches_datetime ON attendance_punches(punch_datetime);

CREATE TABLE IF NOT EXISTS overtime_records (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    ot_code            TEXT NOT NULL UNIQUE COLLATE NOCASE,
    employee_id        INTEGER NOT NULL,
    ot_date            TEXT NOT NULL,
    ot_type            TEXT NOT NULL CHECK (ot_type IN ('Normal Day', 'Weekly Off', 'Holiday')),
    regular_minutes    INTEGER NOT NULL DEFAULT 0 CHECK (regular_minutes >= 0),
    ot_minutes         INTEGER NOT NULL CHECK (ot_minutes > 0),
    rate_paise_per_hr  INTEGER NOT NULL DEFAULT 0 CHECK (rate_paise_per_hr >= 0),
    amount_paise       INTEGER NOT NULL DEFAULT 0 CHECK (amount_paise >= 0),
    reason             TEXT NOT NULL,
    status             TEXT NOT NULL CHECK (status IN ('Pending', 'Approved', 'Rejected', 'Paid')),
    remarks            TEXT NOT NULL DEFAULT '',
    requested_by       INTEGER,
    approved_by        INTEGER,
    approved_at        TEXT,
    decision_remarks   TEXT NOT NULL DEFAULT '',
    created_at         TEXT NOT NULL,
    updated_at         TEXT NOT NULL,
    UNIQUE (employee_id, ot_date, ot_type),
    FOREIGN KEY (employee_id) REFERENCES employees(id),
    FOREIGN KEY (requested_by) REFERENCES users(id) ON DELETE SET NULL,
    FOREIGN KEY (approved_by) REFERENCES users(id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_overtime_date ON overtime_records(ot_date);
CREATE INDEX IF NOT EXISTS idx_overtime_emp_status ON overtime_records(employee_id, status);

CREATE TABLE IF NOT EXISTS leave_records (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    leave_code        TEXT NOT NULL UNIQUE COLLATE NOCASE,
    employee_id       INTEGER NOT NULL,
    leave_date        TEXT NOT NULL,
    leave_type        TEXT NOT NULL CHECK (leave_type IN (
                          'Casual Leave', 'Sick Leave', 'Earned Leave', 'Loss of Pay', 'Other Leave'
                      )),
    num_days          TEXT NOT NULL DEFAULT '1',
    reason            TEXT NOT NULL,
    approval_status   TEXT NOT NULL CHECK (approval_status IN ('Pending', 'Approved', 'Rejected')),
    requested_by      INTEGER,
    approved_by       INTEGER,
    approved_at       TEXT,
    decision_remarks  TEXT NOT NULL DEFAULT '',
    created_at        TEXT NOT NULL,
    updated_at        TEXT NOT NULL,
    UNIQUE (employee_id, leave_date, leave_type),
    FOREIGN KEY (employee_id) REFERENCES employees(id),
    FOREIGN KEY (requested_by) REFERENCES users(id) ON DELETE SET NULL,
    FOREIGN KEY (approved_by) REFERENCES users(id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_leave_date ON leave_records(leave_date);
CREATE INDEX IF NOT EXISTS idx_leave_emp ON leave_records(employee_id, leave_date);
"""


def _seed_phase4_defaults(conn: sqlite3.Connection, now: str) -> None:
    for seq_name in ("shift", "overtime", "leave", "import_batch"):
        conn.execute(
            "INSERT OR IGNORE INTO id_sequences (name, last_value) VALUES (?, 0)",
            (seq_name,),
        )
    # No hardcoded company working hours or OT rates: all numeric thresholds start at 0 / disabled
    conn.execute(
        """
        INSERT OR IGNORE INTO attendance_settings (
            id, working_days_json, weekly_off_days_json,
            full_day_minutes, half_day_minutes, grace_period_minutes,
            duplicate_punch_window_seconds, ot_enabled, ot_min_minutes,
            ot_rate_normal_paise, ot_rate_weekly_off_paise, ot_rate_holiday_paise,
            updated_by, updated_at
        ) VALUES (
            1,
            '["Monday","Tuesday","Wednesday","Thursday","Friday","Saturday"]',
            '["Sunday"]',
            0, 0, 0, 60, 0, 0, 0, 0, 0,
            NULL, ?
        )
        """,
        (now,),
    )


_MIGRATION_V5_SQL = """
CREATE TABLE IF NOT EXISTS payroll_settings (
    id                           INTEGER PRIMARY KEY CHECK (id = 1),
    payroll_month                INTEGER NOT NULL DEFAULT 1 CHECK (payroll_month BETWEEN 1 AND 12),
    payroll_year                 INTEGER NOT NULL DEFAULT 2027 CHECK (payroll_year BETWEEN 2000 AND 2100),
    calc_method                  TEXT NOT NULL DEFAULT 'CALENDAR_DAYS' CHECK (calc_method IN ('CALENDAR_DAYS', 'FIXED_DAYS', 'WORKING_DAYS')),
    standard_working_days        INTEGER NOT NULL DEFAULT 0 CHECK (standard_working_days >= 0 AND standard_working_days <= 31),
    rounding_mode                TEXT NOT NULL DEFAULT 'NONE' CHECK (rounding_mode IN ('NONE', 'NEAREST_RUPEE', 'ROUND_UP', 'ROUND_DOWN')),
    cutoff_day                   INTEGER NOT NULL DEFAULT 0 CHECK (cutoff_day >= 0 AND cutoff_day <= 31),
    default_payment_mode_id      INTEGER,
    require_approval             INTEGER NOT NULL DEFAULT 1 CHECK (require_approval IN (0, 1)),
    auto_include_approved_ot     INTEGER NOT NULL DEFAULT 1 CHECK (auto_include_approved_ot IN (0, 1)),
    auto_apply_advance_schedule  INTEGER NOT NULL DEFAULT 1 CHECK (auto_apply_advance_schedule IN (0, 1)),
    updated_by                   INTEGER,
    updated_at                   TEXT NOT NULL,
    FOREIGN KEY (default_payment_mode_id) REFERENCES payment_modes(id) ON DELETE SET NULL,
    FOREIGN KEY (updated_by) REFERENCES users(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS payroll_statutory_configs (
    id                       INTEGER PRIMARY KEY AUTOINCREMENT,
    rule_code                TEXT NOT NULL CHECK (rule_code IN ('PF', 'ESI', 'PT')),
    name                     TEXT NOT NULL,
    effective_from           TEXT NOT NULL,
    calc_basis               TEXT NOT NULL DEFAULT 'BASIC' CHECK (calc_basis IN ('BASIC', 'GROSS', 'FIXED')),
    eligible_categories_json TEXT NOT NULL DEFAULT '[]',
    wage_ceiling_paise       INTEGER NOT NULL DEFAULT 0 CHECK (wage_ceiling_paise >= 0),
    employee_rate_percent    TEXT NOT NULL DEFAULT '0.00',
    employer_rate_percent    TEXT NOT NULL DEFAULT '0.00',
    fixed_employee_paise     INTEGER NOT NULL DEFAULT 0 CHECK (fixed_employee_paise >= 0),
    fixed_employer_paise     INTEGER NOT NULL DEFAULT 0 CHECK (fixed_employer_paise >= 0),
    is_enabled               INTEGER NOT NULL DEFAULT 0 CHECK (is_enabled IN (0, 1)),
    updated_by               INTEGER,
    updated_at               TEXT NOT NULL,
    UNIQUE (rule_code, effective_from),
    FOREIGN KEY (updated_by) REFERENCES users(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS payroll_statutory_history (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    config_id       INTEGER NOT NULL,
    rule_code       TEXT NOT NULL,
    snapshot_json   TEXT NOT NULL,
    actor_user_id   INTEGER,
    actor_username  TEXT NOT NULL,
    created_at      TEXT NOT NULL,
    FOREIGN KEY (config_id) REFERENCES payroll_statutory_configs(id) ON DELETE CASCADE,
    FOREIGN KEY (actor_user_id) REFERENCES users(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS advance_recovery_schedules (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    schedule_code         TEXT NOT NULL UNIQUE COLLATE NOCASE,
    employee_id           INTEGER NOT NULL,
    monthly_amount_paise  INTEGER NOT NULL CHECK (monthly_amount_paise > 0),
    effective_from        TEXT NOT NULL,
    status                TEXT NOT NULL CHECK (status IN ('Pending', 'Approved', 'Paused', 'Completed')),
    remarks               TEXT NOT NULL DEFAULT '',
    requested_by          INTEGER,
    approved_by           INTEGER,
    approved_at           TEXT,
    created_at            TEXT NOT NULL,
    updated_at            TEXT NOT NULL,
    FOREIGN KEY (employee_id) REFERENCES employees(id),
    FOREIGN KEY (requested_by) REFERENCES users(id) ON DELETE SET NULL,
    FOREIGN KEY (approved_by) REFERENCES users(id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_adv_sched_emp_status ON advance_recovery_schedules(employee_id, status);

CREATE TABLE IF NOT EXISTS payroll_runs (
    id                          INTEGER PRIMARY KEY AUTOINCREMENT,
    run_code                    TEXT NOT NULL UNIQUE COLLATE NOCASE,
    period_year                 INTEGER NOT NULL CHECK (period_year BETWEEN 2000 AND 2100),
    period_month                INTEGER NOT NULL CHECK (period_month BETWEEN 1 AND 12),
    department_id               INTEGER,
    status                      TEXT NOT NULL CHECK (status IN (
                                    'Draft', 'Calculated', 'Pending Approval',
                                    'Approved', 'Finalized', 'Paid', 'Reopened'
                                )),
    calc_method                 TEXT NOT NULL,
    rounding_mode               TEXT NOT NULL,
    employee_count              INTEGER NOT NULL DEFAULT 0,
    total_gross_paise           INTEGER NOT NULL DEFAULT 0,
    total_deductions_paise      INTEGER NOT NULL DEFAULT 0,
    total_net_paise             INTEGER NOT NULL DEFAULT 0,
    total_employer_pf_paise     INTEGER NOT NULL DEFAULT 0,
    total_employer_esi_paise    INTEGER NOT NULL DEFAULT 0,
    total_employer_pt_paise     INTEGER NOT NULL DEFAULT 0,
    error_count                 INTEGER NOT NULL DEFAULT 0,
    warning_count               INTEGER NOT NULL DEFAULT 0,
    payment_date                TEXT,
    payment_mode_id             INTEGER,
    payment_reference           TEXT NOT NULL DEFAULT '',
    reopen_reason               TEXT NOT NULL DEFAULT '',
    remarks                     TEXT NOT NULL DEFAULT '',
    created_by                  INTEGER,
    approved_by                 INTEGER,
    approved_at                 TEXT,
    finalized_by                INTEGER,
    finalized_at                TEXT,
    paid_by                     INTEGER,
    paid_at                     TEXT,
    reopened_by                 INTEGER,
    reopened_at                 TEXT,
    created_at                  TEXT NOT NULL,
    updated_at                  TEXT NOT NULL,
    FOREIGN KEY (department_id) REFERENCES departments(id) ON DELETE SET NULL,
    FOREIGN KEY (payment_mode_id) REFERENCES payment_modes(id) ON DELETE SET NULL,
    FOREIGN KEY (created_by) REFERENCES users(id) ON DELETE SET NULL,
    FOREIGN KEY (approved_by) REFERENCES users(id) ON DELETE SET NULL,
    FOREIGN KEY (finalized_by) REFERENCES users(id) ON DELETE SET NULL,
    FOREIGN KEY (paid_by) REFERENCES users(id) ON DELETE SET NULL,
    FOREIGN KEY (reopened_by) REFERENCES users(id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_payroll_runs_period ON payroll_runs(period_year, period_month);
CREATE INDEX IF NOT EXISTS idx_payroll_runs_status ON payroll_runs(status);

CREATE TABLE IF NOT EXISTS payroll_records (
    id                          INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id                      INTEGER NOT NULL,
    period_year                 INTEGER NOT NULL CHECK (period_year BETWEEN 2000 AND 2100),
    period_month                INTEGER NOT NULL CHECK (period_month BETWEEN 1 AND 12),
    employee_id                 INTEGER NOT NULL,
    emp_code                    TEXT NOT NULL,
    employee_name               TEXT NOT NULL,
    department_id               INTEGER NOT NULL,
    department_name             TEXT NOT NULL,
    designation                 TEXT NOT NULL,
    category_name               TEXT NOT NULL,
    salary_structure_id         INTEGER,
    salary_structure_code       TEXT NOT NULL DEFAULT '',
    calendar_days               INTEGER NOT NULL DEFAULT 0,
    scheduled_working_days      TEXT NOT NULL DEFAULT '0',
    divisor_days                TEXT NOT NULL DEFAULT '0',
    active_days_in_period       TEXT NOT NULL DEFAULT '0',
    present_days                TEXT NOT NULL DEFAULT '0',
    paid_leave_days             TEXT NOT NULL DEFAULT '0',
    lop_days                    TEXT NOT NULL DEFAULT '0',
    weekly_off_days             TEXT NOT NULL DEFAULT '0',
    holiday_days                TEXT NOT NULL DEFAULT '0',
    payable_days                TEXT NOT NULL DEFAULT '0',
    basic_paise                 INTEGER NOT NULL DEFAULT 0,
    hra_paise                   INTEGER NOT NULL DEFAULT 0,
    conveyance_paise            INTEGER NOT NULL DEFAULT 0,
    other_allowance_paise       INTEGER NOT NULL DEFAULT 0,
    special_allowance_paise     INTEGER NOT NULL DEFAULT 0,
    other_earnings_paise        INTEGER NOT NULL DEFAULT 0,
    overtime_minutes            INTEGER NOT NULL DEFAULT 0,
    overtime_paise              INTEGER NOT NULL DEFAULT 0,
    gross_earnings_paise        INTEGER NOT NULL DEFAULT 0,
    employee_pf_paise           INTEGER NOT NULL DEFAULT 0,
    employee_esi_paise          INTEGER NOT NULL DEFAULT 0,
    employee_pt_paise           INTEGER NOT NULL DEFAULT 0,
    lop_deduction_paise         INTEGER NOT NULL DEFAULT 0,
    advance_recovery_paise      INTEGER NOT NULL DEFAULT 0,
    other_deductions_paise      INTEGER NOT NULL DEFAULT 0,
    total_deductions_paise      INTEGER NOT NULL DEFAULT 0,
    net_salary_paise            INTEGER NOT NULL DEFAULT 0,
    rounding_diff_paise         INTEGER NOT NULL DEFAULT 0,
    employer_pf_paise           INTEGER NOT NULL DEFAULT 0,
    employer_esi_paise          INTEGER NOT NULL DEFAULT 0,
    employer_pt_paise           INTEGER NOT NULL DEFAULT 0,
    manual_advance_override     INTEGER NOT NULL DEFAULT 0 CHECK (manual_advance_override IN (0, 1)),
    recovery_posted_id          INTEGER,
    payment_status              TEXT NOT NULL DEFAULT 'Unpaid' CHECK (payment_status IN ('Unpaid', 'Paid')),
    payment_date                TEXT,
    payment_mode_id             INTEGER,
    payment_reference           TEXT NOT NULL DEFAULT '',
    snapshot_json               TEXT NOT NULL DEFAULT '{}',
    created_at                  TEXT NOT NULL,
    updated_at                  TEXT NOT NULL,
    UNIQUE (period_year, period_month, employee_id),
    FOREIGN KEY (run_id) REFERENCES payroll_runs(id) ON DELETE CASCADE,
    FOREIGN KEY (employee_id) REFERENCES employees(id),
    FOREIGN KEY (department_id) REFERENCES departments(id),
    FOREIGN KEY (salary_structure_id) REFERENCES salary_structures(id) ON DELETE SET NULL,
    FOREIGN KEY (recovery_posted_id) REFERENCES advance_recoveries(id) ON DELETE SET NULL,
    FOREIGN KEY (payment_mode_id) REFERENCES payment_modes(id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_payroll_records_run ON payroll_records(run_id);
CREATE INDEX IF NOT EXISTS idx_payroll_records_period ON payroll_records(period_year, period_month);
CREATE INDEX IF NOT EXISTS idx_payroll_records_emp ON payroll_records(employee_id);
CREATE INDEX IF NOT EXISTS idx_payroll_records_dept ON payroll_records(department_id);

CREATE TABLE IF NOT EXISTS payroll_record_overtime_links (
    payroll_record_id  INTEGER NOT NULL,
    overtime_id        INTEGER NOT NULL UNIQUE,
    amount_paise       INTEGER NOT NULL DEFAULT 0,
    ot_minutes         INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (payroll_record_id, overtime_id),
    FOREIGN KEY (payroll_record_id) REFERENCES payroll_records(id) ON DELETE CASCADE,
    FOREIGN KEY (overtime_id) REFERENCES overtime_records(id)
);

CREATE TABLE IF NOT EXISTS payroll_record_validations (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id             INTEGER NOT NULL,
    employee_id        INTEGER,
    emp_code           TEXT NOT NULL DEFAULT '',
    severity           TEXT NOT NULL CHECK (severity IN ('ERROR', 'WARNING')),
    code               TEXT NOT NULL,
    message            TEXT NOT NULL,
    is_overridden      INTEGER NOT NULL DEFAULT 0 CHECK (is_overridden IN (0, 1)),
    override_remarks   TEXT NOT NULL DEFAULT '',
    overridden_by      INTEGER,
    overridden_at      TEXT,
    created_at         TEXT NOT NULL,
    FOREIGN KEY (run_id) REFERENCES payroll_runs(id) ON DELETE CASCADE,
    FOREIGN KEY (employee_id) REFERENCES employees(id) ON DELETE SET NULL,
    FOREIGN KEY (overridden_by) REFERENCES users(id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_payroll_val_run ON payroll_record_validations(run_id, severity);

CREATE TABLE IF NOT EXISTS payroll_history (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id          INTEGER NOT NULL,
    event_type      TEXT NOT NULL,
    from_status     TEXT NOT NULL DEFAULT '',
    to_status       TEXT NOT NULL DEFAULT '',
    summary         TEXT NOT NULL,
    details_json    TEXT NOT NULL DEFAULT '{}',
    actor_user_id   INTEGER,
    actor_username  TEXT NOT NULL,
    created_at      TEXT NOT NULL,
    FOREIGN KEY (run_id) REFERENCES payroll_runs(id) ON DELETE CASCADE,
    FOREIGN KEY (actor_user_id) REFERENCES users(id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_payroll_history_run ON payroll_history(run_id, id DESC);
"""


def _seed_phase5_defaults(conn: sqlite3.Connection, now: str) -> None:
    for seq_name in ("payroll_run", "adv_schedule"):
        conn.execute(
            "INSERT OR IGNORE INTO id_sequences (name, last_value) VALUES (?, 0)",
            (seq_name,),
        )
    bank_row = conn.execute(
        "SELECT id FROM payment_modes WHERE name = 'Bank' COLLATE NOCASE LIMIT 1"
    ).fetchone()
    default_mode_id = int(bank_row["id"]) if bank_row else None
    cur_year = int(now[:4])
    cur_month = int(now[5:7])
    conn.execute(
        """
        INSERT OR IGNORE INTO payroll_settings (
            id, payroll_month, payroll_year, calc_method, standard_working_days,
            rounding_mode, cutoff_day, default_payment_mode_id, require_approval,
            auto_include_approved_ot, auto_apply_advance_schedule, updated_by, updated_at
        ) VALUES (1, ?, ?, 'CALENDAR_DAYS', 0, 'NONE', 0, ?, 1, 1, 1, NULL, ?)
        """,
        (cur_month, cur_year, default_mode_id, now),
    )
    # Statutory configs seeded DISABLED at 0.00% / ₹0.00 — NO hardcoded statutory percentages or wage ceilings!
    defaults = (
        ("PF", "Provident Fund (PF)", "BASIC", '["PF","ESI + PF"]'),
        ("ESI", "Employees' State Insurance (ESI)", "GROSS", '["ESI","ESI + PF"]'),
        ("PT", "Professional Tax (PT)", "FIXED", '["PF","ESI","ESI + PF","Non"]'),
    )
    for code, name, basis, cats_json in defaults:
        conn.execute(
            """
            INSERT OR IGNORE INTO payroll_statutory_configs (
                rule_code, name, effective_from, calc_basis, eligible_categories_json,
                wage_ceiling_paise, employee_rate_percent, employer_rate_percent,
                fixed_employee_paise, fixed_employer_paise, is_enabled, updated_by, updated_at
            ) VALUES (?, ?, '2020-01-01', ?, ?, 0, '0.00', '0.00', 0, 0, 0, NULL, ?)
            """,
            (code, name, basis, cats_json, now),
        )


_MIGRATION_V6_SQL = """
CREATE TABLE IF NOT EXISTS payslip_settings (
    id                     INTEGER PRIMARY KEY CHECK (id = 1),
    company_name           TEXT NOT NULL DEFAULT 'Reliance Poly Pack',
    company_address        TEXT NOT NULL DEFAULT '',
    company_logo_path      TEXT NOT NULL DEFAULT '',
    company_phone          TEXT NOT NULL DEFAULT '',
    company_email          TEXT NOT NULL DEFAULT '',
    payslip_title          TEXT NOT NULL DEFAULT 'Salary Payslip',
    currency_symbol        TEXT NOT NULL DEFAULT '₹',
    signatory_name         TEXT NOT NULL DEFAULT '',
    signatory_designation  TEXT NOT NULL DEFAULT 'Authorized Signatory',
    footer_text            TEXT NOT NULL DEFAULT 'This is a computer-generated payslip and does not require a physical signature.',
    archive_dir            TEXT NOT NULL DEFAULT '',
    paper_size             TEXT NOT NULL DEFAULT 'A4' CHECK (paper_size IN ('A4', 'LETTER')),
    show_employer_contrib  INTEGER NOT NULL DEFAULT 1 CHECK (show_employer_contrib IN (0, 1)),
    updated_by             INTEGER,
    updated_at             TEXT NOT NULL,
    FOREIGN KEY (updated_by) REFERENCES users(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS employee_bank_details (
    id                   INTEGER PRIMARY KEY AUTOINCREMENT,
    employee_id          INTEGER NOT NULL UNIQUE,
    account_holder_name  TEXT NOT NULL,
    bank_name            TEXT NOT NULL,
    account_number       TEXT NOT NULL,
    ifsc_code            TEXT NOT NULL,
    branch               TEXT NOT NULL DEFAULT '',
    updated_by           INTEGER,
    updated_at           TEXT NOT NULL,
    FOREIGN KEY (employee_id) REFERENCES employees(id),
    FOREIGN KEY (updated_by) REFERENCES users(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS bank_export_templates (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    template_name  TEXT NOT NULL UNIQUE COLLATE NOCASE,
    file_format    TEXT NOT NULL CHECK (file_format IN ('EXCEL', 'CSV')),
    columns_json   TEXT NOT NULL,
    is_default     INTEGER NOT NULL DEFAULT 0 CHECK (is_default IN (0, 1)),
    updated_by     INTEGER,
    updated_at     TEXT NOT NULL,
    FOREIGN KEY (updated_by) REFERENCES users(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS payslips (
    id                      INTEGER PRIMARY KEY AUTOINCREMENT,
    payslip_code            TEXT NOT NULL UNIQUE COLLATE NOCASE,
    payroll_record_id       INTEGER,
    run_id                  INTEGER NOT NULL,
    employee_id             INTEGER NOT NULL,
    emp_code                TEXT NOT NULL,
    period_year             INTEGER NOT NULL,
    period_month            INTEGER NOT NULL,
    financial_year          TEXT NOT NULL,
    version                 INTEGER NOT NULL DEFAULT 1,
    is_latest               INTEGER NOT NULL DEFAULT 1 CHECK (is_latest IN (0, 1)),
    gross_earnings_paise    INTEGER NOT NULL DEFAULT 0,
    total_deductions_paise  INTEGER NOT NULL DEFAULT 0,
    net_salary_paise        INTEGER NOT NULL DEFAULT 0,
    file_path               TEXT NOT NULL,
    sha256                  TEXT NOT NULL DEFAULT '',
    generated_by            INTEGER,
    generated_at            TEXT NOT NULL,
    remarks                 TEXT NOT NULL DEFAULT '',
    FOREIGN KEY (payroll_record_id) REFERENCES payroll_records(id) ON DELETE SET NULL,
    FOREIGN KEY (run_id) REFERENCES payroll_runs(id),
    FOREIGN KEY (employee_id) REFERENCES employees(id),
    FOREIGN KEY (generated_by) REFERENCES users(id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS idx_payslips_emp ON payslips(employee_id, period_year DESC, period_month DESC);
CREATE INDEX IF NOT EXISTS idx_payslips_period ON payslips(period_year, period_month, is_latest);
CREATE INDEX IF NOT EXISTS idx_payslips_fy ON payslips(financial_year);

CREATE TABLE IF NOT EXISTS salary_payments (
    id                     INTEGER PRIMARY KEY AUTOINCREMENT,
    payroll_record_id      INTEGER UNIQUE,
    employee_id            INTEGER NOT NULL,
    period_year            INTEGER NOT NULL,
    period_month           INTEGER NOT NULL,
    net_salary_paise       INTEGER NOT NULL,
    payment_mode_id        INTEGER,
    payment_date           TEXT,
    transaction_reference  TEXT NOT NULL DEFAULT '',
    status                 TEXT NOT NULL DEFAULT 'Pending' CHECK (status IN ('Pending', 'Paid', 'Failed', 'Cancelled')),
    remarks                TEXT NOT NULL DEFAULT '',
    updated_by             INTEGER,
    created_at             TEXT NOT NULL,
    updated_at             TEXT NOT NULL,
    FOREIGN KEY (payroll_record_id) REFERENCES payroll_records(id) ON DELETE SET NULL,
    FOREIGN KEY (employee_id) REFERENCES employees(id),
    FOREIGN KEY (payment_mode_id) REFERENCES payment_modes(id) ON DELETE SET NULL,
    FOREIGN KEY (updated_by) REFERENCES users(id) ON DELETE SET NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_salary_payments_unique_ref
    ON salary_payments(transaction_reference COLLATE NOCASE)
    WHERE transaction_reference != '';
CREATE INDEX IF NOT EXISTS idx_salary_payments_period ON salary_payments(period_year, period_month, status);
CREATE INDEX IF NOT EXISTS idx_salary_payments_emp ON salary_payments(employee_id);
"""


def _seed_phase6_defaults(conn: sqlite3.Connection, now: str) -> None:
    conn.execute("INSERT OR IGNORE INTO id_sequences (name, last_value) VALUES ('payslip', 0)")
    conn.execute(
        """
        INSERT OR IGNORE INTO payslip_settings (
            id, company_name, company_address, company_logo_path, company_phone,
            company_email, payslip_title, currency_symbol, signatory_name,
            signatory_designation, footer_text, archive_dir, paper_size,
            show_employer_contrib, updated_by, updated_at
        ) VALUES (
            1, ?, '', '', '', '', 'Salary Payslip', '₹', '', 'Authorized Signatory',
            'This is a computer-generated payslip and does not require a physical signature.',
            '', 'A4', 1, NULL, ?
        )
        """,
        (COMPANY_NAME, now),
    )
    # Generic configurable templates (no bank-specific upload format invented)
    default_cols = json.dumps([
        ["Employee ID", "emp_code"],
        ["Employee Name", "employee_name"],
        ["Account Holder", "account_holder_name"],
        ["Bank Name", "bank_name"],
        ["Account Number", "account_number"],
        ["IFSC", "ifsc_code"],
        ["Net Salary", "net_salary"],
        ["Payment Reference", "payment_reference"],
    ])
    conn.execute(
        """
        INSERT OR IGNORE INTO bank_export_templates (
            template_name, file_format, columns_json, is_default, updated_by, updated_at
        ) VALUES ('Generic Excel Transfer', 'EXCEL', ?, 1, NULL, ?)
        """,
        (default_cols, now),
    )
    conn.execute(
        """
        INSERT OR IGNORE INTO bank_export_templates (
            template_name, file_format, columns_json, is_default, updated_by, updated_at
        ) VALUES ('Generic CSV Transfer', 'CSV', ?, 0, NULL, ?)
        """,
        (default_cols, now),
    )


def initialize_database(db: DatabaseManager) -> None:
    """Create schema tables idempotently, apply pending migrations, and seed baseline data."""
    now = utc_now_iso()
    try:
        with db.connection() as conn:
            conn.executescript(_SCHEMA_SQL)
        _apply_migrations(db, now)
        with db.transaction() as conn:
            _seed_roles_and_permissions(conn, now)
            _seed_default_settings(conn, now)
    except sqlite3.Error as exc:
        raise DatabaseError(f"Failed to initialize database schema: {exc}") from exc


def get_schema_version(db: DatabaseManager) -> int:
    try:
        with db.connection() as conn:
            row = conn.execute(
                "SELECT COALESCE(MAX(version), 0) AS v FROM schema_migrations"
            ).fetchone()
            return int(row["v"]) if row else 0
    except sqlite3.Error as exc:
        raise DatabaseError(f"Failed to read schema version: {exc}") from exc
