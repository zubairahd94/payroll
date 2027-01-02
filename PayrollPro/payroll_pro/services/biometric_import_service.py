"""Biometric attendance import service (CSV / Excel) with eSSL-ready adapter interface.

NOTE: Direct LAN communication with eSSL biometric devices is NOT implemented in Phase 4.
Only file-based CSV and Excel (.xlsx) imports are active. The abstract BiometricSourceAdapter
defines the contract for future verified hardware integrations without inventing any SDK/API.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections import defaultdict
import csv
from datetime import date, datetime, time
import json
from pathlib import Path
from typing import Any

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill

from payroll_pro.config import IMPORT_CODE_PREFIX
from payroll_pro.database.connection import DatabaseManager
from payroll_pro.database.repositories_phase2 import EmployeeRepository
from payroll_pro.database.repositories_phase4 import (
    AttendanceRepository,
    AttendanceSettingsRepository,
    BiometricPunchRepository,
    HolidayRepository,
    ShiftAssignmentRepository,
    ShiftRepository,
)
from payroll_pro.exceptions import NotFoundError, ValidationError
from payroll_pro.models import ImportBatch, ImportPreview, ImportRowIssue, SessionContext
from payroll_pro.security.permissions import Permission, require_permission
from payroll_pro.services.attendance_engine import calculate_attendance, deduplicate_punches
from payroll_pro.services.audit_service import AuditService
from payroll_pro.time_utils import utc_now_iso


class BiometricSourceAdapter(ABC):
    """Abstract adapter interface prepared for future verified biometric LAN integrations (e.g. eSSL)."""

    @abstractmethod
    def source_name(self) -> str:
        """Human-readable adapter name."""

    @abstractmethod
    def fetch_punches(self, since: datetime, until: datetime) -> list[dict[str, Any]]:
        """Fetch raw punch dicts containing emp_code, punch_datetime, device_id."""


def _parse_date_value(raw: Any) -> date | None:
    if raw is None or raw == "":
        return None
    if isinstance(raw, datetime):
        return raw.date()
    if isinstance(raw, date):
        return raw
    text = str(raw).strip()
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%Y/%m/%d", "%m/%d/%Y", "%d-%b-%Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def _parse_time_value(raw: Any) -> time | None:
    if raw is None or raw == "":
        return None
    if isinstance(raw, datetime):
        return raw.time().replace(microsecond=0)
    if isinstance(raw, time):
        return raw.replace(microsecond=0)
    text = str(raw).strip()
    for fmt in ("%H:%M:%S", "%H:%M", "%I:%M:%S %p", "%I:%M %p"):
        try:
            return datetime.strptime(text, fmt).time()
        except ValueError:
            continue
    return None


def _parse_datetime_value(raw: Any) -> datetime | None:
    if raw is None or raw == "":
        return None
    if isinstance(raw, datetime):
        return raw.replace(microsecond=0)
    text = str(raw).strip()
    for fmt in (
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%Y-%m-%dT%H:%M:%S",
        "%Y-%m-%dT%H:%M",
        "%d-%m-%Y %H:%M:%S",
        "%d-%m-%Y %H:%M",
        "%d/%m/%Y %H:%M:%S",
        "%d/%m/%Y %H:%M",
        "%Y/%m/%d %H:%M:%S",
        "%Y/%m/%d %H:%M",
        "%d-%m-%Y %I:%M:%S %p",
        "%d/%m/%Y %I:%M %p",
    ):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def _read_tabular_file(file_path: Path) -> tuple[str, list[str], list[list[Any]]]:
    if not file_path.exists():
        raise ValidationError(f"File not found: {file_path}")
    suffix = file_path.suffix.lower()
    if suffix == ".csv":
        with file_path.open("r", encoding="utf-8-sig", newline="") as f:
            reader = list(csv.reader(f))
        if not reader:
            raise ValidationError("The selected CSV file is empty.")
        headers = [str(c).strip() for c in reader[0]]
        rows = reader[1:]
        return "CSV", headers, rows
    if suffix in (".xlsx", ".xlsm"):
        wb = load_workbook(filename=str(file_path), read_only=True, data_only=True)
        ws = wb.active
        all_rows = [list(r) for r in ws.iter_rows(values_only=True)]
        wb.close()
        if not all_rows:
            raise ValidationError("The selected Excel file is empty.")
        headers = [str(c).strip() if c is not None else "" for c in all_rows[0]]
        rows = all_rows[1:]
        return "EXCEL", headers, rows
    raise ValidationError("Unsupported file format. Please select a .csv or .xlsx file.")


class BiometricImportService:
    """Validates, previews, reports errors, and atomically imports biometric punch logs."""

    def __init__(
        self,
        db: DatabaseManager,
        audit_service: AuditService,
        employee_repo: EmployeeRepository | None = None,
        settings_repo: AttendanceSettingsRepository | None = None,
        shift_repo: ShiftRepository | None = None,
        shift_assign_repo: ShiftAssignmentRepository | None = None,
        holiday_repo: HolidayRepository | None = None,
        attendance_repo: AttendanceRepository | None = None,
        punch_repo: BiometricPunchRepository | None = None,
    ) -> None:
        self._db = db
        self._audit = audit_service
        self._employees = employee_repo or EmployeeRepository()
        self._settings = settings_repo or AttendanceSettingsRepository()
        self._shifts = shift_repo or ShiftRepository()
        self._shift_assigns = shift_assign_repo or ShiftAssignmentRepository()
        self._holidays = holiday_repo or HolidayRepository()
        self._attendance = attendance_repo or AttendanceRepository()
        self._punches = punch_repo or BiometricPunchRepository()

    def read_headers(self, session: SessionContext | None, file_path: Path | str) -> list[str]:
        require_permission(session, Permission.ATTENDANCE_VIEW)
        _ftype, headers, _rows = _read_tabular_file(Path(file_path))
        return headers

    def preview_import(
        self,
        session: SessionContext | None,
        file_path: Path | str,
        *,
        emp_col: str,
        datetime_col: str = "",
        date_col: str = "",
        time_col: str = "",
        device_col: str = "",
        default_shift_id: int | None = None,
    ) -> ImportPreview:
        require_permission(session, Permission.ATTENDANCE_MANAGE)
        path = Path(file_path)
        file_type, headers, raw_rows = _read_tabular_file(path)

        def _col_idx(name: str) -> int | None:
            if not name:
                return None
            if name not in headers:
                raise ValidationError(f"Column '{name}' not found in file headers.")
            return headers.index(name)

        emp_i = _col_idx(emp_col)
        if emp_i is None:
            raise ValidationError("Employee ID column mapping is required.")
        dt_i = _col_idx(datetime_col)
        d_i = _col_idx(date_col)
        t_i = _col_idx(time_col)
        dev_i = _col_idx(device_col)

        if dt_i is None and (d_i is None or t_i is None):
            raise ValidationError("Map either a combined DateTime column OR both Date and Time columns.")

        issues: list[ImportRowIssue] = []
        grouped: dict[tuple[int, str, str], list[tuple[datetime, str, int]]] = defaultdict(list)

        with self._db.connection() as conn:
            settings = self._settings.get(conn)
            emp_cache = {e.emp_code.upper(): e for e in self._employees.list_for_report(conn)}
            dup_window = settings.duplicate_punch_window_seconds

            for idx, row in enumerate(raw_rows, start=2):
                if not any(cell is not None and str(cell).strip() != "" for cell in row):
                    continue
                raw_emp = str(row[emp_i]).strip() if emp_i < len(row) and row[emp_i] is not None else ""
                if not raw_emp:
                    issues.append(ImportRowIssue(idx, "", str(row), "ERROR", "Missing Employee ID."))
                    continue
                emp = emp_cache.get(raw_emp.upper())
                if emp is None:
                    issues.append(ImportRowIssue(idx, raw_emp, str(row), "ERROR", f"Unknown Employee ID '{raw_emp}'."))
                    continue

                punch_dt: datetime | None = None
                if dt_i is not None:
                    raw_dt = row[dt_i] if dt_i < len(row) else None
                    punch_dt = _parse_datetime_value(raw_dt)
                    if punch_dt is None:
                        issues.append(ImportRowIssue(idx, raw_emp, str(raw_dt), "ERROR", "Invalid DateTime value."))
                        continue
                else:
                    raw_d = row[d_i] if d_i is not None and d_i < len(row) else None
                    raw_t = row[t_i] if t_i is not None and t_i < len(row) else None
                    d_val = _parse_date_value(raw_d)
                    t_val = _parse_time_value(raw_t)
                    if d_val is None or t_val is None:
                        issues.append(
                            ImportRowIssue(idx, raw_emp, f"{raw_d} {raw_t}", "ERROR", "Invalid Date or Time value.")
                        )
                        continue
                    punch_dt = datetime.combine(d_val, t_val)

                dev_val = str(row[dev_i]).strip() if dev_i is not None and dev_i < len(row) and row[dev_i] is not None else ""
                grouped[(emp.id, emp.emp_code, punch_dt.date().isoformat())].append((punch_dt, dev_val, idx))

            valid_punches: list[tuple[int, str, str, str]] = []
            duplicate_count = 0
            missing_punch_days = 0
            daily_summaries: list[dict[str, Any]] = []

            default_shift = self._shifts.get_by_id(conn, default_shift_id) if default_shift_id else None

            for (emp_id, emp_code, att_date), entries in sorted(grouped.items(), key=lambda kv: (kv[0][2], kv[0][1])):
                dt_list = [e[0] for e in entries]
                unique_dts, dup_dts = deduplicate_punches(dt_list, window_seconds=dup_window)
                duplicate_count += len(dup_dts)
                for dup_dt in dup_dts:
                    issues.append(
                        ImportRowIssue(
                            0,
                            emp_code,
                            dup_dt.strftime("%Y-%m-%d %H:%M:%S"),
                            "DUPLICATE",
                            f"Duplicate punch within {dup_window}s window ignored.",
                        )
                    )

                dev_lookup = {e[0]: e[1] for e in entries}
                for u_dt in unique_dts:
                    valid_punches.append(
                        (emp_id, emp_code, u_dt.strftime("%Y-%m-%d %H:%M:%S"), dev_lookup.get(u_dt, ""))
                    )

                first_in = unique_dts[0].strftime("%H:%M") if unique_dts else ""
                last_out = unique_dts[-1].strftime("%H:%M") if len(unique_dts) >= 2 else ""
                is_missing = len(unique_dts) == 1
                if is_missing:
                    missing_punch_days += 1
                    issues.append(
                        ImportRowIssue(
                            0,
                            emp_code,
                            f"{att_date} {first_in}",
                            "MISSING_PUNCH",
                            "Only a single punch found for this day (missing In/Out).",
                        )
                    )

                assigned_shift = self._shift_assigns.get_current_shift(conn, emp_id) or default_shift
                emp_obj = emp_cache.get(emp_code.upper())
                daily_summaries.append(
                    {
                        "employee_id": emp_id,
                        "emp_code": emp_code,
                        "employee_name": emp_obj.full_name if emp_obj else emp_code,
                        "date": att_date,
                        "shift_id": assigned_shift.id if assigned_shift else None,
                        "shift_code": assigned_shift.shift_code if assigned_shift else "—",
                        "in_time": first_in,
                        "out_time": last_out,
                        "punch_count": len(unique_dts),
                        "is_missing_punch": is_missing,
                    }
                )

        return ImportPreview(
            file_name=path.name,
            file_type=file_type,
            total_rows=len([r for r in raw_rows if any(c is not None and str(c).strip() != "" for c in r)]),
            valid_punches=valid_punches,
            duplicate_count=duplicate_count,
            missing_punch_days=missing_punch_days,
            issues=issues,
            daily_summaries=daily_summaries,
        )

    def export_error_report(
        self,
        session: SessionContext | None,
        preview: ImportPreview,
        output_path: Path | str,
    ) -> Path:
        require_permission(session, Permission.ATTENDANCE_MANAGE)
        dest = Path(output_path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.suffix.lower() == ".csv":
            with dest.open("w", encoding="utf-8", newline="") as f:
                writer = csv.writer(f)
                writer.writerow(["Row", "Employee ID", "Issue Type", "Raw Value", "Message"])
                for iss in preview.issues:
                    writer.writerow([iss.row_number or "", iss.emp_code, iss.issue_type, iss.raw_value, iss.message])
            return dest

        if dest.suffix.lower() != ".xlsx":
            dest = dest.with_suffix(".xlsx")
        wb = Workbook()
        ws = wb.active
        ws.title = "Import Issues"
        ws.append(["Row", "Employee ID", "Issue Type", "Raw Value", "Message"])
        for cell in ws[1]:
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="0F172A")
        for iss in preview.issues:
            ws.append([iss.row_number or "", iss.emp_code, iss.issue_type, iss.raw_value, iss.message])
        for col, width in zip("ABCDE", (8, 16, 16, 28, 52)):
            ws.column_dimensions[col].width = width
        wb.save(str(dest))
        return dest

    def commit_import(
        self,
        session: SessionContext | None,
        preview: ImportPreview,
        *,
        default_shift_id: int,
    ) -> tuple[ImportBatch, int, int]:
        """Atomically persist punches & compute daily attendance records.

        Returns (batch, attendance_created, attendance_updated).
        """
        actor = require_permission(session, Permission.ATTENDANCE_MANAGE)
        if not preview.valid_punches:
            raise ValidationError("No valid punches to import.")
        now = utc_now_iso()
        err_count = sum(1 for i in preview.issues if i.issue_type == "ERROR")
        created_att = 0
        updated_att = 0

        with self._db.transaction() as conn:
            default_shift = self._shifts.get_by_id(conn, default_shift_id)
            if not default_shift:
                raise NotFoundError("Default shift not found.")
            settings = self._settings.get(conn)
            code = self._punches.allocate_batch_code(conn, IMPORT_CODE_PREFIX)
            batch_id = self._punches.create_batch(
                conn,
                batch_code=code,
                file_name=preview.file_name,
                file_type=preview.file_type,
                total_rows=preview.total_rows,
                valid_punches=len(preview.valid_punches),
                duplicate_punches=preview.duplicate_count,
                missing_punch_days=preview.missing_punch_days,
                error_count=err_count,
                errors_json=json.dumps(
                    [
                        {"row": i.row_number, "emp_code": i.emp_code, "type": i.issue_type, "msg": i.message}
                        for i in preview.issues[:500]
                    ],
                    ensure_ascii=False,
                ),
                imported_by=actor.user.id,
                now=now,
            )

            for emp_id, emp_code, dt_str, dev_id in preview.valid_punches:
                p_date, p_time = dt_str.split(" ", 1)
                self._punches.insert_punch(
                    conn,
                    import_batch_id=batch_id,
                    employee_id=emp_id,
                    emp_code=emp_code,
                    punch_datetime=dt_str,
                    punch_date=p_date,
                    punch_time=p_time[:5],
                    device_id=dev_id,
                    source=preview.file_type,
                    is_duplicate=False,
                    now=now,
                )

            for summary in preview.daily_summaries:
                emp_id = int(summary["employee_id"])
                att_date = str(summary["date"])
                shift_id = summary.get("shift_id") or default_shift.id
                shift = self._shifts.get_by_id(conn, shift_id) or default_shift
                is_hol = self._holidays.is_holiday(conn, att_date) is not None
                is_wo = date.fromisoformat(att_date).strftime("%A") in settings.weekly_off_days
                grace = shift.grace_period_minutes if shift.grace_period_minutes > 0 else settings.grace_period_minutes

                calc = calculate_attendance(
                    attendance_date_str=att_date,
                    shift_start_str=shift.start_time,
                    shift_end_str=shift.end_time,
                    shift_break_minutes=shift.break_minutes,
                    shift_expected_net_minutes=shift.total_working_minutes,
                    shift_grace_minutes=grace,
                    is_overnight=shift.is_overnight,
                    in_time_str=str(summary["in_time"]),
                    out_time_str=str(summary["out_time"]),
                    settings_full_day_minutes=settings.full_day_minutes,
                    settings_half_day_minutes=settings.half_day_minutes,
                    is_holiday=is_hol,
                    is_weekly_off=is_wo,
                )
                existing = self._attendance.find_existing(conn, emp_id, att_date, shift.id)
                calc_kw = {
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
                }
                if existing:
                    self._attendance.update(
                        conn,
                        existing.id,
                        remarks=f"Updated from import {code}",
                        now=now,
                        **calc_kw,
                    )
                    self._attendance.add_history(
                        conn,
                        attendance_id=existing.id,
                        event_type="IMPORT_UPDATE",
                        summary=f"Updated via biometric import {code}",
                        changes={"in_time": calc.in_time, "out_time": calc.out_time, "status": calc.suggested_status},
                        actor_user_id=actor.user.id,
                        actor_username=actor.user.username,
                        now=now,
                    )
                    updated_att += 1
                else:
                    att_id = self._attendance.create(
                        conn,
                        employee_id=emp_id,
                        attendance_date=att_date,
                        shift_id=shift.id,
                        source="IMPORT",
                        remarks=f"Imported via {code}",
                        created_by=actor.user.id,
                        now=now,
                        **calc_kw,
                    )
                    self._attendance.add_history(
                        conn,
                        attendance_id=att_id,
                        event_type="IMPORTED",
                        summary=f"Created via biometric import {code}",
                        changes={"in_time": calc.in_time, "out_time": calc.out_time, "status": calc.suggested_status},
                        actor_user_id=actor.user.id,
                        actor_username=actor.user.username,
                        now=now,
                    )
                    created_att += 1

            self._audit.log(
                conn,
                action="BIOMETRIC_IMPORT_COMMITTED",
                actor_user_id=actor.user.id,
                actor_username=actor.user.username,
                entity_type="import_batch",
                entity_id=code,
                details={
                    "file_name": preview.file_name,
                    "valid_punches": len(preview.valid_punches),
                    "duplicates": preview.duplicate_count,
                    "missing_punch_days": preview.missing_punch_days,
                    "attendance_created": created_att,
                    "attendance_updated": updated_att,
                },
            )
            batches = self._punches.list_batches(conn)
            return batches[0], created_att, updated_att

    def list_batches(self, session: SessionContext | None) -> list[ImportBatch]:
        require_permission(session, Permission.ATTENDANCE_VIEW)
        with self._db.connection() as conn:
            return self._punches.list_batches(conn)
