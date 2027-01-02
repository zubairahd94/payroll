"""Phase 4 Attendance, Overtime & Leave Reporting service (12 reports, Excel, PDF, Print)."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime
import html
from pathlib import Path
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Table, TableStyle

from payroll_pro.company_info import get_display_company_name
from payroll_pro.database.connection import DatabaseManager
from payroll_pro.database.repositories_phase2 import DepartmentRepository, EmployeeRepository
from payroll_pro.database.repositories_phase4 import (
    AttendanceRepository,
    LeaveRepository,
    OvertimeRepository,
)
from payroll_pro.exceptions import ValidationError
from payroll_pro.models import SessionContext, TabularReportData
from payroll_pro.money import format_inr, paise_to_rupees_float
from payroll_pro.security.permissions import Permission, require_permission
from payroll_pro.services.attendance_engine import format_minutes_hhmm
from payroll_pro.services.audit_service import AuditService


class Phase4ReportKey:
    DAILY_ATTENDANCE = "daily_attendance"
    MONTHLY_ATTENDANCE = "monthly_attendance"
    EMPLOYEE_REGISTER = "employee_register"
    DEPT_ATTENDANCE = "department_attendance"
    PRESENT_ABSENT = "present_absent"
    LATE_ARRIVAL = "late_arrival"
    EARLY_DEPARTURE = "early_departure"
    MISSING_PUNCH = "missing_punch"
    OVERTIME_REPORT = "overtime_report"
    HOLIDAY_ATTENDANCE = "holiday_attendance"
    WEEKLY_OFF_ATTENDANCE = "weekly_off_attendance"
    LEAVE_REGISTER = "leave_register"


PHASE4_REPORT_DEFINITIONS: tuple[tuple[str, str, str], ...] = (
    (Phase4ReportKey.DAILY_ATTENDANCE, "Daily Attendance Report", "Attendance"),
    (Phase4ReportKey.MONTHLY_ATTENDANCE, "Monthly Attendance Report", "Attendance"),
    (Phase4ReportKey.EMPLOYEE_REGISTER, "Employee Attendance Register", "Attendance"),
    (Phase4ReportKey.DEPT_ATTENDANCE, "Department-wise Attendance", "Attendance"),
    (Phase4ReportKey.PRESENT_ABSENT, "Present / Absent Report", "Attendance"),
    (Phase4ReportKey.LATE_ARRIVAL, "Late Arrival Report", "Exceptions"),
    (Phase4ReportKey.EARLY_DEPARTURE, "Early Departure Report", "Exceptions"),
    (Phase4ReportKey.MISSING_PUNCH, "Missing Punch Report", "Exceptions"),
    (Phase4ReportKey.OVERTIME_REPORT, "Overtime Report", "Overtime"),
    (Phase4ReportKey.HOLIDAY_ATTENDANCE, "Holiday Attendance Report", "Special Days"),
    (Phase4ReportKey.WEEKLY_OFF_ATTENDANCE, "Weekly Off Attendance Report", "Special Days"),
    (Phase4ReportKey.LEAVE_REGISTER, "Leave Register", "Leaves"),
)


class Phase4ReportService:
    """Builds and exports all 12 Phase 4 Attendance, Overtime & Leave reports."""

    def __init__(
        self,
        db: DatabaseManager,
        audit_service: AuditService,
        department_repo: DepartmentRepository | None = None,
        employee_repo: EmployeeRepository | None = None,
        attendance_repo: AttendanceRepository | None = None,
        overtime_repo: OvertimeRepository | None = None,
        leave_repo: LeaveRepository | None = None,
    ) -> None:
        self._db = db
        self._audit = audit_service
        self._departments = department_repo or DepartmentRepository()
        self._employees = employee_repo or EmployeeRepository()
        self._attendance = attendance_repo or AttendanceRepository()
        self._overtime = overtime_repo or OvertimeRepository()
        self._leaves = leave_repo or LeaveRepository()

    def build_report(
        self,
        session: SessionContext | None,
        report_key: str,
        *,
        date_from: str = "",
        date_to: str = "",
        department_id: int | None = None,
        employee_id: int | None = None,
    ) -> TabularReportData:
        require_permission(session, Permission.ATTENDANCE_VIEW)
        meta = {k: (title, grp) for k, title, grp in PHASE4_REPORT_DEFINITIONS}
        if report_key not in meta:
            raise ValidationError(f"Unknown report type: '{report_key}'.")

        title, grp = meta[report_key]
        generated_at = datetime.now().strftime("%d %b %Y, %I:%M %p")
        filters: list[str] = []
        if date_from or date_to:
            filters.append(f"Dates: {date_from or 'Start'} to {date_to or 'End'}")

        with self._db.connection() as conn:
            if department_id is not None:
                d = self._departments.get_by_id(conn, department_id)
                if d:
                    filters.append(f"Department: {d.name}")
            if employee_id is not None:
                e = self._employees.get_by_id(conn, employee_id)
                if e:
                    filters.append(f"Employee: {e.emp_code} ({e.full_name})")
            filter_summary = " | ".join(filters) if filters else "All records"

            if report_key in (Phase4ReportKey.DAILY_ATTENDANCE, Phase4ReportKey.EMPLOYEE_REGISTER):
                recs, _ = self._attendance.query(
                    conn,
                    date_from=date_from,
                    date_to=date_to,
                    department_id=department_id,
                    employee_id=employee_id,
                    limit=5000,
                )
                headers = [
                    "Date", "Emp ID", "Employee", "Department", "Shift",
                    "In", "Out", "Net Hrs", "Late", "Early", "Status", "Approval",
                ]
                rows = [
                    [
                        r.attendance_date, r.emp_code, r.employee_name, r.department_name,
                        r.shift_code, r.in_time or "—", r.out_time or "—",
                        format_minutes_hhmm(r.net_minutes),
                        format_minutes_hhmm(r.late_minutes),
                        format_minutes_hhmm(r.early_departure_minutes),
                        r.status, r.approval_status,
                    ]
                    for r in recs
                ]
                return TabularReportData(
                    report_key=report_key, title=title, subtitle=grp,
                    generated_at=generated_at, filter_summary=filter_summary,
                    headers=headers, rows=rows, numeric_cols=frozenset({7, 8, 9}),
                    summary_pairs=[
                        ("Records", str(len(recs))),
                        ("Present/WFH/Half", str(sum(1 for r in recs if r.status in ("Present", "Work From Home", "Half Day")))),
                        ("Absent", str(sum(1 for r in recs if r.status == "Absent"))),
                    ],
                )

            if report_key == Phase4ReportKey.MONTHLY_ATTENDANCE:
                recs, _ = self._attendance.query(
                    conn, date_from=date_from, date_to=date_to,
                    department_id=department_id, employee_id=employee_id, limit=10000,
                )
                agg: dict[tuple[str, str, str], dict[str, int]] = defaultdict(
                    lambda: {"P": 0, "A": 0, "HD": 0, "WO": 0, "H": 0, "L": 0, "WFH": 0, "net": 0, "extra": 0}
                )
                for r in recs:
                    bucket = agg[(r.emp_code, r.employee_name, r.department_name)]
                    code_map = {
                        "Present": "P", "Absent": "A", "Half Day": "HD",
                        "Weekly Off": "WO", "Holiday": "H", "Leave": "L", "Work From Home": "WFH",
                    }
                    bucket[code_map.get(r.status, "P")] += 1
                    bucket["net"] += r.net_minutes
                    bucket["extra"] += r.extra_minutes
                headers = ["Emp ID", "Employee", "Department", "P", "A", "HD", "WO", "H", "L", "WFH", "Net Hrs", "Extra Hrs"]
                rows = []
                ex_rows: list[list[Any]] = []
                for (code, name, dept), b in sorted(agg.items()):
                    net_s = format_minutes_hhmm(b["net"])
                    ext_s = format_minutes_hhmm(b["extra"])
                    rows.append([
                        code, name, dept,
                        str(b["P"]), str(b["A"]), str(b["HD"]), str(b["WO"]), str(b["H"]), str(b["L"]), str(b["WFH"]),
                        net_s, ext_s,
                    ])
                    ex_rows.append([code, name, dept, b["P"], b["A"], b["HD"], b["WO"], b["H"], b["L"], b["WFH"], net_s, ext_s])
                return TabularReportData(
                    report_key=report_key, title=title, subtitle=grp,
                    generated_at=generated_at, filter_summary=filter_summary,
                    headers=headers, rows=rows, numeric_cols=frozenset({3, 4, 5, 6, 7, 8, 9, 10, 11}),
                    summary_pairs=[("Employees", str(len(rows))), ("Attendance Rows", str(len(recs)))],
                    excel_rows=ex_rows,
                )

            if report_key == Phase4ReportKey.DEPT_ATTENDANCE:
                recs, _ = self._attendance.query(
                    conn, date_from=date_from, date_to=date_to,
                    department_id=department_id, employee_id=employee_id, limit=10000,
                )
                d_agg: dict[str, dict[str, int]] = defaultdict(
                    lambda: {"total": 0, "P": 0, "A": 0, "L": 0, "WO": 0, "H": 0, "late": 0, "net": 0}
                )
                for r in recs:
                    b = d_agg[r.department_name]
                    b["total"] += 1
                    if r.status in ("Present", "Work From Home", "Half Day"):
                        b["P"] += 1
                    elif r.status == "Absent":
                        b["A"] += 1
                    elif r.status == "Leave":
                        b["L"] += 1
                    elif r.status == "Weekly Off":
                        b["WO"] += 1
                    elif r.status == "Holiday":
                        b["H"] += 1
                    if r.late_minutes > 0:
                        b["late"] += 1
                    b["net"] += r.net_minutes
                headers = ["Department", "Total Entries", "Present/WFH/Half", "Absent", "Leave", "WO", "Holiday", "Late Count", "Net Hrs"]
                rows = []
                ex_rows = []
                for dept, b in sorted(d_agg.items()):
                    net_s = format_minutes_hhmm(b["net"])
                    rows.append([dept, str(b["total"]), str(b["P"]), str(b["A"]), str(b["L"]), str(b["WO"]), str(b["H"]), str(b["late"]), net_s])
                    ex_rows.append([dept, b["total"], b["P"], b["A"], b["L"], b["WO"], b["H"], b["late"], net_s])
                return TabularReportData(
                    report_key=report_key, title=title, subtitle=grp,
                    generated_at=generated_at, filter_summary=filter_summary,
                    headers=headers, rows=rows, numeric_cols=frozenset({1, 2, 3, 4, 5, 6, 7, 8}),
                    summary_pairs=[("Departments", str(len(rows))), ("Total Entries", str(len(recs)))],
                    excel_rows=ex_rows,
                )

            if report_key == Phase4ReportKey.PRESENT_ABSENT:
                recs, _ = self._attendance.query(
                    conn, date_from=date_from, date_to=date_to,
                    department_id=department_id, employee_id=employee_id, limit=10000,
                )
                pa = [r for r in recs if r.status in ("Present", "Absent", "Half Day", "Work From Home")]
                headers = ["Date", "Emp ID", "Employee", "Department", "Status", "In", "Out", "Net Hrs"]
                rows = [
                    [r.attendance_date, r.emp_code, r.employee_name, r.department_name, r.status, r.in_time or "—", r.out_time or "—", format_minutes_hhmm(r.net_minutes)]
                    for r in pa
                ]
                return TabularReportData(
                    report_key=report_key, title=title, subtitle=grp,
                    generated_at=generated_at, filter_summary=filter_summary,
                    headers=headers, rows=rows, numeric_cols=frozenset({7}),
                    summary_pairs=[
                        ("Present/WFH/Half", str(sum(1 for r in pa if r.status != "Absent"))),
                        ("Absent", str(sum(1 for r in pa if r.status == "Absent"))),
                    ],
                )

            if report_key == Phase4ReportKey.LATE_ARRIVAL:
                recs, _ = self._attendance.query(
                    conn, date_from=date_from, date_to=date_to,
                    department_id=department_id, employee_id=employee_id, late_only=True, limit=5000,
                )
                headers = ["Date", "Emp ID", "Employee", "Department", "Shift", "In Time", "Late (HH:MM)", "Status"]
                rows = [
                    [r.attendance_date, r.emp_code, r.employee_name, r.department_name, r.shift_code, r.in_time, format_minutes_hhmm(r.late_minutes), r.status]
                    for r in recs
                ]
                return TabularReportData(
                    report_key=report_key, title=title, subtitle=grp,
                    generated_at=generated_at, filter_summary=filter_summary,
                    headers=headers, rows=rows, numeric_cols=frozenset({6}),
                    summary_pairs=[("Late Instances", str(len(recs))), ("Total Late Hrs", format_minutes_hhmm(sum(r.late_minutes for r in recs)))],
                )

            if report_key == Phase4ReportKey.EARLY_DEPARTURE:
                recs, _ = self._attendance.query(
                    conn, date_from=date_from, date_to=date_to,
                    department_id=department_id, employee_id=employee_id, early_only=True, limit=5000,
                )
                headers = ["Date", "Emp ID", "Employee", "Department", "Shift", "Out Time", "Early (HH:MM)", "Status"]
                rows = [
                    [r.attendance_date, r.emp_code, r.employee_name, r.department_name, r.shift_code, r.out_time, format_minutes_hhmm(r.early_departure_minutes), r.status]
                    for r in recs
                ]
                return TabularReportData(
                    report_key=report_key, title=title, subtitle=grp,
                    generated_at=generated_at, filter_summary=filter_summary,
                    headers=headers, rows=rows, numeric_cols=frozenset({6}),
                    summary_pairs=[("Early Departures", str(len(recs))), ("Total Early Hrs", format_minutes_hhmm(sum(r.early_departure_minutes for r in recs)))],
                )

            if report_key == Phase4ReportKey.MISSING_PUNCH:
                recs, _ = self._attendance.query(
                    conn, date_from=date_from, date_to=date_to,
                    department_id=department_id, employee_id=employee_id, missing_punch_only=True, limit=5000,
                )
                headers = ["Date", "Emp ID", "Employee", "Department", "Shift", "In Time", "Out Time", "Source", "Remarks"]
                rows = [
                    [r.attendance_date, r.emp_code, r.employee_name, r.department_name, r.shift_code, r.in_time or "MISSING", r.out_time or "MISSING", r.source, r.remarks]
                    for r in recs
                ]
                return TabularReportData(
                    report_key=report_key, title=title, subtitle=grp,
                    generated_at=generated_at, filter_summary=filter_summary,
                    headers=headers, rows=rows, numeric_cols=frozenset(),
                    summary_pairs=[("Missing Punch Cases", str(len(recs)))],
                )

            if report_key == Phase4ReportKey.OVERTIME_REPORT:
                ots = self._overtime.list_records(
                    conn, date_from=date_from, date_to=date_to,
                    department_id=department_id, employee_id=employee_id,
                )
                headers = ["OT Code", "Date", "Emp ID", "Employee", "Department", "Type", "OT Hrs", "Rate (₹/hr)", "Amount (₹)", "Status"]
                rows = []
                ex_rows = []
                for o in ots:
                    hrs = format_minutes_hhmm(o.ot_minutes)
                    rows.append([
                        o.ot_code, o.ot_date, o.emp_code, o.employee_name, o.department_name,
                        o.ot_type, hrs, format_inr(o.rate_paise_per_hr), format_inr(o.amount_paise), o.status,
                    ])
                    ex_rows.append([
                        o.ot_code, o.ot_date, o.emp_code, o.employee_name, o.department_name,
                        o.ot_type, hrs, paise_to_rupees_float(o.rate_paise_per_hr), paise_to_rupees_float(o.amount_paise), o.status,
                    ])
                approved_amt = sum(o.amount_paise for o in ots if o.status in ("Approved", "Paid"))
                return TabularReportData(
                    report_key=report_key, title=title, subtitle=grp,
                    generated_at=generated_at, filter_summary=filter_summary,
                    headers=headers, rows=rows, numeric_cols=frozenset({6, 7, 8}),
                    summary_pairs=[
                        ("OT Entries", str(len(ots))),
                        ("Total OT Hrs", format_minutes_hhmm(sum(o.ot_minutes for o in ots))),
                        ("Approved/Paid Amount", format_inr(approved_amt)),
                    ],
                    excel_rows=ex_rows,
                )

            if report_key in (Phase4ReportKey.HOLIDAY_ATTENDANCE, Phase4ReportKey.WEEKLY_OFF_ATTENDANCE):
                recs, _ = self._attendance.query(
                    conn,
                    date_from=date_from,
                    date_to=date_to,
                    department_id=department_id,
                    employee_id=employee_id,
                    holiday_only=(report_key == Phase4ReportKey.HOLIDAY_ATTENDANCE),
                    weekly_off_only=(report_key == Phase4ReportKey.WEEKLY_OFF_ATTENDANCE),
                    limit=5000,
                )
                headers = ["Date", "Emp ID", "Employee", "Department", "Shift", "In", "Out", "Net Hrs", "Status"]
                rows = [
                    [r.attendance_date, r.emp_code, r.employee_name, r.department_name, r.shift_code, r.in_time or "—", r.out_time or "—", format_minutes_hhmm(r.net_minutes), r.status]
                    for r in recs
                ]
                return TabularReportData(
                    report_key=report_key, title=title, subtitle=grp,
                    generated_at=generated_at, filter_summary=filter_summary,
                    headers=headers, rows=rows, numeric_cols=frozenset({7}),
                    summary_pairs=[("Entries", str(len(recs))), ("Worked (with Punches)", str(sum(1 for r in recs if r.net_minutes > 0)))],
                )

            # LEAVE_REGISTER
            leaves = self._leaves.list_records(
                conn, date_from=date_from, date_to=date_to,
                department_id=department_id, employee_id=employee_id,
            )
            headers = ["Leave Code", "Date", "Emp ID", "Employee", "Department", "Leave Type", "Days", "Reason", "Status", "Approved By"]
            rows = [
                [
                    lv.leave_code, lv.leave_date, lv.emp_code, lv.employee_name, lv.department_name,
                    lv.leave_type, lv.num_days, lv.reason, lv.approval_status, lv.approved_by_name or "—",
                ]
                for lv in leaves
            ]
            return TabularReportData(
                report_key=report_key, title=title, subtitle=grp,
                generated_at=generated_at, filter_summary=filter_summary,
                headers=headers, rows=rows, numeric_cols=frozenset({6}),
                summary_pairs=[
                    ("Leave Entries", str(len(leaves))),
                    ("Approved", str(sum(1 for lv in leaves if lv.approval_status == "Approved"))),
                    ("Pending", str(sum(1 for lv in leaves if lv.approval_status == "Pending"))),
                ],
            )

    def export_excel(
        self,
        session: SessionContext | None,
        report: TabularReportData,
        output_path: Path | str,
    ) -> Path:
        actor = require_permission(session, Permission.REPORTS_EXPORT)
        dest = Path(output_path)
        if dest.suffix.lower() != ".xlsx":
            dest = dest.with_suffix(".xlsx")
        dest.parent.mkdir(parents=True, exist_ok=True)

        wb = Workbook()
        ws = wb.active
        ws.title = report.title[:31]
        col_count = max(1, len(report.headers))

        ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=col_count)
        ws.cell(1, 1, f"{get_display_company_name(self._db)} — {report.title}").font = Font(bold=True, size=14, color="FFFFFF")
        ws.cell(1, 1).fill = PatternFill("solid", fgColor="0F172A")
        ws.cell(1, 1).alignment = Alignment(horizontal="left", vertical="center")
        ws.row_dimensions[1].height = 28

        summary_txt = "  |  ".join(f"{k}: {v}" for k, v in report.summary_pairs)
        ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=col_count)
        ws.cell(2, 1, f"Generated: {report.generated_at}  |  Filter: {report.filter_summary}  |  {summary_txt}").font = Font(size=9, color="475569")
        ws.cell(2, 1).fill = PatternFill("solid", fgColor="F1F5F9")
        ws.row_dimensions[2].height = 20

        thin = Side(style="thin", color="CBD5E1")
        border = Border(left=thin, right=thin, top=thin, bottom=thin)
        for idx, h in enumerate(report.headers, start=1):
            cell = ws.cell(4, idx, h)
            cell.font = Font(bold=True, size=10, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="1E293B")
            cell.border = border
            cell.alignment = Alignment(horizontal="right" if (idx - 1) in report.numeric_cols else "left")

        matrix = report.excel_rows if report.excel_rows else report.rows
        for r_i, row_vals in enumerate(matrix, start=5):
            fill = PatternFill("solid", fgColor="F8FAFC") if r_i % 2 == 0 else None
            for c_i, val in enumerate(row_vals, start=1):
                cell = ws.cell(r_i, c_i, val)
                cell.border = border
                if fill:
                    cell.fill = fill
                if (c_i - 1) in report.numeric_cols:
                    cell.alignment = Alignment(horizontal="right")
                    if isinstance(val, float):
                        cell.number_format = "#,##0.00"

        for idx, h in enumerate(report.headers, start=1):
            ws.column_dimensions[get_column_letter(idx)].width = max(12, min(32, len(h) + 6))
        ws.freeze_panes = "A5"
        wb.save(str(dest))

        self._audit.log_standalone(
            action="REPORT_EXPORTED_EXCEL",
            actor_user_id=actor.user.id,
            actor_username=actor.user.username,
            entity_type="report",
            entity_id=report.report_key,
            details={"file_path": str(dest.resolve()), "row_count": len(report.rows)},
        )
        return dest

    def export_pdf(
        self,
        session: SessionContext | None,
        report: TabularReportData,
        output_path: Path | str,
    ) -> Path:
        actor = require_permission(session, Permission.REPORTS_EXPORT)
        dest = Path(output_path)
        if dest.suffix.lower() != ".pdf":
            dest = dest.with_suffix(".pdf")
        dest.parent.mkdir(parents=True, exist_ok=True)

        doc = SimpleDocTemplate(
            str(dest),
            pagesize=landscape(A4),
            leftMargin=10 * mm,
            rightMargin=10 * mm,
            topMargin=13 * mm,
            bottomMargin=13 * mm,
            title=f"{get_display_company_name(self._db)} - {report.title}",
        )
        styles = getSampleStyleSheet()
        title_style = ParagraphStyle("P4Title", parent=styles["Heading1"], fontName="Helvetica-Bold", fontSize=14, textColor=colors.HexColor("#0F172A"), spaceAfter=2)
        meta_style = ParagraphStyle("P4Meta", parent=styles["Normal"], fontName="Helvetica", fontSize=8, textColor=colors.HexColor("#475569"), spaceAfter=8)
        hdr_style = ParagraphStyle("P4Hdr", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=6.8, leading=8.5, textColor=colors.white)
        cell_style = ParagraphStyle("P4Cell", parent=styles["Normal"], fontName="Helvetica", fontSize=6.8, leading=8.5, textColor=colors.HexColor("#0F172A"))
        num_style = ParagraphStyle("P4Num", parent=cell_style, alignment=2)

        summary_txt = " &nbsp;|&nbsp; ".join(
            f"<b>{html.escape(k)}:</b> {html.escape(v)}" for k, v in report.summary_pairs
        )
        story = [
            Paragraph(f"{html.escape(get_display_company_name(self._db))} — {html.escape(report.title)}", title_style),
            Paragraph(
                f"Generated: {html.escape(report.generated_at)} &nbsp;|&nbsp; "
                f"Filter: {html.escape(report.filter_summary)} &nbsp;|&nbsp; {summary_txt}",
                meta_style,
            ),
        ]

        data = [[Paragraph(html.escape(h), hdr_style) for h in report.headers]]
        if report.rows:
            for r in report.rows:
                data.append([
                    Paragraph(html.escape(val), num_style if idx in report.numeric_cols else cell_style)
                    for idx, val in enumerate(r)
                ])
        else:
            data.append(
                [Paragraph("No matching records found.", cell_style)]
                + [Paragraph("", cell_style) for _ in range(len(report.headers) - 1)]
            )

        printable_w = landscape(A4)[0] - 20 * mm
        col_w = printable_w / max(1, len(report.headers))
        table = Table(data, colWidths=[col_w] * len(report.headers), repeatRows=1)
        table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F172A")),
                    ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#CBD5E1")),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 2.5),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 2.5),
                    ("TOPPADDING", (0, 0), (-1, -1), 2.5),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
                ]
            )
        )
        if not report.rows:
            table.setStyle(TableStyle([("SPAN", (0, 1), (-1, 1))]))
        story.append(table)

        def _footer(canvas, doc_obj) -> None:
            canvas.saveState()
            canvas.setFont("Helvetica", 7.5)
            canvas.setFillColor(colors.HexColor("#64748B"))
            canvas.drawString(10 * mm, 7 * mm, f"{get_display_company_name(self._db)} — Payroll Pro (Confidential)")
            canvas.drawRightString(landscape(A4)[0] - 10 * mm, 7 * mm, f"Page {doc_obj.page}")
            canvas.restoreState()

        doc.build(story, onFirstPage=_footer, onLaterPages=_footer)
        self._audit.log_standalone(
            action="REPORT_EXPORTED_PDF",
            actor_user_id=actor.user.id,
            actor_username=actor.user.username,
            entity_type="report",
            entity_id=report.report_key,
            details={"file_path": str(dest.resolve()), "row_count": len(report.rows)},
        )
        return dest

    def render_printable_html(
        self,
        session: SessionContext | None,
        report: TabularReportData,
    ) -> str:
        require_permission(session, Permission.ATTENDANCE_VIEW)
        headers_html = "".join(
            f"<th style='text-align:{'right' if i in report.numeric_cols else 'left'}'>{html.escape(h)}</th>"
            for i, h in enumerate(report.headers)
        )
        if report.rows:
            rows_html = []
            for r_i, r in enumerate(report.rows):
                bg = "#f8fafc" if r_i % 2 else "#ffffff"
                tds = "".join(
                    f"<td style='text-align:{'right' if i in report.numeric_cols else 'left'}'>{html.escape(v)}</td>"
                    for i, v in enumerate(r)
                )
                rows_html.append(f"<tr style='background:{bg}'>{tds}</tr>")
            body_html = "".join(rows_html)
        else:
            body_html = (
                f"<tr><td colspan='{len(report.headers)}' style='text-align:center;padding:12px;'>"
                "No matching records found.</td></tr>"
            )
        summary_html = " | ".join(
            f"<b>{html.escape(k)}:</b> {html.escape(v)}" for k, v in report.summary_pairs
        )
        return f"""
        <html><head><style>
            body {{ font-family: Arial, sans-serif; color: #0f172a; font-size: 8.5pt; }}
            h1 {{ font-size: 14pt; margin: 0 0 4px 0; }}
            .meta {{ font-size: 8pt; color: #475569; margin-bottom: 10px; }}
            table {{ width: 100%; border-collapse: collapse; margin-top: 8px; }}
            th {{ background: #0f172a; color: #fff; padding: 5px; font-size: 7.2pt; border: 1px solid #cbd5e1; }}
            td {{ padding: 4px 5px; font-size: 7.2pt; border: 1px solid #cbd5e1; }}
        </style></head><body>
            <h1>{html.escape(get_display_company_name(self._db))} — {html.escape(report.title)}</h1>
            <div class="meta">Generated: {html.escape(report.generated_at)} | Filter: {html.escape(report.filter_summary)} | {summary_html}</div>
            <table><thead><tr>{headers_html}</tr></thead><tbody>{body_html}</tbody></table>
        </body></html>
        """
