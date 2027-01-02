"""Phase 5 Payroll Reporting service (11 reports, Excel, PDF, and Print HTML)."""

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
from payroll_pro.database.repositories_phase5 import PayrollRepository
from payroll_pro.exceptions import ValidationError
from payroll_pro.models import SessionContext, TabularReportData
from payroll_pro.money import format_inr, paise_to_rupees_float
from payroll_pro.security.permissions import Permission, require_permission
from payroll_pro.services.attendance_engine import format_minutes_hhmm
from payroll_pro.services.audit_service import AuditService


class Phase5ReportKey:
    PAYROLL_REGISTER = "monthly_payroll_register"
    EMPLOYEE_STATEMENT = "employee_salary_statement"
    DEPT_SUMMARY = "department_payroll_summary"
    GROSS_SALARY = "gross_salary_report"
    NET_SALARY = "net_salary_report"
    DEDUCTION_REPORT = "deduction_report"
    OT_PAYMENT = "overtime_payment_report"
    LOP_REPORT = "lop_report"
    ADVANCE_RECOVERY = "advance_recovery_report"
    EMPLOYER_CONTRIB = "employer_contribution_report"
    PAYROLL_STATUS = "payroll_status_report"


PHASE5_REPORT_DEFINITIONS: tuple[tuple[str, str, str], ...] = (
    (Phase5ReportKey.PAYROLL_REGISTER, "Monthly Payroll Register", "Payroll"),
    (Phase5ReportKey.EMPLOYEE_STATEMENT, "Employee Salary Statement", "Payroll"),
    (Phase5ReportKey.DEPT_SUMMARY, "Department-wise Payroll Summary", "Payroll"),
    (Phase5ReportKey.GROSS_SALARY, "Gross Salary Report", "Earnings"),
    (Phase5ReportKey.NET_SALARY, "Net Salary Report", "Earnings"),
    (Phase5ReportKey.DEDUCTION_REPORT, "Deduction Report", "Deductions"),
    (Phase5ReportKey.OT_PAYMENT, "Overtime Payment Report", "Earnings"),
    (Phase5ReportKey.LOP_REPORT, "LOP Report", "Deductions"),
    (Phase5ReportKey.ADVANCE_RECOVERY, "Advance Recovery Report", "Deductions"),
    (Phase5ReportKey.EMPLOYER_CONTRIB, "Employer Contribution Report", "Statutory"),
    (Phase5ReportKey.PAYROLL_STATUS, "Payroll Status Report", "Workflow"),
)


