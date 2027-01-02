"""Pure SQLite repositories for Phase 5 payroll settings, statutory configs, schedules, runs, and records."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from payroll_pro.database.repositories_phase3 import _next_sequence_code
from payroll_pro.models import (
    AdvanceRecoverySchedule,
    PayrollHistoryEntry,
    PayrollRecord,
    PayrollRun,
    PayrollSettings,
    PayrollStatutoryConfig,
    PayrollStatutoryHistoryEntry,
    PayrollValidationIssue,
)


class PayrollSettingsRepository:
    def get(self, conn: sqlite3.Connection) -> PayrollSettings:
        r = conn.execute(
            """
            SELECT ps.*, COALESCE(pm.name, '') AS default_payment_mode_name
            FROM payroll_settings ps
            LEFT JOIN payment_modes pm ON pm.id = ps.default_payment_mode_id
            WHERE ps.id = 1
            """
        ).fetchone()
        return PayrollSettings(
            payroll_month=int(r["payroll_month"]),
            payroll_year=int(r["payroll_year"]),
            calc_method=str(r["calc_method"]),
            standard_working_days=int(r["standard_working_days"]),
            rounding_mode=str(r["rounding_mode"]),
            cutoff_day=int(r["cutoff_day"]),
            default_payment_mode_id=int(r["default_payment_mode_id"]) if r["default_payment_mode_id"] is not None else None,
            default_payment_mode_name=str(r["default_payment_mode_name"]),
            require_approval=bool(r["require_approval"]),
            auto_include_approved_ot=bool(r["auto_include_approved_ot"]),
            auto_apply_advance_schedule=bool(r["auto_apply_advance_schedule"]),
            updated_by=int(r["updated_by"]) if r["updated_by"] is not None else None,
            updated_at=str(r["updated_at"]),
        )

    def update(self, conn: sqlite3.Connection, **kw: Any) -> None:
        conn.execute(
            """
            UPDATE payroll_settings
            SET payroll_month = ?, payroll_year = ?, calc_method = ?,
                standard_working_days = ?, rounding_mode = ?, cutoff_day = ?,
                default_payment_mode_id = ?, require_approval = ?,
                auto_include_approved_ot = ?, auto_apply_advance_schedule = ?,
                updated_by = ?, updated_at = ?
            WHERE id = 1
            """,
            (
                kw["payroll_month"], kw["payroll_year"], kw["calc_method"],
                kw["standard_working_days"], kw["rounding_mode"], kw["cutoff_day"],
                kw["default_payment_mode_id"],
                1 if kw["require_approval"] else 0,
                1 if kw["auto_include_approved_ot"] else 0,
                1 if kw["auto_apply_advance_schedule"] else 0,
                kw["updated_by"], kw["updated_at"],
            ),
        )


def _row_to_stat_cfg(r: sqlite3.Row) -> PayrollStatutoryConfig:
    try:
        cats = tuple(str(x) for x in json.loads(r["eligible_categories_json"]))
    except (json.JSONDecodeError, TypeError):
        cats = ()
    return PayrollStatutoryConfig(
        id=int(r["id"]),
        rule_code=str(r["rule_code"]),
        name=str(r["name"]),
        effective_from=str(r["effective_from"]),
        calc_basis=str(r["calc_basis"]),
        eligible_categories=cats,
        wage_ceiling_paise=int(r["wage_ceiling_paise"]),
        employee_rate_percent=str(r["employee_rate_percent"]),
        employer_rate_percent=str(r["employer_rate_percent"]),
        fixed_employee_paise=int(r["fixed_employee_paise"]),
        fixed_employer_paise=int(r["fixed_employer_paise"]),
        is_enabled=bool(r["is_enabled"]),
        updated_by=int(r["updated_by"]) if r["updated_by"] is not None else None,
        updated_at=str(r["updated_at"]),
    )


class PayrollStatutoryRepository:
    def list_all(self, conn: sqlite3.Connection) -> list[PayrollStatutoryConfig]:
        rows = conn.execute(
            "SELECT * FROM payroll_statutory_configs ORDER BY rule_code ASC, effective_from DESC"
        ).fetchall()
        return [_row_to_stat_cfg(r) for r in rows]

    def get_by_id(self, conn: sqlite3.Connection, cfg_id: int) -> PayrollStatutoryConfig | None:
        row = conn.execute("SELECT * FROM payroll_statutory_configs WHERE id = ?", (cfg_id,)).fetchone()
        return _row_to_stat_cfg(row) if row else None

    def upsert(self, conn: sqlite3.Connection, **kw: Any) -> int:
        cats_json = json.dumps(list(kw["eligible_categories"]), ensure_ascii=False)
        existing = conn.execute(
            "SELECT id FROM payroll_statutory_configs WHERE rule_code = ? AND effective_from = ?",
            (kw["rule_code"], kw["effective_from"]),
        ).fetchone()
        if existing:
            cfg_id = int(existing["id"])
            conn.execute(
                """
                UPDATE payroll_statutory_configs
                SET name = ?, calc_basis = ?, eligible_categories_json = ?,
                    wage_ceiling_paise = ?, employee_rate_percent = ?, employer_rate_percent = ?,
                    fixed_employee_paise = ?, fixed_employer_paise = ?,
                    is_enabled = ?, updated_by = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    kw["name"], kw["calc_basis"], cats_json, kw["wage_ceiling_paise"],
                    kw["employee_rate_percent"], kw["employer_rate_percent"],
                    kw["fixed_employee_paise"], kw["fixed_employer_paise"],
                    1 if kw["is_enabled"] else 0, kw["updated_by"], kw["now"], cfg_id,
                ),
            )
            return cfg_id
        cur = conn.execute(
            """
            INSERT INTO payroll_statutory_configs (
                rule_code, name, effective_from, calc_basis, eligible_categories_json,
                wage_ceiling_paise, employee_rate_percent, employer_rate_percent,
                fixed_employee_paise, fixed_employer_paise, is_enabled, updated_by, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                kw["rule_code"], kw["name"], kw["effective_from"], kw["calc_basis"], cats_json,
                kw["wage_ceiling_paise"], kw["employee_rate_percent"], kw["employer_rate_percent"],
                kw["fixed_employee_paise"], kw["fixed_employer_paise"],
                1 if kw["is_enabled"] else 0, kw["updated_by"], kw["now"],
            ),
        )
        return int(cur.lastrowid)

    def add_history(
        self,
        conn: sqlite3.Connection,
        *,
        config_id: int,
        rule_code: str,
        snapshot: dict[str, Any],
        actor_user_id: int | None,
        actor_username: str,
        now: str,
    ) -> None:
        conn.execute(
            """
            INSERT INTO payroll_statutory_history (
                config_id, rule_code, snapshot_json, actor_user_id, actor_username, created_at
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (config_id, rule_code, json.dumps(snapshot, ensure_ascii=False), actor_user_id, actor_username, now),
        )

    def list_history(self, conn: sqlite3.Connection, limit: int = 100) -> list[PayrollStatutoryHistoryEntry]:
        rows = conn.execute(
            "SELECT * FROM payroll_statutory_history ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
        out: list[PayrollStatutoryHistoryEntry] = []
        for r in rows:
            try:
                snap = json.loads(r["snapshot_json"]) if r["snapshot_json"] else {}
            except (json.JSONDecodeError, TypeError):
                snap = {}
            out.append(
                PayrollStatutoryHistoryEntry(
                    id=int(r["id"]),
                    config_id=int(r["config_id"]),
                    rule_code=str(r["rule_code"]),
                    snapshot=snap if isinstance(snap, dict) else {},
                    actor_username=str(r["actor_username"]),
                    created_at=str(r["created_at"]),
                )
            )
        return out


_SCHED_SELECT = """
SELECT
    s.*, e.emp_code, e.full_name AS employee_name, d.name AS department_name,
    COALESCE(req.username, 'system') AS requested_by_name,
    COALESCE(app.username, '') AS approved_by_name,
    COALESCE((
        SELECT SUM(a.amount_paise - a.recovered_paise)
        FROM employee_advances a
        WHERE a.employee_id = s.employee_id
          AND a.status IN ('Paid', 'Partially Recovered')
    ), 0) AS outstanding_balance_paise
FROM advance_recovery_schedules s
JOIN employees e ON e.id = s.employee_id
JOIN departments d ON d.id = e.department_id
LEFT JOIN users req ON req.id = s.requested_by
LEFT JOIN users app ON app.id = s.approved_by
"""


def _row_to_sched(r: sqlite3.Row) -> AdvanceRecoverySchedule:
    return AdvanceRecoverySchedule(
        id=int(r["id"]),
        schedule_code=str(r["schedule_code"]),
        employee_id=int(r["employee_id"]),
        emp_code=str(r["emp_code"]),
        employee_name=str(r["employee_name"]),
        department_name=str(r["department_name"]),
        monthly_amount_paise=int(r["monthly_amount_paise"]),
        effective_from=str(r["effective_from"]),
        status=str(r["status"]),
        remarks=str(r["remarks"] or ""),
        requested_by_name=str(r["requested_by_name"]),
        approved_by_name=str(r["approved_by_name"]),
        approved_at=r["approved_at"],
        outstanding_balance_paise=int(r["outstanding_balance_paise"]),
        created_at=str(r["created_at"]),
        updated_at=str(r["updated_at"]),
    )


class AdvanceScheduleRepository:
    def allocate_code(self, conn: sqlite3.Connection, prefix: str) -> str:
        return _next_sequence_code(conn, "adv_schedule", prefix, "advance_recovery_schedules", "schedule_code")

    def create(self, conn: sqlite3.Connection, **kw: Any) -> int:
        cur = conn.execute(
            """
            INSERT INTO advance_recovery_schedules (
                schedule_code, employee_id, monthly_amount_paise, effective_from,
                status, remarks, requested_by, approved_by, approved_at, created_at, updated_at
            ) VALUES (?, ?, ?, ?, 'Pending', ?, ?, NULL, NULL, ?, ?)
            """,
            (
                kw["schedule_code"], kw["employee_id"], kw["monthly_amount_paise"],
                kw["effective_from"], kw["remarks"], kw["requested_by"], kw["now"], kw["now"],
            ),
        )
        return int(cur.lastrowid)

    def get_by_id(self, conn: sqlite3.Connection, sched_id: int) -> AdvanceRecoverySchedule | None:
        row = conn.execute(f"{_SCHED_SELECT} WHERE s.id = ?", (sched_id,)).fetchone()
        return _row_to_sched(row) if row else None

    def get_active_approved_for_employee(
        self, conn: sqlite3.Connection, employee_id: int, as_of_date: str
    ) -> AdvanceRecoverySchedule | None:
        row = conn.execute(
            f"""
            {_SCHED_SELECT}
            WHERE s.employee_id = ? AND s.status = 'Approved' AND s.effective_from <= ?
            ORDER BY s.effective_from DESC, s.id DESC LIMIT 1
            """,
            (employee_id, as_of_date),
        ).fetchone()
        return _row_to_sched(row) if row else None

    def set_status(
        self,
        conn: sqlite3.Connection,
        *,
        sched_id: int,
        status: str,
        approved_by: int | None,
        remarks: str | None,
        now: str,
    ) -> None:
        if remarks is not None:
            conn.execute(
                """
                UPDATE advance_recovery_schedules
                SET status = ?, approved_by = COALESCE(?, approved_by),
                    approved_at = CASE WHEN ? = 'Approved' THEN COALESCE(approved_at, ?) ELSE approved_at END,
                    remarks = ?, updated_at = ?
                WHERE id = ?
                """,
                (status, approved_by, status, now, remarks, now, sched_id),
            )
        else:
            conn.execute(
                """
                UPDATE advance_recovery_schedules
                SET status = ?, approved_by = COALESCE(?, approved_by),
                    approved_at = CASE WHEN ? = 'Approved' THEN COALESCE(approved_at, ?) ELSE approved_at END,
                    updated_at = ?
                WHERE id = ?
                """,
                (status, approved_by, status, now, now, sched_id),
            )

    def update_amount(
        self, conn: sqlite3.Connection, sched_id: int, monthly_amount_paise: int, remarks: str, now: str
    ) -> None:
        conn.execute(
            "UPDATE advance_recovery_schedules SET monthly_amount_paise = ?, remarks = ?, updated_at = ? WHERE id = ?",
            (monthly_amount_paise, remarks, now, sched_id),
        )

    def list_all(
        self, conn: sqlite3.Connection, *, status: str = "", employee_id: int | None = None
    ) -> list[AdvanceRecoverySchedule]:
        clauses: list[str] = []
        params: list[Any] = []
        if status:
            clauses.append("s.status = ?")
            params.append(status)
        if employee_id is not None:
            clauses.append("s.employee_id = ?")
            params.append(employee_id)
        where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        rows = conn.execute(f"{_SCHED_SELECT} {where} ORDER BY s.id DESC", params).fetchall()
        return [_row_to_sched(r) for r in rows]


_RUN_SELECT = """
SELECT
    r.*,
    COALESCE(d.name, 'All Departments') AS department_name,
    COALESCE(pm.name, '') AS payment_mode_name,
    COALESCE(uc.username, 'system') AS created_by_name,
    COALESCE(ua.username, '') AS approved_by_name,
    COALESCE(uf.username, '') AS finalized_by_name,
    COALESCE(up.username, '') AS paid_by_name,
    COALESCE(ur.username, '') AS reopened_by_name
FROM payroll_runs r
LEFT JOIN departments d ON d.id = r.department_id
LEFT JOIN payment_modes pm ON pm.id = r.payment_mode_id
LEFT JOIN users uc ON uc.id = r.created_by
LEFT JOIN users ua ON ua.id = r.approved_by
LEFT JOIN users uf ON uf.id = r.finalized_by
LEFT JOIN users up ON up.id = r.paid_by
LEFT JOIN users ur ON ur.id = r.reopened_by
"""


def _row_to_run(r: sqlite3.Row) -> PayrollRun:
    return PayrollRun(
        id=int(r["id"]),
        run_code=str(r["run_code"]),
        period_year=int(r["period_year"]),
        period_month=int(r["period_month"]),
        department_id=int(r["department_id"]) if r["department_id"] is not None else None,
        department_name=str(r["department_name"]),
        status=str(r["status"]),
        calc_method=str(r["calc_method"]),
        rounding_mode=str(r["rounding_mode"]),
        employee_count=int(r["employee_count"]),
        total_gross_paise=int(r["total_gross_paise"]),
        total_deductions_paise=int(r["total_deductions_paise"]),
        total_net_paise=int(r["total_net_paise"]),
        total_employer_pf_paise=int(r["total_employer_pf_paise"]),
        total_employer_esi_paise=int(r["total_employer_esi_paise"]),
        total_employer_pt_paise=int(r["total_employer_pt_paise"]),
        error_count=int(r["error_count"]),
        warning_count=int(r["warning_count"]),
        payment_date=r["payment_date"],
        payment_mode_id=int(r["payment_mode_id"]) if r["payment_mode_id"] is not None else None,
        payment_mode_name=str(r["payment_mode_name"]),
        payment_reference=str(r["payment_reference"] or ""),
        reopen_reason=str(r["reopen_reason"] or ""),
        remarks=str(r["remarks"] or ""),
        created_by_name=str(r["created_by_name"]),
        approved_by_name=str(r["approved_by_name"]),
        approved_at=r["approved_at"],
        finalized_by_name=str(r["finalized_by_name"]),
        finalized_at=r["finalized_at"],
        paid_by_name=str(r["paid_by_name"]),
        paid_at=r["paid_at"],
        reopened_by_name=str(r["reopened_by_name"]),
        reopened_at=r["reopened_at"],
        created_at=str(r["created_at"]),
        updated_at=str(r["updated_at"]),
    )


_REC_SELECT = """
SELECT
    p.*, COALESCE(pm.name, '') AS payment_mode_name
FROM payroll_records p
LEFT JOIN payment_modes pm ON pm.id = p.payment_mode_id
"""


def _row_to_rec(r: sqlite3.Row) -> PayrollRecord:
    try:
        snap = json.loads(r["snapshot_json"]) if r["snapshot_json"] else {}
    except (json.JSONDecodeError, TypeError):
        snap = {}
    return PayrollRecord(
        id=int(r["id"]),
        run_id=int(r["run_id"]),
        period_year=int(r["period_year"]),
        period_month=int(r["period_month"]),
        employee_id=int(r["employee_id"]),
        emp_code=str(r["emp_code"]),
        employee_name=str(r["employee_name"]),
        department_id=int(r["department_id"]),
        department_name=str(r["department_name"]),
        designation=str(r["designation"]),
        category_name=str(r["category_name"]),
        salary_structure_id=int(r["salary_structure_id"]) if r["salary_structure_id"] is not None else None,
        salary_structure_code=str(r["salary_structure_code"] or ""),
        calendar_days=int(r["calendar_days"]),
        scheduled_working_days=str(r["scheduled_working_days"]),
        divisor_days=str(r["divisor_days"]),
        active_days_in_period=str(r["active_days_in_period"]),
        present_days=str(r["present_days"]),
        paid_leave_days=str(r["paid_leave_days"]),
        lop_days=str(r["lop_days"]),
        weekly_off_days=str(r["weekly_off_days"]),
        holiday_days=str(r["holiday_days"]),
        payable_days=str(r["payable_days"]),
        basic_paise=int(r["basic_paise"]),
        hra_paise=int(r["hra_paise"]),
        conveyance_paise=int(r["conveyance_paise"]),
        other_allowance_paise=int(r["other_allowance_paise"]),
        special_allowance_paise=int(r["special_allowance_paise"]),
        other_earnings_paise=int(r["other_earnings_paise"]),
        overtime_minutes=int(r["overtime_minutes"]),
        overtime_paise=int(r["overtime_paise"]),
        gross_earnings_paise=int(r["gross_earnings_paise"]),
        employee_pf_paise=int(r["employee_pf_paise"]),
        employee_esi_paise=int(r["employee_esi_paise"]),
        employee_pt_paise=int(r["employee_pt_paise"]),
        lop_deduction_paise=int(r["lop_deduction_paise"]),
        advance_recovery_paise=int(r["advance_recovery_paise"]),
        other_deductions_paise=int(r["other_deductions_paise"]),
        total_deductions_paise=int(r["total_deductions_paise"]),
        net_salary_paise=int(r["net_salary_paise"]),
        rounding_diff_paise=int(r["rounding_diff_paise"]),
        employer_pf_paise=int(r["employer_pf_paise"]),
        employer_esi_paise=int(r["employer_esi_paise"]),
        employer_pt_paise=int(r["employer_pt_paise"]),
        manual_advance_override=bool(r["manual_advance_override"]),
        recovery_posted_id=int(r["recovery_posted_id"]) if r["recovery_posted_id"] is not None else None,
        payment_status=str(r["payment_status"]),
        payment_date=r["payment_date"],
        payment_mode_id=int(r["payment_mode_id"]) if r["payment_mode_id"] is not None else None,
        payment_mode_name=str(r["payment_mode_name"]),
        payment_reference=str(r["payment_reference"] or ""),
        snapshot=snap if isinstance(snap, dict) else {},
        created_at=str(r["created_at"]),
        updated_at=str(r["updated_at"]),
    )


class PayrollRepository:
    def allocate_run_code(self, conn: sqlite3.Connection, prefix: str, year: int, month: int) -> str:
        base = f"{prefix}{year}{month:02d}-"
        return _next_sequence_code(conn, "payroll_run", base, "payroll_runs", "run_code")

    def create_run(self, conn: sqlite3.Connection, **kw: Any) -> int:
        cur = conn.execute(
            """
            INSERT INTO payroll_runs (
                run_code, period_year, period_month, department_id, status,
                calc_method, rounding_mode, remarks, created_by, created_at, updated_at
            ) VALUES (?, ?, ?, ?, 'Draft', ?, ?, ?, ?, ?, ?)
            """,
            (
                kw["run_code"], kw["period_year"], kw["period_month"], kw["department_id"],
                kw["calc_method"], kw["rounding_mode"], kw["remarks"],
                kw["created_by"], kw["now"], kw["now"],
            ),
        )
        return int(cur.lastrowid)

    def get_run(self, conn: sqlite3.Connection, run_id: int) -> PayrollRun | None:
        row = conn.execute(f"{_RUN_SELECT} WHERE r.id = ?", (run_id,)).fetchone()
        return _row_to_run(row) if row else None

    def list_runs(
        self, conn: sqlite3.Connection, *, year: int | None = None, month: int | None = None, status: str = ""
    ) -> list[PayrollRun]:
        clauses: list[str] = []
        params: list[Any] = []
        if year is not None:
            clauses.append("r.period_year = ?")
            params.append(year)
        if month is not None:
            clauses.append("r.period_month = ?")
            params.append(month)
        if status:
            clauses.append("r.status = ?")
            params.append(status)
        where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        rows = conn.execute(
            f"{_RUN_SELECT} {where} ORDER BY r.period_year DESC, r.period_month DESC, r.id DESC", params
        ).fetchall()
        return [_row_to_run(r) for r in rows]

    def refresh_run_totals(self, conn: sqlite3.Connection, run_id: int, now: str) -> None:
        agg = conn.execute(
            """
            SELECT
                COUNT(*) AS cnt,
                COALESCE(SUM(gross_earnings_paise), 0) AS gross,
                COALESCE(SUM(total_deductions_paise), 0) AS ded,
                COALESCE(SUM(net_salary_paise), 0) AS net,
                COALESCE(SUM(employer_pf_paise), 0) AS er_pf,
                COALESCE(SUM(employer_esi_paise), 0) AS er_esi,
                COALESCE(SUM(employer_pt_paise), 0) AS er_pt
            FROM payroll_records WHERE run_id = ?
            """,
            (run_id,),
        ).fetchone()
        err_cnt = int(
            conn.execute(
                "SELECT COUNT(*) AS c FROM payroll_record_validations WHERE run_id = ? AND severity = 'ERROR'",
                (run_id,),
            ).fetchone()["c"]
        )
        warn_cnt = int(
            conn.execute(
                "SELECT COUNT(*) AS c FROM payroll_record_validations WHERE run_id = ? AND severity = 'WARNING' AND is_overridden = 0",
                (run_id,),
            ).fetchone()["c"]
        )
        conn.execute(
            """
            UPDATE payroll_runs
            SET employee_count = ?, total_gross_paise = ?, total_deductions_paise = ?,
                total_net_paise = ?, total_employer_pf_paise = ?, total_employer_esi_paise = ?,
                total_employer_pt_paise = ?, error_count = ?, warning_count = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                int(agg["cnt"]), int(agg["gross"]), int(agg["ded"]), int(agg["net"]),
                int(agg["er_pf"]), int(agg["er_esi"]), int(agg["er_pt"]),
                err_cnt, warn_cnt, now, run_id,
            ),
        )

    def clear_run_draft_data(self, conn: sqlite3.Connection, run_id: int) -> None:
        conn.execute("DELETE FROM payroll_record_overtime_links WHERE payroll_record_id IN (SELECT id FROM payroll_records WHERE run_id = ?)", (run_id,))
        conn.execute("DELETE FROM payroll_records WHERE run_id = ?", (run_id,))
        conn.execute("DELETE FROM payroll_record_validations WHERE run_id = ?", (run_id,))

    def insert_record(self, conn: sqlite3.Connection, **kw: Any) -> int:
        cur = conn.execute(
            """
            INSERT INTO payroll_records (
                run_id, period_year, period_month, employee_id, emp_code, employee_name,
                department_id, department_name, designation, category_name,
                salary_structure_id, salary_structure_code,
                calendar_days, scheduled_working_days, divisor_days, active_days_in_period,
                present_days, paid_leave_days, lop_days, weekly_off_days, holiday_days, payable_days,
                basic_paise, hra_paise, conveyance_paise, other_allowance_paise,
                special_allowance_paise, other_earnings_paise, overtime_minutes, overtime_paise,
                gross_earnings_paise, employee_pf_paise, employee_esi_paise, employee_pt_paise,
                lop_deduction_paise, advance_recovery_paise, other_deductions_paise,
                total_deductions_paise, net_salary_paise, rounding_diff_paise,
                employer_pf_paise, employer_esi_paise, employer_pt_paise,
                manual_advance_override, snapshot_json, created_at, updated_at
            ) VALUES (
                ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
            )
            """,
            (
                kw["run_id"], kw["period_year"], kw["period_month"], kw["employee_id"],
                kw["emp_code"], kw["employee_name"], kw["department_id"], kw["department_name"],
                kw["designation"], kw["category_name"], kw["salary_structure_id"], kw["salary_structure_code"],
                kw["calendar_days"], kw["scheduled_working_days"], kw["divisor_days"], kw["active_days_in_period"],
                kw["present_days"], kw["paid_leave_days"], kw["lop_days"], kw["weekly_off_days"],
                kw["holiday_days"], kw["payable_days"],
                kw["basic_paise"], kw["hra_paise"], kw["conveyance_paise"], kw["other_allowance_paise"],
                kw["special_allowance_paise"], kw["other_earnings_paise"], kw["overtime_minutes"], kw["overtime_paise"],
                kw["gross_earnings_paise"], kw["employee_pf_paise"], kw["employee_esi_paise"], kw["employee_pt_paise"],
                kw["lop_deduction_paise"], kw["advance_recovery_paise"], kw["other_deductions_paise"],
                kw["total_deductions_paise"], kw["net_salary_paise"], kw["rounding_diff_paise"],
                kw["employer_pf_paise"], kw["employer_esi_paise"], kw["employer_pt_paise"],
                1 if kw.get("manual_advance_override") else 0,
                json.dumps(kw.get("snapshot", {}), ensure_ascii=False),
                kw["now"], kw["now"],
            ),
        )
        return int(cur.lastrowid)

    def link_overtime(
        self, conn: sqlite3.Connection, payroll_record_id: int, overtime_id: int, amount_paise: int, ot_minutes: int
    ) -> None:
        conn.execute(
            """
            INSERT INTO payroll_record_overtime_links (payroll_record_id, overtime_id, amount_paise, ot_minutes)
            VALUES (?, ?, ?, ?)
            """,
            (payroll_record_id, overtime_id, amount_paise, ot_minutes),
        )

    def is_overtime_linked_elsewhere(self, conn: sqlite3.Connection, overtime_id: int, exclude_run_id: int | None = None) -> bool:
        if exclude_run_id is None:
            row = conn.execute(
                "SELECT 1 FROM payroll_record_overtime_links WHERE overtime_id = ?", (overtime_id,)
            ).fetchone()
        else:
            row = conn.execute(
                """
                SELECT 1 FROM payroll_record_overtime_links l
                JOIN payroll_records p ON p.id = l.payroll_record_id
                WHERE l.overtime_id = ? AND p.run_id != ?
                """,
                (overtime_id, exclude_run_id),
            ).fetchone()
        return row is not None

    def find_existing_period_record(
        self, conn: sqlite3.Connection, year: int, month: int, employee_id: int, exclude_run_id: int | None = None
    ) -> sqlite3.Row | None:
        if exclude_run_id is None:
            return conn.execute(
                "SELECT id, run_id, emp_code FROM payroll_records WHERE period_year = ? AND period_month = ? AND employee_id = ?",
                (year, month, employee_id),
            ).fetchone()
        return conn.execute(
            "SELECT id, run_id, emp_code FROM payroll_records WHERE period_year = ? AND period_month = ? AND employee_id = ? AND run_id != ?",
            (year, month, employee_id, exclude_run_id),
        ).fetchone()

    def get_record(self, conn: sqlite3.Connection, rec_id: int) -> PayrollRecord | None:
        row = conn.execute(f"{_REC_SELECT} WHERE p.id = ?", (rec_id,)).fetchone()
        return _row_to_rec(row) if row else None

    def list_records(
        self,
        conn: sqlite3.Connection,
        *,
        run_id: int | None = None,
        year: int | None = None,
        month: int | None = None,
        department_id: int | None = None,
        employee_id: int | None = None,
        search: str = "",
    ) -> list[PayrollRecord]:
        clauses: list[str] = []
        params: list[Any] = []
        if run_id is not None:
            clauses.append("p.run_id = ?")
            params.append(run_id)
        if year is not None:
            clauses.append("p.period_year = ?")
            params.append(year)
        if month is not None:
            clauses.append("p.period_month = ?")
            params.append(month)
        if department_id is not None:
            clauses.append("p.department_id = ?")
            params.append(department_id)
        if employee_id is not None:
            clauses.append("p.employee_id = ?")
            params.append(employee_id)
        if search:
            like = f"%{search}%"
            clauses.append("(p.emp_code LIKE ? OR p.employee_name LIKE ? OR p.department_name LIKE ?)")
            params.extend([like, like, like])
        where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        rows = conn.execute(
            f"{_REC_SELECT} {where} ORDER BY p.period_year DESC, p.period_month DESC, p.emp_code COLLATE NOCASE ASC",
            params,
        ).fetchall()
        return [_row_to_rec(r) for r in rows]

    def add_validation(
        self,
        conn: sqlite3.Connection,
        *,
        run_id: int,
        employee_id: int | None,
        emp_code: str,
        severity: str,
        code: str,
        message: str,
        now: str,
    ) -> None:
        conn.execute(
            """
            INSERT INTO payroll_record_validations (
                run_id, employee_id, emp_code, severity, code, message, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (run_id, employee_id, emp_code, severity, code, message, now),
        )

    def list_validations(self, conn: sqlite3.Connection, run_id: int) -> list[PayrollValidationIssue]:
        rows = conn.execute(
            """
            SELECT v.*, COALESCE(u.username, '') AS overridden_by_name
            FROM payroll_record_validations v
            LEFT JOIN users u ON u.id = v.overridden_by
            WHERE v.run_id = ?
            ORDER BY CASE v.severity WHEN 'ERROR' THEN 0 ELSE 1 END, v.emp_code ASC, v.id ASC
            """,
            (run_id,),
        ).fetchall()
        return [
            PayrollValidationIssue(
                id=int(r["id"]),
                run_id=int(r["run_id"]),
                employee_id=int(r["employee_id"]) if r["employee_id"] is not None else None,
                emp_code=str(r["emp_code"]),
                severity=str(r["severity"]),
                code=str(r["code"]),
                message=str(r["message"]),
                is_overridden=bool(r["is_overridden"]),
                override_remarks=str(r["override_remarks"] or ""),
                overridden_by_name=str(r["overridden_by_name"]),
                overridden_at=r["overridden_at"],
                created_at=str(r["created_at"]),
            )
            for r in rows
        ]

    def override_validation(
        self, conn: sqlite3.Connection, val_id: int, remarks: str, actor_id: int | None, now: str
    ) -> None:
        conn.execute(
            """
            UPDATE payroll_record_validations
            SET is_overridden = 1, override_remarks = ?, overridden_by = ?, overridden_at = ?
            WHERE id = ?
            """,
            (remarks, actor_id, now, val_id),
        )

    def add_history(
        self,
        conn: sqlite3.Connection,
        *,
        run_id: int,
        event_type: str,
        from_status: str,
        to_status: str,
        summary: str,
        details: dict[str, Any] | None,
        actor_user_id: int | None,
        actor_username: str,
        now: str,
    ) -> None:
        conn.execute(
            """
            INSERT INTO payroll_history (
                run_id, event_type, from_status, to_status, summary,
                details_json, actor_user_id, actor_username, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                run_id, event_type, from_status, to_status, summary,
                json.dumps(details or {}, ensure_ascii=False),
                actor_user_id, actor_username, now,
            ),
        )

    def list_history(self, conn: sqlite3.Connection, run_id: int) -> list[PayrollHistoryEntry]:
        rows = conn.execute(
            "SELECT * FROM payroll_history WHERE run_id = ? ORDER BY id DESC", (run_id,)
        ).fetchall()
        out: list[PayrollHistoryEntry] = []
        for r in rows:
            try:
                det = json.loads(r["details_json"]) if r["details_json"] else {}
            except (json.JSONDecodeError, TypeError):
                det = {}
            out.append(
                PayrollHistoryEntry(
                    id=int(r["id"]),
                    run_id=int(r["run_id"]),
                    event_type=str(r["event_type"]),
                    from_status=str(r["from_status"]),
                    to_status=str(r["to_status"]),
                    summary=str(r["summary"]),
                    details=det if isinstance(det, dict) else {},
                    actor_username=str(r["actor_username"]),
                    created_at=str(r["created_at"]),
                )
            )
        return out

    def dashboard_period_summary(self, conn: sqlite3.Connection, year: int, month: int) -> tuple[str, int, int]:
        rows = conn.execute(
            "SELECT status, total_net_paise, employee_count FROM payroll_runs WHERE period_year = ? AND period_month = ? ORDER BY id DESC",
            (year, month),
        ).fetchall()
        if not rows:
            return "Not Started", 0, 0
        latest_status = str(rows[0]["status"])
        total_net = sum(int(r["total_net_paise"]) for r in rows)
        total_emp = sum(int(r["employee_count"]) for r in rows)
        return latest_status, total_net, total_emp
