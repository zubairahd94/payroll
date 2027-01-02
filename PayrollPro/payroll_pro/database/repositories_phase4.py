"""Pure SQLite repositories for Phase 4 attendance, shifts, holidays, leaves, punches, and OT."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from payroll_pro.database.repositories_phase3 import _next_sequence_code
from payroll_pro.models import (
    AttendanceHistoryEntry,
    AttendanceRecord,
    AttendanceSettings,
    Holiday,
    ImportBatch,
    LeaveRecord,
    OvertimeRecord,
    Shift,
    ShiftAssignment,
)


def _row_to_settings(r: sqlite3.Row) -> AttendanceSettings:
    try:
        wd = tuple(str(x) for x in json.loads(r["working_days_json"]))
    except (json.JSONDecodeError, TypeError):
        wd = ()
    try:
        wo = tuple(str(x) for x in json.loads(r["weekly_off_days_json"]))
    except (json.JSONDecodeError, TypeError):
        wo = ()
    return AttendanceSettings(
        working_days=wd,
        weekly_off_days=wo,
        full_day_minutes=int(r["full_day_minutes"]),
        half_day_minutes=int(r["half_day_minutes"]),
        grace_period_minutes=int(r["grace_period_minutes"]),
        duplicate_punch_window_seconds=int(r["duplicate_punch_window_seconds"]),
        ot_enabled=bool(r["ot_enabled"]),
        ot_min_minutes=int(r["ot_min_minutes"]),
        ot_rate_normal_paise=int(r["ot_rate_normal_paise"]),
        ot_rate_weekly_off_paise=int(r["ot_rate_weekly_off_paise"]),
        ot_rate_holiday_paise=int(r["ot_rate_holiday_paise"]),
        updated_by=int(r["updated_by"]) if r["updated_by"] is not None else None,
        updated_at=str(r["updated_at"]),
    )


class AttendanceSettingsRepository:
    def get(self, conn: sqlite3.Connection) -> AttendanceSettings:
        row = conn.execute("SELECT * FROM attendance_settings WHERE id = 1").fetchone()
        return _row_to_settings(row)

    def update(
        self,
        conn: sqlite3.Connection,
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
        updated_by: int | None,
        updated_at: str,
    ) -> None:
        conn.execute(
            """
            UPDATE attendance_settings
            SET working_days_json = ?, weekly_off_days_json = ?,
                full_day_minutes = ?, half_day_minutes = ?, grace_period_minutes = ?,
                duplicate_punch_window_seconds = ?, ot_enabled = ?, ot_min_minutes = ?,
                ot_rate_normal_paise = ?, ot_rate_weekly_off_paise = ?, ot_rate_holiday_paise = ?,
                updated_by = ?, updated_at = ?
            WHERE id = 1
            """,
            (
                json.dumps(working_days),
                json.dumps(weekly_off_days),
                full_day_minutes,
                half_day_minutes,
                grace_period_minutes,
                duplicate_punch_window_seconds,
                1 if ot_enabled else 0,
                ot_min_minutes,
                ot_rate_normal_paise,
                ot_rate_weekly_off_paise,
                ot_rate_holiday_paise,
                updated_by,
                updated_at,
            ),
        )


def _row_to_shift(r: sqlite3.Row) -> Shift:
    return Shift(
        id=int(r["id"]),
        shift_code=str(r["shift_code"]),
        name=str(r["name"]),
        start_time=str(r["start_time"]),
        end_time=str(r["end_time"]),
        break_minutes=int(r["break_minutes"]),
        total_working_minutes=int(r["total_working_minutes"]),
        grace_period_minutes=int(r["grace_period_minutes"]),
        is_overnight=bool(r["is_overnight"]),
        is_active=bool(r["is_active"]),
        created_by=int(r["created_by"]) if r["created_by"] is not None else None,
        created_at=str(r["created_at"]),
        updated_at=str(r["updated_at"]),
    )


class ShiftRepository:
    def allocate_code(self, conn: sqlite3.Connection, prefix: str) -> str:
        return _next_sequence_code(conn, "shift", prefix, "shifts", "shift_code")

    def list_all(
        self, conn: sqlite3.Connection, *, active_only: bool | None = None
    ) -> list[Shift]:
        where = ""
        if active_only is True:
            where = "WHERE is_active = 1"
        elif active_only is False:
            where = "WHERE is_active = 0"
        rows = conn.execute(f"SELECT * FROM shifts {where} ORDER BY shift_code ASC").fetchall()
        return [_row_to_shift(r) for r in rows]

    def get_by_id(self, conn: sqlite3.Connection, shift_id: int) -> Shift | None:
        row = conn.execute("SELECT * FROM shifts WHERE id = ?", (shift_id,)).fetchone()
        return _row_to_shift(row) if row else None

    def get_by_name(self, conn: sqlite3.Connection, name: str) -> Shift | None:
        row = conn.execute("SELECT * FROM shifts WHERE name = ? COLLATE NOCASE", (name,)).fetchone()
        return _row_to_shift(row) if row else None

    def create(
        self,
        conn: sqlite3.Connection,
        *,
        shift_code: str,
        name: str,
        start_time: str,
        end_time: str,
        break_minutes: int,
        total_working_minutes: int,
        grace_period_minutes: int,
        is_overnight: bool,
        is_active: bool,
        created_by: int | None,
        now: str,
    ) -> int:
        cur = conn.execute(
            """
            INSERT INTO shifts (
                shift_code, name, start_time, end_time, break_minutes,
                total_working_minutes, grace_period_minutes, is_overnight,
                is_active, created_by, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                shift_code,
                name,
                start_time,
                end_time,
                break_minutes,
                total_working_minutes,
                grace_period_minutes,
                1 if is_overnight else 0,
                1 if is_active else 0,
                created_by,
                now,
                now,
            ),
        )
        return int(cur.lastrowid)

    def update(
        self,
        conn: sqlite3.Connection,
        *,
        shift_id: int,
        name: str,
        start_time: str,
        end_time: str,
        break_minutes: int,
        total_working_minutes: int,
        grace_period_minutes: int,
        is_overnight: bool,
        is_active: bool,
        updated_at: str,
    ) -> None:
        conn.execute(
            """
            UPDATE shifts
            SET name = ?, start_time = ?, end_time = ?, break_minutes = ?,
                total_working_minutes = ?, grace_period_minutes = ?,
                is_overnight = ?, is_active = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                name,
                start_time,
                end_time,
                break_minutes,
                total_working_minutes,
                grace_period_minutes,
                1 if is_overnight else 0,
                1 if is_active else 0,
                updated_at,
                shift_id,
            ),
        )


class ShiftAssignmentRepository:
    def assign(
        self,
        conn: sqlite3.Connection,
        *,
        employee_id: int,
        shift_id: int,
        effective_from: str,
        assigned_by: int | None,
        now: str,
    ) -> int:
        conn.execute(
            "UPDATE employee_shift_assignments SET is_current = 0 WHERE employee_id = ? AND is_current = 1",
            (employee_id,),
        )
        cur = conn.execute(
            """
            INSERT INTO employee_shift_assignments (
                employee_id, shift_id, effective_from, is_current, assigned_by, created_at
            ) VALUES (?, ?, ?, 1, ?, ?)
            """,
            (employee_id, shift_id, effective_from, assigned_by, now),
        )
        return int(cur.lastrowid)

    def get_current_shift(self, conn: sqlite3.Connection, employee_id: int) -> Shift | None:
        row = conn.execute(
            """
            SELECT s.*
            FROM employee_shift_assignments a
            JOIN shifts s ON s.id = a.shift_id
            WHERE a.employee_id = ? AND a.is_current = 1
            ORDER BY a.id DESC LIMIT 1
            """,
            (employee_id,),
        ).fetchone()
        return _row_to_shift(row) if row else None

    def list_current(
        self, conn: sqlite3.Connection, *, department_id: int | None = None
    ) -> list[ShiftAssignment]:
        where = "WHERE a.is_current = 1"
        params: list[Any] = []
        if department_id is not None:
            where += " AND e.department_id = ?"
            params.append(department_id)
        rows = conn.execute(
            f"""
            SELECT a.id, a.employee_id, e.emp_code, e.full_name AS employee_name,
                   d.name AS department_name, a.shift_id, s.shift_code, s.name AS shift_name,
                   a.effective_from, a.is_current, COALESCE(u.username, 'system') AS assigned_by_name,
                   a.created_at
            FROM employee_shift_assignments a
            JOIN employees e ON e.id = a.employee_id
            JOIN departments d ON d.id = e.department_id
            JOIN shifts s ON s.id = a.shift_id
            LEFT JOIN users u ON u.id = a.assigned_by
            {where}
            ORDER BY e.emp_code COLLATE NOCASE ASC
            """,
            params,
        ).fetchall()
        return [
            ShiftAssignment(
                id=int(r["id"]),
                employee_id=int(r["employee_id"]),
                emp_code=str(r["emp_code"]),
                employee_name=str(r["employee_name"]),
                department_name=str(r["department_name"]),
                shift_id=int(r["shift_id"]),
                shift_code=str(r["shift_code"]),
                shift_name=str(r["shift_name"]),
                effective_from=str(r["effective_from"]),
                is_current=bool(r["is_current"]),
                assigned_by_name=str(r["assigned_by_name"]),
                created_at=str(r["created_at"]),
            )
            for r in rows
        ]


def _row_to_holiday(r: sqlite3.Row) -> Holiday:
    return Holiday(
        id=int(r["id"]),
        name=str(r["name"]),
        holiday_date=str(r["holiday_date"]),
        holiday_type=str(r["holiday_type"]),
        remarks=str(r["remarks"] or ""),
        is_active=bool(r["is_active"]),
        created_by=int(r["created_by"]) if r["created_by"] is not None else None,
        created_at=str(r["created_at"]),
        updated_at=str(r["updated_at"]),
    )


class HolidayRepository:
    def list_all(
        self, conn: sqlite3.Connection, *, active_only: bool | None = None
    ) -> list[Holiday]:
        where = ""
        if active_only is True:
            where = "WHERE is_active = 1"
        elif active_only is False:
            where = "WHERE is_active = 0"
        rows = conn.execute(f"SELECT * FROM holidays {where} ORDER BY holiday_date ASC, name ASC").fetchall()
        return [_row_to_holiday(r) for r in rows]

    def get_by_id(self, conn: sqlite3.Connection, holiday_id: int) -> Holiday | None:
        row = conn.execute("SELECT * FROM holidays WHERE id = ?", (holiday_id,)).fetchone()
        return _row_to_holiday(row) if row else None

    def is_holiday(self, conn: sqlite3.Connection, date_str: str) -> Holiday | None:
        row = conn.execute(
            "SELECT * FROM holidays WHERE holiday_date = ? AND is_active = 1 LIMIT 1",
            (date_str,),
        ).fetchone()
        return _row_to_holiday(row) if row else None

    def create(
        self,
        conn: sqlite3.Connection,
        *,
        name: str,
        holiday_date: str,
        holiday_type: str,
        remarks: str,
        is_active: bool,
        created_by: int | None,
        now: str,
    ) -> int:
        cur = conn.execute(
            """
            INSERT INTO holidays (name, holiday_date, holiday_type, remarks, is_active, created_by, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (name, holiday_date, holiday_type, remarks, 1 if is_active else 0, created_by, now, now),
        )
        return int(cur.lastrowid)

    def update(
        self,
        conn: sqlite3.Connection,
        *,
        holiday_id: int,
        name: str,
        holiday_date: str,
        holiday_type: str,
        remarks: str,
        is_active: bool,
        updated_at: str,
    ) -> None:
        conn.execute(
            """
            UPDATE holidays
            SET name = ?, holiday_date = ?, holiday_type = ?, remarks = ?, is_active = ?, updated_at = ?
            WHERE id = ?
            """,
            (name, holiday_date, holiday_type, remarks, 1 if is_active else 0, updated_at, holiday_id),
        )


_ATT_SELECT = """
SELECT
    a.*, e.emp_code, e.full_name AS employee_name, d.name AS department_name,
    s.shift_code, s.name AS shift_name,
    COALESCE(u.username, '') AS approved_by_name
FROM attendance_records a
JOIN employees e ON e.id = a.employee_id
JOIN departments d ON d.id = e.department_id
JOIN shifts s ON s.id = a.shift_id
LEFT JOIN users u ON u.id = a.approved_by
"""


def _row_to_att(r: sqlite3.Row) -> AttendanceRecord:
    return AttendanceRecord(
        id=int(r["id"]),
        employee_id=int(r["employee_id"]),
        emp_code=str(r["emp_code"]),
        employee_name=str(r["employee_name"]),
        department_name=str(r["department_name"]),
        attendance_date=str(r["attendance_date"]),
        shift_id=int(r["shift_id"]),
        shift_code=str(r["shift_code"]),
        shift_name=str(r["shift_name"]),
        in_time=str(r["in_time"] or ""),
        out_time=str(r["out_time"] or ""),
        break_minutes=int(r["break_minutes"]),
        gross_minutes=int(r["gross_minutes"]),
        net_minutes=int(r["net_minutes"]),
        late_minutes=int(r["late_minutes"]),
        early_departure_minutes=int(r["early_departure_minutes"]),
        shortage_minutes=int(r["shortage_minutes"]),
        extra_minutes=int(r["extra_minutes"]),
        status=str(r["status"]),
        is_missing_punch=bool(r["is_missing_punch"]),
        is_holiday=bool(r["is_holiday"]),
        is_weekly_off=bool(r["is_weekly_off"]),
        source=str(r["source"]),
        approval_status=str(r["approval_status"]),
        approved_by_name=str(r["approved_by_name"]),
        approved_at=r["approved_at"],
        remarks=str(r["remarks"] or ""),
        created_at=str(r["created_at"]),
        updated_at=str(r["updated_at"]),
    )


class AttendanceRepository:
    def get_by_id(self, conn: sqlite3.Connection, att_id: int) -> AttendanceRecord | None:
        row = conn.execute(f"{_ATT_SELECT} WHERE a.id = ?", (att_id,)).fetchone()
        return _row_to_att(row) if row else None

    def find_existing(
        self, conn: sqlite3.Connection, employee_id: int, attendance_date: str, shift_id: int
    ) -> AttendanceRecord | None:
        row = conn.execute(
            f"{_ATT_SELECT} WHERE a.employee_id = ? AND a.attendance_date = ? AND a.shift_id = ?",
            (employee_id, attendance_date, shift_id),
        ).fetchone()
        return _row_to_att(row) if row else None

    def create(self, conn: sqlite3.Connection, **kw: Any) -> int:
        cur = conn.execute(
            """
            INSERT INTO attendance_records (
                employee_id, attendance_date, shift_id, in_time, out_time,
                break_minutes, gross_minutes, net_minutes, late_minutes,
                early_departure_minutes, shortage_minutes, extra_minutes,
                status, is_missing_punch, is_holiday, is_weekly_off,
                source, approval_status, remarks, created_by, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Pending', ?, ?, ?, ?)
            """,
            (
                kw["employee_id"], kw["attendance_date"], kw["shift_id"],
                kw["in_time"], kw["out_time"], kw["break_minutes"],
                kw["gross_minutes"], kw["net_minutes"], kw["late_minutes"],
                kw["early_departure_minutes"], kw["shortage_minutes"], kw["extra_minutes"],
                kw["status"],
                1 if kw["is_missing_punch"] else 0,
                1 if kw["is_holiday"] else 0,
                1 if kw["is_weekly_off"] else 0,
                kw["source"], kw["remarks"], kw["created_by"], kw["now"], kw["now"],
            ),
        )
        return int(cur.lastrowid)

    def update(self, conn: sqlite3.Connection, att_id: int, **kw: Any) -> None:
        conn.execute(
            """
            UPDATE attendance_records
            SET in_time = ?, out_time = ?, break_minutes = ?,
                gross_minutes = ?, net_minutes = ?, late_minutes = ?,
                early_departure_minutes = ?, shortage_minutes = ?, extra_minutes = ?,
                status = ?, is_missing_punch = ?, is_holiday = ?, is_weekly_off = ?,
                remarks = ?, approval_status = 'Pending', approved_by = NULL, approved_at = NULL,
                updated_at = ?
            WHERE id = ?
            """,
            (
                kw["in_time"], kw["out_time"], kw["break_minutes"],
                kw["gross_minutes"], kw["net_minutes"], kw["late_minutes"],
                kw["early_departure_minutes"], kw["shortage_minutes"], kw["extra_minutes"],
                kw["status"],
                1 if kw["is_missing_punch"] else 0,
                1 if kw["is_holiday"] else 0,
                1 if kw["is_weekly_off"] else 0,
                kw["remarks"], kw["now"], att_id,
            ),
        )

    def approve(self, conn: sqlite3.Connection, att_id: int, approved_by: int | None, now: str) -> None:
        conn.execute(
            """
            UPDATE attendance_records
            SET approval_status = 'Approved', approved_by = ?, approved_at = ?, updated_at = ?
            WHERE id = ?
            """,
            (approved_by, now, now, att_id),
        )

    def query(
        self,
        conn: sqlite3.Connection,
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
        clauses: list[str] = []
        params: list[Any] = []
        if date_from:
            clauses.append("a.attendance_date >= ?")
            params.append(date_from)
        if date_to:
            clauses.append("a.attendance_date <= ?")
            params.append(date_to)
        if department_id is not None:
            clauses.append("e.department_id = ?")
            params.append(department_id)
        if employee_id is not None:
            clauses.append("a.employee_id = ?")
            params.append(employee_id)
        if status:
            clauses.append("a.status = ?")
            params.append(status)
        if approval_status:
            clauses.append("a.approval_status = ?")
            params.append(approval_status)
        if late_only:
            clauses.append("a.late_minutes > 0")
        if early_only:
            clauses.append("a.early_departure_minutes > 0")
        if missing_punch_only:
            clauses.append("a.is_missing_punch = 1")
        if holiday_only:
            clauses.append("a.is_holiday = 1")
        if weekly_off_only:
            clauses.append("a.is_weekly_off = 1")
        if search:
            like = f"%{search}%"
            clauses.append("(e.emp_code LIKE ? OR e.full_name LIKE ?)")
            params.extend([like, like])
        where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        total = int(
            conn.execute(
                f"SELECT COUNT(*) AS cnt FROM attendance_records a JOIN employees e ON e.id = a.employee_id {where_sql}",
                params,
            ).fetchone()["cnt"]
        )
        rows = conn.execute(
            f"{_ATT_SELECT} {where_sql} ORDER BY a.attendance_date DESC, e.emp_code COLLATE NOCASE ASC LIMIT ? OFFSET ?",
            [*params, limit, offset],
        ).fetchall()
        return [_row_to_att(r) for r in rows], total

    def add_history(
        self,
        conn: sqlite3.Connection,
        *,
        attendance_id: int,
        event_type: str,
        summary: str,
        changes: dict[str, Any] | None,
        actor_user_id: int | None,
        actor_username: str,
        now: str,
    ) -> None:
        conn.execute(
            """
            INSERT INTO attendance_history (
                attendance_id, event_type, summary, changes_json,
                actor_user_id, actor_username, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                attendance_id, event_type, summary,
                json.dumps(changes or {}, ensure_ascii=False, sort_keys=True),
                actor_user_id, actor_username, now,
            ),
        )

    def list_history(
        self, conn: sqlite3.Connection, attendance_id: int
    ) -> list[AttendanceHistoryEntry]:
        rows = conn.execute(
            "SELECT * FROM attendance_history WHERE attendance_id = ? ORDER BY id DESC",
            (attendance_id,),
        ).fetchall()
        out: list[AttendanceHistoryEntry] = []
        for r in rows:
            try:
                chg = json.loads(r["changes_json"]) if r["changes_json"] else {}
            except (json.JSONDecodeError, TypeError):
                chg = {}
            out.append(
                AttendanceHistoryEntry(
                    id=int(r["id"]),
                    attendance_id=int(r["attendance_id"]),
                    event_type=str(r["event_type"]),
                    summary=str(r["summary"]),
                    changes=chg if isinstance(chg, dict) else {},
                    actor_user_id=int(r["actor_user_id"]) if r["actor_user_id"] is not None else None,
                    actor_username=str(r["actor_username"]),
                    created_at=str(r["created_at"]),
                )
            )
        return out

    def today_summary(self, conn: sqlite3.Connection, today_str: str) -> dict[str, int]:
        rows = conn.execute(
            """
            SELECT status, COUNT(*) AS cnt
            FROM attendance_records
            WHERE attendance_date = ?
            GROUP BY status
            """,
            (today_str,),
        ).fetchall()
        counts = {str(r["status"]): int(r["cnt"]) for r in rows}
        return {
            "present": counts.get("Present", 0) + counts.get("Work From Home", 0) + counts.get("Half Day", 0),
            "absent": counts.get("Absent", 0),
            "leave": counts.get("Leave", 0),
            "weekly_off": counts.get("Weekly Off", 0),
            "holiday": counts.get("Holiday", 0),
        }


class BiometricPunchRepository:
    def allocate_batch_code(self, conn: sqlite3.Connection, prefix: str) -> str:
        return _next_sequence_code(conn, "import_batch", prefix, "attendance_import_batches", "batch_code")

    def create_batch(
        self,
        conn: sqlite3.Connection,
        *,
        batch_code: str,
        file_name: str,
        file_type: str,
        total_rows: int,
        valid_punches: int,
        duplicate_punches: int,
        missing_punch_days: int,
        error_count: int,
        errors_json: str,
        imported_by: int | None,
        now: str,
    ) -> int:
        cur = conn.execute(
            """
            INSERT INTO attendance_import_batches (
                batch_code, file_name, file_type, total_rows,
                valid_punches, duplicate_punches, missing_punch_days,
                error_count, errors_json, imported_by, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                batch_code, file_name, file_type, total_rows,
                valid_punches, duplicate_punches, missing_punch_days,
                error_count, errors_json, imported_by, now,
            ),
        )
        return int(cur.lastrowid)

    def insert_punch(
        self,
        conn: sqlite3.Connection,
        *,
        import_batch_id: int | None,
        employee_id: int,
        emp_code: str,
        punch_datetime: str,
        punch_date: str,
        punch_time: str,
        device_id: str,
        source: str,
        is_duplicate: bool,
        now: str,
    ) -> int:
        cur = conn.execute(
            """
            INSERT INTO attendance_punches (
                import_batch_id, employee_id, emp_code, punch_datetime,
                punch_date, punch_time, device_id, source, is_duplicate, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                import_batch_id, employee_id, emp_code, punch_datetime,
                punch_date, punch_time, device_id, source, 1 if is_duplicate else 0, now,
            ),
        )
        return int(cur.lastrowid)

    def list_batches(self, conn: sqlite3.Connection) -> list[ImportBatch]:
        rows = conn.execute(
            """
            SELECT b.*, COALESCE(u.username, 'system') AS imported_by_name
            FROM attendance_import_batches b
            LEFT JOIN users u ON u.id = b.imported_by
            ORDER BY b.id DESC
            """
        ).fetchall()
        return [
            ImportBatch(
                id=int(r["id"]),
                batch_code=str(r["batch_code"]),
                file_name=str(r["file_name"]),
                file_type=str(r["file_type"]),
                total_rows=int(r["total_rows"]),
                valid_punches=int(r["valid_punches"]),
                duplicate_punches=int(r["duplicate_punches"]),
                missing_punch_days=int(r["missing_punch_days"]),
                error_count=int(r["error_count"]),
                imported_by_name=str(r["imported_by_name"]),
                created_at=str(r["created_at"]),
            )
            for r in rows
        ]


_OT_SELECT = """
SELECT
    o.*, e.emp_code, e.full_name AS employee_name, d.name AS department_name,
    COALESCE(req.username, 'system') AS requested_by_name,
    COALESCE(app.username, '') AS approved_by_name
FROM overtime_records o
JOIN employees e ON e.id = o.employee_id
JOIN departments d ON d.id = e.department_id
LEFT JOIN users req ON req.id = o.requested_by
LEFT JOIN users app ON app.id = o.approved_by
"""


def _row_to_ot(r: sqlite3.Row) -> OvertimeRecord:
    return OvertimeRecord(
        id=int(r["id"]),
        ot_code=str(r["ot_code"]),
        employee_id=int(r["employee_id"]),
        emp_code=str(r["emp_code"]),
        employee_name=str(r["employee_name"]),
        department_name=str(r["department_name"]),
        ot_date=str(r["ot_date"]),
        ot_type=str(r["ot_type"]),
        regular_minutes=int(r["regular_minutes"]),
        ot_minutes=int(r["ot_minutes"]),
        rate_paise_per_hr=int(r["rate_paise_per_hr"]),
        amount_paise=int(r["amount_paise"]),
        reason=str(r["reason"]),
        status=str(r["status"]),
        remarks=str(r["remarks"] or ""),
        requested_by_name=str(r["requested_by_name"]),
        approved_by_name=str(r["approved_by_name"]),
        approved_at=r["approved_at"],
        decision_remarks=str(r["decision_remarks"] or ""),
        created_at=str(r["created_at"]),
        updated_at=str(r["updated_at"]),
    )


class OvertimeRepository:
    def allocate_code(self, conn: sqlite3.Connection, prefix: str) -> str:
        return _next_sequence_code(conn, "overtime", prefix, "overtime_records", "ot_code")

    def create(self, conn: sqlite3.Connection, **kw: Any) -> int:
        cur = conn.execute(
            """
            INSERT INTO overtime_records (
                ot_code, employee_id, ot_date, ot_type, regular_minutes, ot_minutes,
                rate_paise_per_hr, amount_paise, reason, status, remarks,
                requested_by, approved_by, approved_at, decision_remarks, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'Pending', ?, ?, NULL, NULL, '', ?, ?)
            """,
            (
                kw["ot_code"], kw["employee_id"], kw["ot_date"], kw["ot_type"],
                kw["regular_minutes"], kw["ot_minutes"], kw["rate_paise_per_hr"],
                kw["amount_paise"], kw["reason"], kw["remarks"],
                kw["requested_by"], kw["now"], kw["now"],
            ),
        )
        return int(cur.lastrowid)

    def get_by_id(self, conn: sqlite3.Connection, ot_id: int) -> OvertimeRecord | None:
        row = conn.execute(f"{_OT_SELECT} WHERE o.id = ?", (ot_id,)).fetchone()
        return _row_to_ot(row) if row else None

    def set_status(
        self,
        conn: sqlite3.Connection,
        *,
        ot_id: int,
        status: str,
        approved_by: int | None,
        decision_remarks: str,
        now: str,
    ) -> None:
        conn.execute(
            """
            UPDATE overtime_records
            SET status = ?, approved_by = COALESCE(?, approved_by),
                approved_at = COALESCE(approved_at, ?), decision_remarks = ?, updated_at = ?
            WHERE id = ?
            """,
            (status, approved_by, now, decision_remarks, now, ot_id),
        )

    def list_records(
        self,
        conn: sqlite3.Connection,
        *,
        date_from: str = "",
        date_to: str = "",
        department_id: int | None = None,
        employee_id: int | None = None,
        status: str = "",
        search: str = "",
    ) -> list[OvertimeRecord]:
        clauses: list[str] = []
        params: list[Any] = []
        if date_from:
            clauses.append("o.ot_date >= ?")
            params.append(date_from)
        if date_to:
            clauses.append("o.ot_date <= ?")
            params.append(date_to)
        if department_id is not None:
            clauses.append("e.department_id = ?")
            params.append(department_id)
        if employee_id is not None:
            clauses.append("o.employee_id = ?")
            params.append(employee_id)
        if status:
            clauses.append("o.status = ?")
            params.append(status)
        if search:
            like = f"%{search}%"
            clauses.append("(o.ot_code LIKE ? OR e.emp_code LIKE ? OR e.full_name LIKE ? OR o.reason LIKE ?)")
            params.extend([like, like, like, like])
        where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        rows = conn.execute(f"{_OT_SELECT} {where_sql} ORDER BY o.ot_date DESC, o.id DESC", params).fetchall()
        return [_row_to_ot(r) for r in rows]

    def count_pending(self, conn: sqlite3.Connection) -> int:
        return int(
            conn.execute("SELECT COUNT(*) AS cnt FROM overtime_records WHERE status = 'Pending'").fetchone()["cnt"]
        )


_LEAVE_SELECT = """
SELECT
    l.*, e.emp_code, e.full_name AS employee_name, d.name AS department_name,
    COALESCE(req.username, 'system') AS requested_by_name,
    COALESCE(app.username, '') AS approved_by_name
FROM leave_records l
JOIN employees e ON e.id = l.employee_id
JOIN departments d ON d.id = e.department_id
LEFT JOIN users req ON req.id = l.requested_by
LEFT JOIN users app ON app.id = l.approved_by
"""


def _row_to_leave(r: sqlite3.Row) -> LeaveRecord:
    return LeaveRecord(
        id=int(r["id"]),
        leave_code=str(r["leave_code"]),
        employee_id=int(r["employee_id"]),
        emp_code=str(r["emp_code"]),
        employee_name=str(r["employee_name"]),
        department_name=str(r["department_name"]),
        leave_date=str(r["leave_date"]),
        leave_type=str(r["leave_type"]),
        num_days=str(r["num_days"]),
        reason=str(r["reason"]),
        approval_status=str(r["approval_status"]),
        requested_by_name=str(r["requested_by_name"]),
        approved_by_name=str(r["approved_by_name"]),
        approved_at=r["approved_at"],
        decision_remarks=str(r["decision_remarks"] or ""),
        created_at=str(r["created_at"]),
        updated_at=str(r["updated_at"]),
    )


class LeaveRepository:
    def allocate_code(self, conn: sqlite3.Connection, prefix: str) -> str:
        return _next_sequence_code(conn, "leave", prefix, "leave_records", "leave_code")

    def create(self, conn: sqlite3.Connection, **kw: Any) -> int:
        cur = conn.execute(
            """
            INSERT INTO leave_records (
                leave_code, employee_id, leave_date, leave_type, num_days,
                reason, approval_status, requested_by, approved_by, approved_at,
                decision_remarks, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, 'Pending', ?, NULL, NULL, '', ?, ?)
            """,
            (
                kw["leave_code"], kw["employee_id"], kw["leave_date"], kw["leave_type"],
                kw["num_days"], kw["reason"], kw["requested_by"], kw["now"], kw["now"],
            ),
        )
        return int(cur.lastrowid)

    def get_by_id(self, conn: sqlite3.Connection, leave_id: int) -> LeaveRecord | None:
        row = conn.execute(f"{_LEAVE_SELECT} WHERE l.id = ?", (leave_id,)).fetchone()
        return _row_to_leave(row) if row else None

    def set_decision(
        self,
        conn: sqlite3.Connection,
        *,
        leave_id: int,
        approval_status: str,
        approved_by: int | None,
        decision_remarks: str,
        now: str,
    ) -> None:
        conn.execute(
            """
            UPDATE leave_records
            SET approval_status = ?, approved_by = ?, approved_at = ?, decision_remarks = ?, updated_at = ?
            WHERE id = ?
            """,
            (approval_status, approved_by, now, decision_remarks, now, leave_id),
        )

    def list_records(
        self,
        conn: sqlite3.Connection,
        *,
        date_from: str = "",
        date_to: str = "",
        department_id: int | None = None,
        employee_id: int | None = None,
        approval_status: str = "",
        search: str = "",
    ) -> list[LeaveRecord]:
        clauses: list[str] = []
        params: list[Any] = []
        if date_from:
            clauses.append("l.leave_date >= ?")
            params.append(date_from)
        if date_to:
            clauses.append("l.leave_date <= ?")
            params.append(date_to)
        if department_id is not None:
            clauses.append("e.department_id = ?")
            params.append(department_id)
        if employee_id is not None:
            clauses.append("l.employee_id = ?")
            params.append(employee_id)
        if approval_status:
            clauses.append("l.approval_status = ?")
            params.append(approval_status)
        if search:
            like = f"%{search}%"
            clauses.append("(l.leave_code LIKE ? OR e.emp_code LIKE ? OR e.full_name LIKE ? OR l.reason LIKE ?)")
            params.extend([like, like, like, like])
        where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        rows = conn.execute(f"{_LEAVE_SELECT} {where_sql} ORDER BY l.leave_date DESC, l.id DESC", params).fetchall()
        return [_row_to_leave(r) for r in rows]