class Phase5ReportService:
    """Builds and exports all 11 Phase 5 Monthly Payroll reports."""

    def __init__(
        self,
        db: DatabaseManager,
        audit_service: AuditService,
    ) -> None:
        self._db = db
        self._audit = audit_service
        self._payroll = PayrollRepository()
        self._depts = DepartmentRepository()
        self._emps = EmployeeRepository()

    def build_report(
        self,
        session: SessionContext | None,
        report_key: str,
        *,
        year: int | None = None,
        month: int | None = None,
        department_id: int | None = None,
        employee_id: int | None = None,
    ) -> TabularReportData:
        require_permission(session, Permission.PAYROLL_VIEW)
        meta = {k: (title, grp) for k, title, grp in PHASE5_REPORT_DEFINITIONS}
        if report_key not in meta:
            raise ValidationError(f"Unknown report type: '{report_key}'.")

        title, grp = meta[report_key]
        generated_at = datetime.now().strftime("%d %b %Y, %I:%M %p")
        filters: list[str] = []
        if year is not None and month is not None:
            filters.append(f"Period: {year}-{month:02d}")
        elif year is not None:
            filters.append(f"Year: {year}")

        with self._db.connection() as conn:
            if department_id is not None:
                d = self._depts.get_by_id(conn, department_id)
                if d:
                    filters.append(f"Department: {d.name}")
            if employee_id is not None:
                e = self._emps.get_by_id(conn, employee_id)
                if e:
                    filters.append(f"Employee: {e.emp_code} ({e.full_name})")
            filter_summary = " | ".join(filters) if filters else "All periods"

            if report_key == Phase5ReportKey.PAYROLL_STATUS:
                runs = self._payroll.list_runs(conn, year=year, month=month)
                headers = ["Run Code", "Period", "Scope", "Status", "Employees", "Gross", "Deductions", "Net", "Errors", "Warnings", "Paid Ref"]
                rows = []
                ex_rows: list[list[Any]] = []
                for r in runs:
                    rows.append([
                        r.run_code, f"{r.period_year}-{r.period_month:02d}", r.department_name, r.status,
                        str(r.employee_count), format_inr(r.total_gross_paise),
                        format_inr(r.total_deductions_paise), format_inr(r.total_net_paise),
                        str(r.error_count), str(r.warning_count), r.payment_reference or "—",
                    ])
                    ex_rows.append([
                        r.run_code, f"{r.period_year}-{r.period_month:02d}", r.department_name, r.status,
                        r.employee_count, paise_to_rupees_float(r.total_gross_paise),
                        paise_to_rupees_float(r.total_deductions_paise), paise_to_rupees_float(r.total_net_paise),
                        r.error_count, r.warning_count, r.payment_reference or "",
                    ])
                return TabularReportData(
                    report_key=report_key, title=title, subtitle=grp,
                    generated_at=generated_at, filter_summary=filter_summary,
                    headers=headers, rows=rows, numeric_cols=frozenset({4, 5, 6, 7, 8, 9}),
                    summary_pairs=[
                        ("Runs", str(len(runs))),
                        ("Total Net", format_inr(sum(r.total_net_paise for r in runs))),
                    ],
                    excel_rows=ex_rows,
                )

            recs = self._payroll.list_records(
                conn, year=year, month=month, department_id=department_id, employee_id=employee_id
            )

            if report_key == Phase5ReportKey.PAYROLL_REGISTER:
                headers = [
                    "Emp ID", "Name", "Department", "Designation", "Basic", "HRA", "Other Earn",
                    "OT", "Gross", "PF", "ESI", "PT", "LOP Ded", "Adv Rec", "Other Ded",
                    "Total Ded", "Net Salary", "Status",
                ]
                rows, ex_rows = [], []
                for p in recs:
                    other_e = p.conveyance_paise + p.other_allowance_paise + p.special_allowance_paise + p.other_earnings_paise
                    rows.append([
                        p.emp_code, p.employee_name, p.department_name, p.designation,
                        format_inr(p.basic_paise), format_inr(p.hra_paise), format_inr(other_e),
                        format_inr(p.overtime_paise), format_inr(p.gross_earnings_paise),
                        format_inr(p.employee_pf_paise), format_inr(p.employee_esi_paise), format_inr(p.employee_pt_paise),
                        format_inr(p.lop_deduction_paise), format_inr(p.advance_recovery_paise), format_inr(p.other_deductions_paise),
                        format_inr(p.total_deductions_paise), format_inr(p.net_salary_paise), p.payment_status,
                    ])
                    ex_rows.append([
                        p.emp_code, p.employee_name, p.department_name, p.designation,
                        paise_to_rupees_float(p.basic_paise), paise_to_rupees_float(p.hra_paise), paise_to_rupees_float(other_e),
                        paise_to_rupees_float(p.overtime_paise), paise_to_rupees_float(p.gross_earnings_paise),
                        paise_to_rupees_float(p.employee_pf_paise), paise_to_rupees_float(p.employee_esi_paise), paise_to_rupees_float(p.employee_pt_paise),
                        paise_to_rupees_float(p.lop_deduction_paise), paise_to_rupees_float(p.advance_recovery_paise), paise_to_rupees_float(p.other_deductions_paise),
                        paise_to_rupees_float(p.total_deductions_paise), paise_to_rupees_float(p.net_salary_paise), p.payment_status,
                    ])
                return TabularReportData(
                    report_key=report_key, title=title, subtitle=grp,
                    generated_at=generated_at, filter_summary=filter_summary,
                    headers=headers, rows=rows, numeric_cols=frozenset(range(4, 17)),
                    summary_pairs=[
                        ("Employees", str(len(recs))),
                        ("Total Gross", format_inr(sum(p.gross_earnings_paise for p in recs))),
                        ("Total Ded", format_inr(sum(p.total_deductions_paise for p in recs))),
                        ("Total Net", format_inr(sum(p.net_salary_paise for p in recs))),
                    ],
                    excel_rows=ex_rows,
                )

            if report_key == Phase5ReportKey.EMPLOYEE_STATEMENT:
                headers = ["Period", "Emp ID", "Employee", "Payable/Div", "Gross", "OT", "Deductions", "Net Salary", "Status", "Payment Date"]
                rows, ex_rows = [], []
                for p in recs:
                    rows.append([
                        f"{p.period_year}-{p.period_month:02d}", p.emp_code, p.employee_name,
                        f"{p.payable_days}/{p.divisor_days}",
                        format_inr(p.gross_earnings_paise), format_inr(p.overtime_paise),
                        format_inr(p.total_deductions_paise), format_inr(p.net_salary_paise),
                        p.payment_status, p.payment_date or "—",
                    ])
                    ex_rows.append([
                        f"{p.period_year}-{p.period_month:02d}", p.emp_code, p.employee_name,
                        f"{p.payable_days}/{p.divisor_days}",
                        paise_to_rupees_float(p.gross_earnings_paise), paise_to_rupees_float(p.overtime_paise),
                        paise_to_rupees_float(p.total_deductions_paise), paise_to_rupees_float(p.net_salary_paise),
                        p.payment_status, p.payment_date or "",
                    ])
                return TabularReportData(
                    report_key=report_key, title=title, subtitle=grp,
                    generated_at=generated_at, filter_summary=filter_summary,
                    headers=headers, rows=rows, numeric_cols=frozenset({4, 5, 6, 7}),
                    summary_pairs=[("Statements", str(len(recs))), ("Total Net", format_inr(sum(p.net_salary_paise for p in recs)))],
                    excel_rows=ex_rows,
                )

            if report_key == Phase5ReportKey.DEPT_SUMMARY:
                agg: dict[str, dict[str, int]] = defaultdict(
                    lambda: {"cnt": 0, "gross": 0, "ot": 0, "ded": 0, "net": 0, "er_pf": 0, "er_esi": 0, "er_pt": 0}
                )
                for p in recs:
                    b = agg[p.department_name]
                    b["cnt"] += 1
                    b["gross"] += p.gross_earnings_paise
                    b["ot"] += p.overtime_paise
                    b["ded"] += p.total_deductions_paise
                    b["net"] += p.net_salary_paise
                    b["er_pf"] += p.employer_pf_paise
                    b["er_esi"] += p.employer_esi_paise
                    b["er_pt"] += p.employer_pt_paise
                headers = ["Department", "Employees", "Gross", "OT", "Deductions", "Net Salary", "Er PF", "Er ESI", "Er PT"]
                rows, ex_rows = [], []
                for d_name, b in sorted(agg.items()):
                    rows.append([
                        d_name, str(b["cnt"]), format_inr(b["gross"]), format_inr(b["ot"]),
                        format_inr(b["ded"]), format_inr(b["net"]),
                        format_inr(b["er_pf"]), format_inr(b["er_esi"]), format_inr(b["er_pt"]),
                    ])
                    ex_rows.append([
                        d_name, b["cnt"], paise_to_rupees_float(b["gross"]), paise_to_rupees_float(b["ot"]),
                        paise_to_rupees_float(b["ded"]), paise_to_rupees_float(b["net"]),
                        paise_to_rupees_float(b["er_pf"]), paise_to_rupees_float(b["er_esi"]), paise_to_rupees_float(b["er_pt"]),
                    ])
                return TabularReportData(
                    report_key=report_key, title=title, subtitle=grp,
                    generated_at=generated_at, filter_summary=filter_summary,
                    headers=headers, rows=rows, numeric_cols=frozenset(range(1, 9)),
                    summary_pairs=[
                        ("Departments", str(len(rows))),
                        ("Total Net", format_inr(sum(p.net_salary_paise for p in recs))),
                    ],
                    excel_rows=ex_rows,
                )

            if report_key == Phase5ReportKey.GROSS_SALARY:
                headers = ["Emp ID", "Employee", "Department", "Basic", "HRA", "Conveyance", "Other Allow", "Special Allow", "Other Earn", "OT", "Gross Earnings"]
                rows, ex_rows = [], []
                for p in recs:
                    rows.append([
                        p.emp_code, p.employee_name, p.department_name,
                        format_inr(p.basic_paise), format_inr(p.hra_paise), format_inr(p.conveyance_paise),
                        format_inr(p.other_allowance_paise), format_inr(p.special_allowance_paise),
                        format_inr(p.other_earnings_paise), format_inr(p.overtime_paise), format_inr(p.gross_earnings_paise),
                    ])
                    ex_rows.append([
                        p.emp_code, p.employee_name, p.department_name,
                        paise_to_rupees_float(p.basic_paise), paise_to_rupees_float(p.hra_paise), paise_to_rupees_float(p.conveyance_paise),
                        paise_to_rupees_float(p.other_allowance_paise), paise_to_rupees_float(p.special_allowance_paise),
                        paise_to_rupees_float(p.other_earnings_paise), paise_to_rupees_float(p.overtime_paise), paise_to_rupees_float(p.gross_earnings_paise),
                    ])
                return TabularReportData(
                    report_key=report_key, title=title, subtitle=grp,
                    generated_at=generated_at, filter_summary=filter_summary,
                    headers=headers, rows=rows, numeric_cols=frozenset(range(3, 11)),
                    summary_pairs=[("Total Gross", format_inr(sum(p.gross_earnings_paise for p in recs)))],
                    excel_rows=ex_rows,
                )

            if report_key == Phase5ReportKey.NET_SALARY:
                headers = ["Emp ID", "Employee", "Department", "Gross", "Deductions", "Rounding", "Net Salary", "Status"]
                rows, ex_rows = [], []
                for p in recs:
                    rows.append([
                        p.emp_code, p.employee_name, p.department_name,
                        format_inr(p.gross_earnings_paise), format_inr(p.total_deductions_paise),
                        format_inr(p.rounding_diff_paise), format_inr(p.net_salary_paise), p.payment_status,
                    ])
                    ex_rows.append([
                        p.emp_code, p.employee_name, p.department_name,
                        paise_to_rupees_float(p.gross_earnings_paise), paise_to_rupees_float(p.total_deductions_paise),
                        paise_to_rupees_float(p.rounding_diff_paise), paise_to_rupees_float(p.net_salary_paise), p.payment_status,
                    ])
                return TabularReportData(
                    report_key=report_key, title=title, subtitle=grp,
                    generated_at=generated_at, filter_summary=filter_summary,
                    headers=headers, rows=rows, numeric_cols=frozenset({3, 4, 5, 6}),
                    summary_pairs=[("Total Net", format_inr(sum(p.net_salary_paise for p in recs)))],
                    excel_rows=ex_rows,
                )

            if report_key == Phase5ReportKey.DEDUCTION_REPORT:
                headers = ["Emp ID", "Employee", "Department", "Emp PF", "Emp ESI", "PT", "LOP Ded", "Adv Recovery", "Other Ded", "Total Deductions"]
                rows, ex_rows = [], []
                for p in recs:
                    rows.append([
                        p.emp_code, p.employee_name, p.department_name,
                        format_inr(p.employee_pf_paise), format_inr(p.employee_esi_paise), format_inr(p.employee_pt_paise),
                        format_inr(p.lop_deduction_paise), format_inr(p.advance_recovery_paise),
                        format_inr(p.other_deductions_paise), format_inr(p.total_deductions_paise),
                    ])
                    ex_rows.append([
                        p.emp_code, p.employee_name, p.department_name,
                        paise_to_rupees_float(p.employee_pf_paise), paise_to_rupees_float(p.employee_esi_paise), paise_to_rupees_float(p.employee_pt_paise),
                        paise_to_rupees_float(p.lop_deduction_paise), paise_to_rupees_float(p.advance_recovery_paise),
                        paise_to_rupees_float(p.other_deductions_paise), paise_to_rupees_float(p.total_deductions_paise),
                    ])
                return TabularReportData(
                    report_key=report_key, title=title, subtitle=grp,
                    generated_at=generated_at, filter_summary=filter_summary,
                    headers=headers, rows=rows, numeric_cols=frozenset(range(3, 10)),
                    summary_pairs=[("Total Deductions", format_inr(sum(p.total_deductions_paise for p in recs)))],
                    excel_rows=ex_rows,
                )

            if report_key == Phase5ReportKey.OT_PAYMENT:
                ot_recs = [p for p in recs if p.overtime_paise > 0 or p.overtime_minutes > 0]
                headers = ["Period", "Emp ID", "Employee", "Department", "OT Hrs", "OT Amount", "OT Codes", "Status"]
                rows, ex_rows = [], []
                for p in ot_recs:
                    codes = ", ".join(p.snapshot.get("overtime_codes", []))
                    rows.append([
                        f"{p.period_year}-{p.period_month:02d}", p.emp_code, p.employee_name, p.department_name,
                        format_minutes_hhmm(p.overtime_minutes), format_inr(p.overtime_paise), codes or "—", p.payment_status,
                    ])
                    ex_rows.append([
                        f"{p.period_year}-{p.period_month:02d}", p.emp_code, p.employee_name, p.department_name,
                        format_minutes_hhmm(p.overtime_minutes), paise_to_rupees_float(p.overtime_paise), codes, p.payment_status,
                    ])
                return TabularReportData(
                    report_key=report_key, title=title, subtitle=grp,
                    generated_at=generated_at, filter_summary=filter_summary,
                    headers=headers, rows=rows, numeric_cols=frozenset({4, 5}),
                    summary_pairs=[
                        ("Employees with OT", str(len(ot_recs))),
                        ("Total OT Payout", format_inr(sum(p.overtime_paise for p in ot_recs))),
                    ],
                    excel_rows=ex_rows,
                )

            if report_key == Phase5ReportKey.LOP_REPORT:
                lop_recs = [p for p in recs if p.lop_deduction_paise > 0 or p.lop_days != "0"]
                headers = ["Period", "Emp ID", "Employee", "Department", "Active Days", "Divisor", "LOP Days", "Payable Days", "LOP Deduction"]
                rows, ex_rows = [], []
                for p in lop_recs:
                    rows.append([
                        f"{p.period_year}-{p.period_month:02d}", p.emp_code, p.employee_name, p.department_name,
                        p.active_days_in_period, p.divisor_days, p.lop_days, p.payable_days, format_inr(p.lop_deduction_paise),
                    ])
                    ex_rows.append([
                        f"{p.period_year}-{p.period_month:02d}", p.emp_code, p.employee_name, p.department_name,
                        p.active_days_in_period, p.divisor_days, p.lop_days, p.payable_days, paise_to_rupees_float(p.lop_deduction_paise),
                    ])
                return TabularReportData(
                    report_key=report_key, title=title, subtitle=grp,
                    generated_at=generated_at, filter_summary=filter_summary,
                    headers=headers, rows=rows, numeric_cols=frozenset({4, 5, 6, 7, 8}),
                    summary_pairs=[("Total LOP Deduction", format_inr(sum(p.lop_deduction_paise for p in lop_recs)))],
                    excel_rows=ex_rows,
                )

            if report_key == Phase5ReportKey.ADVANCE_RECOVERY:
                adv_recs = [p for p in recs if p.advance_recovery_paise > 0]
                headers = ["Period", "Emp ID", "Employee", "Department", "Recovered", "Manual Override", "Ledger Synced", "Status"]
                rows, ex_rows = [], []
                for p in adv_recs:
                    rows.append([
                        f"{p.period_year}-{p.period_month:02d}", p.emp_code, p.employee_name, p.department_name,
                        format_inr(p.advance_recovery_paise), "Yes" if p.manual_advance_override else "No",
                        "Posted" if p.recovery_posted_id else "Pending", p.payment_status,
                    ])
                    ex_rows.append([
                        f"{p.period_year}-{p.period_month:02d}", p.emp_code, p.employee_name, p.department_name,
                        paise_to_rupees_float(p.advance_recovery_paise), "Yes" if p.manual_advance_override else "No",
                        "Posted" if p.recovery_posted_id else "Pending", p.payment_status,
                    ])
                return TabularReportData(
                    report_key=report_key, title=title, subtitle=grp,
                    generated_at=generated_at, filter_summary=filter_summary,
                    headers=headers, rows=rows, numeric_cols=frozenset({4}),
                    summary_pairs=[("Total Advance Recovery", format_inr(sum(p.advance_recovery_paise for p in adv_recs)))],
                    excel_rows=ex_rows,
                )

            # EMPLOYER_CONTRIB
            headers = ["Period", "Emp ID", "Employee", "Department", "Category", "Employer PF", "Employer ESI", "Employer PT", "Total Employer"]
            rows, ex_rows = [], []
            for p in recs:
                tot_er = p.employer_pf_paise + p.employer_esi_paise + p.employer_pt_paise
                rows.append([
                    f"{p.period_year}-{p.period_month:02d}", p.emp_code, p.employee_name, p.department_name,
                    p.category_name, format_inr(p.employer_pf_paise), format_inr(p.employer_esi_paise),
                    format_inr(p.employer_pt_paise), format_inr(tot_er),
                ])
                ex_rows.append([
                    f"{p.period_year}-{p.period_month:02d}", p.emp_code, p.employee_name, p.department_name,
                    p.category_name, paise_to_rupees_float(p.employer_pf_paise), paise_to_rupees_float(p.employer_esi_paise),
                    paise_to_rupees_float(p.employer_pt_paise), paise_to_rupees_float(tot_er),
                ])
            tot_pf = sum(p.employer_pf_paise for p in recs)
            tot_esi = sum(p.employer_esi_paise for p in recs)
            tot_pt = sum(p.employer_pt_paise for p in recs)
            return TabularReportData(
                report_key=report_key, title=title, subtitle=grp,
                generated_at=generated_at, filter_summary=filter_summary,
                headers=headers, rows=rows, numeric_cols=frozenset({5, 6, 7, 8}),
                summary_pairs=[
                    ("Employer PF", format_inr(tot_pf)),
                    ("Employer ESI", format_inr(tot_esi)),
                    ("Employer PT", format_inr(tot_pt)),
                    ("Total Employer", format_inr(tot_pf + tot_esi + tot_pt)),
                ],
                excel_rows=ex_rows,
            )

    def export_excel(self, session: SessionContext | None, report: TabularReportData, output_path: Path | str) -> Path:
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
            cell.font = Font(bold=True, size=9.5, color="FFFFFF")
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
            ws.column_dimensions[get_column_letter(idx)].width = max(11, min(28, len(h) + 5))
        ws.freeze_panes = "A5"
        wb.save(str(dest))

        self._audit.log_standalone(
            action="REPORT_EXPORTED_EXCEL",
            actor_user_id=actor.user.id, actor_username=actor.user.username,
            entity_type="report", entity_id=report.report_key,
            details={"file_path": str(dest.resolve()), "row_count": len(report.rows)},
        )
        return dest

    def export_pdf(self, session: SessionContext | None, report: TabularReportData, output_path: Path | str) -> Path:
        actor = require_permission(session, Permission.REPORTS_EXPORT)
        dest = Path(output_path)
        if dest.suffix.lower() != ".pdf":
            dest = dest.with_suffix(".pdf")
        dest.parent.mkdir(parents=True, exist_ok=True)

        doc = SimpleDocTemplate(
            str(dest), pagesize=landscape(A4),
            leftMargin=8 * mm, rightMargin=8 * mm, topMargin=12 * mm, bottomMargin=12 * mm,
            title=f"{get_display_company_name(self._db)} - {report.title}",
        )
        styles = getSampleStyleSheet()
        title_style = ParagraphStyle("P5Title", parent=styles["Heading1"], fontName="Helvetica-Bold", fontSize=13, textColor=colors.HexColor("#0F172A"), spaceAfter=2)
        meta_style = ParagraphStyle("P5Meta", parent=styles["Normal"], fontName="Helvetica", fontSize=7.5, textColor=colors.HexColor("#475569"), spaceAfter=7)
        fs = 5.6 if len(report.headers) >= 14 else 6.8
        hdr_style = ParagraphStyle("P5Hdr", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=fs, leading=fs + 1.5, textColor=colors.white)
        cell_style = ParagraphStyle("P5Cell", parent=styles["Normal"], fontName="Helvetica", fontSize=fs, leading=fs + 1.5, textColor=colors.HexColor("#0F172A"))
        num_style = ParagraphStyle("P5Num", parent=cell_style, alignment=2)

        summary_txt = " &nbsp;|&nbsp; ".join(f"<b>{html.escape(k)}:</b> {html.escape(v)}" for k, v in report.summary_pairs)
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
                data.append([Paragraph(html.escape(val), num_style if i in report.numeric_cols else cell_style) for i, val in enumerate(r)])
        else:
            data.append([Paragraph("No matching records found.", cell_style)] + [Paragraph("", cell_style) for _ in range(len(report.headers) - 1)])

        printable_w = landscape(A4)[0] - 16 * mm
        col_w = printable_w / max(1, len(report.headers))
        table = Table(data, colWidths=[col_w] * len(report.headers), repeatRows=1)
        table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F172A")),
            ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#CBD5E1")),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("LEFTPADDING", (0, 0), (-1, -1), 2),
            ("RIGHTPADDING", (0, 0), (-1, -1), 2),
            ("TOPPADDING", (0, 0), (-1, -1), 2),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
        ]))
        if not report.rows:
            table.setStyle(TableStyle([("SPAN", (0, 1), (-1, 1))]))
        story.append(table)

        def _footer(canvas, doc_obj) -> None:
            canvas.saveState()
            canvas.setFont("Helvetica", 7.2)
            canvas.setFillColor(colors.HexColor("#64748B"))
            canvas.drawString(8 * mm, 6 * mm, f"{get_display_company_name(self._db)} — Payroll Pro (Confidential)")
            canvas.drawRightString(landscape(A4)[0] - 8 * mm, 6 * mm, f"Page {doc_obj.page}")
            canvas.restoreState()

        doc.build(story, onFirstPage=_footer, onLaterPages=_footer)
        self._audit.log_standalone(
            action="REPORT_EXPORTED_PDF",
            actor_user_id=actor.user.id, actor_username=actor.user.username,
            entity_type="report", entity_id=report.report_key,
            details={"file_path": str(dest.resolve()), "row_count": len(report.rows)},
        )
        return dest

    def render_printable_html(self, session: SessionContext | None, report: TabularReportData) -> str:
        require_permission(session, Permission.PAYROLL_VIEW)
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
            body_html = f"<tr><td colspan='{len(report.headers)}' style='text-align:center;padding:12px;'>No matching records found.</td></tr>"
        summary_html = " | ".join(f"<b>{html.escape(k)}:</b> {html.escape(v)}" for k, v in report.summary_pairs)
        return f"""
        <html><head><style>
            body {{ font-family: Arial, sans-serif; color: #0f172a; font-size: 8pt; }}
            h1 {{ font-size: 13pt; margin: 0 0 4px 0; }}
            .meta {{ font-size: 7.5pt; color: #475569; margin-bottom: 8px; }}
            table {{ width: 100%; border-collapse: collapse; }}
            th {{ background: #0f172a; color: #fff; padding: 4px; font-size: 6.5pt; border: 1px solid #cbd5e1; }}
            td {{ padding: 3px 4px; font-size: 6.5pt; border: 1px solid #cbd5e1; }}
        </style></head><body>
            <h1>{html.escape(get_display_company_name(self._db))} — {html.escape(report.title)}</h1>
            <div class="meta">Generated: {html.escape(report.generated_at)} | Filter: {html.escape(report.filter_summary)} | {summary_html}</div>
            <table><thead><tr>{headers_html}</tr></thead><tbody>{body_html}</tbody></table>
        </body></html>
        """
