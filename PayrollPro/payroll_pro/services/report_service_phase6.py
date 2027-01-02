"""Phase 6 Management Reports service (12 reports, Excel, PDF, Print HTML)."""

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
from payroll_pro.database.repositories_phase6 import SalaryPaymentRepository
from payroll_pro.exceptions import ValidationError
from payroll_pro.models import SessionContext, TabularReportData
from payroll_pro.money import format_inr, paise_to_rupees_float
from payroll_pro.security.permissions import Permission, require_permission
from payroll_pro.services.attendance_engine import format_minutes_hhmm
from payroll_pro.services.audit_service import AuditService


class Phase6ReportKey:
    MONTHLY_SUMMARY = "monthly_salary_summary"
    EMP_STATEMENT = "employee_salary_statement_p6"
    DEPT_SUMMARY = "department_salary_summary_p6"
    ANNUAL_SUMMARY = "annual_salary_summary"
    PAYMENT_REGISTER = "salary_payment_register"
    PENDING_PAYMENT = "pending_salary_payment"
    PAID_SALARY = "paid_salary_report"
    FAILED_PAYMENT = "failed_payment_report"
    OT_SUMMARY = "overtime_payment_summary"
    ADV_RECOVERY_SUMMARY = "advance_recovery_summary"
    EMP_DEDUCTION_SUMMARY = "employee_deduction_summary"
    ER_CONTRIB_SUMMARY = "employer_contribution_summary"


PHASE6_REPORT_DEFINITIONS: tuple[tuple[str, str, str], ...] = (
    (Phase6ReportKey.MONTHLY_SUMMARY, "Monthly Salary Summary", "Salary"),
    (Phase6ReportKey.EMP_STATEMENT, "Employee Salary Statement", "Salary"),
    (Phase6ReportKey.DEPT_SUMMARY, "Department-wise Salary Summary", "Salary"),
    (Phase6ReportKey.ANNUAL_SUMMARY, "Annual Salary Summary", "Salary"),
    (Phase6ReportKey.PAYMENT_REGISTER, "Salary Payment Register", "Payments"),
    (Phase6ReportKey.PENDING_PAYMENT, "Pending Salary Payment Report", "Payments"),
    (Phase6ReportKey.PAID_SALARY, "Paid Salary Report", "Payments"),
    (Phase6ReportKey.FAILED_PAYMENT, "Failed Payment Report", "Payments"),
    (Phase6ReportKey.OT_SUMMARY, "Overtime Payment Summary", "Summary"),
    (Phase6ReportKey.ADV_RECOVERY_SUMMARY, "Advance Recovery Summary", "Summary"),
    (Phase6ReportKey.EMP_DEDUCTION_SUMMARY, "Employee Deduction Summary", "Summary"),
    (Phase6ReportKey.ER_CONTRIB_SUMMARY, "Employer Contribution Summary", "Statutory"),
)


class Phase6ReportService:
    """Builds and exports all 12 Phase 6 Management Reports."""

    def __init__(self, db: DatabaseManager, audit_service: AuditService) -> None:
        self._db = db
        self._audit = audit_service
        self._payroll = PayrollRepository()
        self._payments = SalaryPaymentRepository()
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
        require_permission(session, Permission.REPORTS_VIEW)
        meta = {k: (title, grp) for k, title, grp in PHASE6_REPORT_DEFINITIONS}
        if report_key not in meta:
            raise ValidationError(f"Unknown report key: '{report_key}'.")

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
            filter_summary = " | ".join(filters) if filters else "All records"

            # Payment reports
            if report_key in (
                Phase6ReportKey.PAYMENT_REGISTER, Phase6ReportKey.PENDING_PAYMENT,
                Phase6ReportKey.PAID_SALARY, Phase6ReportKey.FAILED_PAYMENT,
            ):
                status_filter = {
                    Phase6ReportKey.PAYMENT_REGISTER: "",
                    Phase6ReportKey.PENDING_PAYMENT: "Pending",
                    Phase6ReportKey.PAID_SALARY: "Paid",
                    Phase6ReportKey.FAILED_PAYMENT: "Failed",
                }[report_key]
                pays = self._payments.list_payments(
                    conn, year=year, month=month, department_id=department_id,
                    employee_id=employee_id, status=status_filter,
                )
                headers = ["Period", "Emp ID", "Employee", "Department", "Net Salary", "Mode", "Payment Date", "Reference", "Status", "Remarks"]
                rows, ex_rows = [], []
                for p in pays:
                    rows.append([
                        f"{p.period_year}-{p.period_month:02d}", p.emp_code, p.employee_name, p.department_name,
                        format_inr(p.net_salary_paise), p.payment_mode_name or "—",
                        p.payment_date or "—", p.transaction_reference or "—", p.status, p.remarks,
                    ])
                    ex_rows.append([
                        f"{p.period_year}-{p.period_month:02d}", p.emp_code, p.employee_name, p.department_name,
                        paise_to_rupees_float(p.net_salary_paise), p.payment_mode_name,
                        p.payment_date or "", p.transaction_reference, p.status, p.remarks,
                    ])
                return TabularReportData(
                    report_key=report_key, title=title, subtitle=grp, generated_at=generated_at,
                    filter_summary=filter_summary, headers=headers, rows=rows, numeric_cols=frozenset({4}),
                    summary_pairs=[
                        ("Records", str(len(pays))),
                        ("Total Amount", format_inr(sum(p.net_salary_paise for p in pays))),
                    ],
                    excel_rows=ex_rows,
                )

            # Payroll-based reports
            recs = self._payroll.list_records(
                conn,
                year=year,
                month=None if report_key == Phase6ReportKey.ANNUAL_SUMMARY else month,
                department_id=department_id,
                employee_id=employee_id,
            )

            if report_key == Phase6ReportKey.MONTHLY_SUMMARY:
                agg: dict[tuple[int, int], dict[str, int]] = defaultdict(
                    lambda: {"cnt": 0, "gross": 0, "ot": 0, "ded": 0, "net": 0, "er": 0}
                )
                for p in recs:
                    b = agg[(p.period_year, p.period_month)]
                    b["cnt"] += 1
                    b["gross"] += p.gross_earnings_paise
                    b["ot"] += p.overtime_paise
                    b["ded"] += p.total_deductions_paise
                    b["net"] += p.net_salary_paise
                    b["er"] += p.employer_pf_paise + p.employer_esi_paise + p.employer_pt_paise
                headers = ["Period", "Employees", "Gross Earnings", "Overtime", "Deductions", "Net Salary", "Employer Statutory"]
                rows, ex_rows = [], []
                for (yy, mm_val), b in sorted(agg.items()):
                    rows.append([
                        f"{yy}-{mm_val:02d}", str(b["cnt"]), format_inr(b["gross"]),
                        format_inr(b["ot"]), format_inr(b["ded"]), format_inr(b["net"]), format_inr(b["er"]),
                    ])
                    ex_rows.append([
                        f"{yy}-{mm_val:02d}", b["cnt"], paise_to_rupees_float(b["gross"]),
                        paise_to_rupees_float(b["ot"]), paise_to_rupees_float(b["ded"]),
                        paise_to_rupees_float(b["net"]), paise_to_rupees_float(b["er"]),
                    ])
                return TabularReportData(
                    report_key=report_key, title=title, subtitle=grp, generated_at=generated_at,
                    filter_summary=filter_summary, headers=headers, rows=rows, numeric_cols=frozenset(range(1, 7)),
                    summary_pairs=[("Months", str(len(rows))), ("Total Net", format_inr(sum(p.net_salary_paise for p in recs)))],
                    excel_rows=ex_rows,
                )

            if report_key == Phase6ReportKey.EMP_STATEMENT:
                headers = ["Period", "Emp ID", "Employee", "Department", "Gross", "OT", "PF", "ESI", "PT", "LOP", "Adv Rec", "Net Salary"]
                rows, ex_rows = [], []
                for p in recs:
                    rows.append([
                        f"{p.period_year}-{p.period_month:02d}", p.emp_code, p.employee_name, p.department_name,
                        format_inr(p.gross_earnings_paise), format_inr(p.overtime_paise),
                        format_inr(p.employee_pf_paise), format_inr(p.employee_esi_paise), format_inr(p.employee_pt_paise),
                        format_inr(p.lop_deduction_paise), format_inr(p.advance_recovery_paise), format_inr(p.net_salary_paise),
                    ])
                    ex_rows.append([
                        f"{p.period_year}-{p.period_month:02d}", p.emp_code, p.employee_name, p.department_name,
                        paise_to_rupees_float(p.gross_earnings_paise), paise_to_rupees_float(p.overtime_paise),
                        paise_to_rupees_float(p.employee_pf_paise), paise_to_rupees_float(p.employee_esi_paise), paise_to_rupees_float(p.employee_pt_paise),
                        paise_to_rupees_float(p.lop_deduction_paise), paise_to_rupees_float(p.advance_recovery_paise), paise_to_rupees_float(p.net_salary_paise),
                    ])
                return TabularReportData(
                    report_key=report_key, title=title, subtitle=grp, generated_at=generated_at,
                    filter_summary=filter_summary, headers=headers, rows=rows, numeric_cols=frozenset(range(4, 12)),
                    summary_pairs=[("Entries", str(len(recs))), ("Total Net", format_inr(sum(p.net_salary_paise for p in recs)))],
                    excel_rows=ex_rows,
                )

            if report_key == Phase6ReportKey.DEPT_SUMMARY:
                d_agg: dict[str, dict[str, int]] = defaultdict(lambda: {"cnt": 0, "gross": 0, "ot": 0, "ded": 0, "net": 0, "er": 0})
                for p in recs:
                    b = d_agg[p.department_name]
                    b["cnt"] += 1
                    b["gross"] += p.gross_earnings_paise
                    b["ot"] += p.overtime_paise
                    b["ded"] += p.total_deductions_paise
                    b["net"] += p.net_salary_paise
                    b["er"] += p.employer_pf_paise + p.employer_esi_paise + p.employer_pt_paise
                headers = ["Department", "Employees", "Gross", "Overtime", "Deductions", "Net Salary", "Employer Contrib"]
                rows, ex_rows = [], []
                for name, b in sorted(d_agg.items()):
                    rows.append([name, str(b["cnt"]), format_inr(b["gross"]), format_inr(b["ot"]), format_inr(b["ded"]), format_inr(b["net"]), format_inr(b["er"])])
                    ex_rows.append([name, b["cnt"], paise_to_rupees_float(b["gross"]), paise_to_rupees_float(b["ot"]), paise_to_rupees_float(b["ded"]), paise_to_rupees_float(b["net"]), paise_to_rupees_float(b["er"])])
                return TabularReportData(
                    report_key=report_key, title=title, subtitle=grp, generated_at=generated_at,
                    filter_summary=filter_summary, headers=headers, rows=rows, numeric_cols=frozenset(range(1, 7)),
                    summary_pairs=[("Departments", str(len(rows))), ("Total Net", format_inr(sum(p.net_salary_paise for p in recs)))],
                    excel_rows=ex_rows,
                )

            if report_key == Phase6ReportKey.ANNUAL_SUMMARY:
                e_agg: dict[tuple[str, str, str], dict[str, int]] = defaultdict(
                    lambda: {"months": 0, "gross": 0, "ot": 0, "ded": 0, "net": 0, "er": 0}
                )
                for p in recs:
                    b = e_agg[(p.emp_code, p.employee_name, p.department_name)]
                    b["months"] += 1
                    b["gross"] += p.gross_earnings_paise
                    b["ot"] += p.overtime_paise
                    b["ded"] += p.total_deductions_paise
                    b["net"] += p.net_salary_paise
                    b["er"] += p.employer_pf_paise + p.employer_esi_paise + p.employer_pt_paise
                headers = ["Emp ID", "Employee", "Department", "Months", "Annual Gross", "Annual OT", "Annual Ded", "Annual Net", "Annual Er Contrib"]
                rows, ex_rows = [], []
                for (code, name, dept), b in sorted(e_agg.items()):
                    rows.append([code, name, dept, str(b["months"]), format_inr(b["gross"]), format_inr(b["ot"]), format_inr(b["ded"]), format_inr(b["net"]), format_inr(b["er"])])
                    ex_rows.append([code, name, dept, b["months"], paise_to_rupees_float(b["gross"]), paise_to_rupees_float(b["ot"]), paise_to_rupees_float(b["ded"]), paise_to_rupees_float(b["net"]), paise_to_rupees_float(b["er"])])
                return TabularReportData(
                    report_key=report_key, title=title, subtitle=grp, generated_at=generated_at,
                    filter_summary=filter_summary, headers=headers, rows=rows, numeric_cols=frozenset(range(3, 9)),
                    summary_pairs=[("Employees", str(len(rows))), ("Annual Net Total", format_inr(sum(p.net_salary_paise for p in recs)))],
                    excel_rows=ex_rows,
                )

            if report_key == Phase6ReportKey.OT_SUMMARY:
                ot_recs = [p for p in recs if p.overtime_minutes > 0 or p.overtime_paise > 0]
                headers = ["Period", "Emp ID", "Employee", "Department", "OT Hours", "OT Amount", "Payment Status"]
                rows = [[f"{p.period_year}-{p.period_month:02d}", p.emp_code, p.employee_name, p.department_name, format_minutes_hhmm(p.overtime_minutes), format_inr(p.overtime_paise), p.payment_status] for p in ot_recs]
                ex_rows = [[f"{p.period_year}-{p.period_month:02d}", p.emp_code, p.employee_name, p.department_name, format_minutes_hhmm(p.overtime_minutes), paise_to_rupees_float(p.overtime_paise), p.payment_status] for p in ot_recs]
                return TabularReportData(
                    report_key=report_key, title=title, subtitle=grp, generated_at=generated_at,
                    filter_summary=filter_summary, headers=headers, rows=rows, numeric_cols=frozenset({4, 5}),
                    summary_pairs=[("Total OT Amount", format_inr(sum(p.overtime_paise for p in ot_recs)))],
                    excel_rows=ex_rows,
                )

            if report_key == Phase6ReportKey.ADV_RECOVERY_SUMMARY:
                adv_recs = [p for p in recs if p.advance_recovery_paise > 0]
                headers = ["Period", "Emp ID", "Employee", "Department", "Advance Recovery", "Ledger Posted", "Payment Status"]
                rows = [[f"{p.period_year}-{p.period_month:02d}", p.emp_code, p.employee_name, p.department_name, format_inr(p.advance_recovery_paise), "Yes" if p.recovery_posted_id else "Pending", p.payment_status] for p in adv_recs]
                ex_rows = [[f"{p.period_year}-{p.period_month:02d}", p.emp_code, p.employee_name, p.department_name, paise_to_rupees_float(p.advance_recovery_paise), "Yes" if p.recovery_posted_id else "Pending", p.payment_status] for p in adv_recs]
                return TabularReportData(
                    report_key=report_key, title=title, subtitle=grp, generated_at=generated_at,
                    filter_summary=filter_summary, headers=headers, rows=rows, numeric_cols=frozenset({4}),
                    summary_pairs=[("Total Recovered", format_inr(sum(p.advance_recovery_paise for p in adv_recs)))],
                    excel_rows=ex_rows,
                )

            if report_key == Phase6ReportKey.EMP_DEDUCTION_SUMMARY:
                headers = ["Period", "Emp ID", "Employee", "Department", "PF", "ESI", "PT", "LOP", "Adv Rec", "Other Ded", "Total Deductions"]
                rows = [[f"{p.period_year}-{p.period_month:02d}", p.emp_code, p.employee_name, p.department_name, format_inr(p.employee_pf_paise), format_inr(p.employee_esi_paise), format_inr(p.employee_pt_paise), format_inr(p.lop_deduction_paise), format_inr(p.advance_recovery_paise), format_inr(p.other_deductions_paise), format_inr(p.total_deductions_paise)] for p in recs]
                ex_rows = [[f"{p.period_year}-{p.period_month:02d}", p.emp_code, p.employee_name, p.department_name, paise_to_rupees_float(p.employee_pf_paise), paise_to_rupees_float(p.employee_esi_paise), paise_to_rupees_float(p.employee_pt_paise), paise_to_rupees_float(p.lop_deduction_paise), paise_to_rupees_float(p.advance_recovery_paise), paise_to_rupees_float(p.other_deductions_paise), paise_to_rupees_float(p.total_deductions_paise)] for p in recs]
                return TabularReportData(
                    report_key=report_key, title=title, subtitle=grp, generated_at=generated_at,
                    filter_summary=filter_summary, headers=headers, rows=rows, numeric_cols=frozenset(range(4, 11)),
                    summary_pairs=[("Total Deductions", format_inr(sum(p.total_deductions_paise for p in recs)))],
                    excel_rows=ex_rows,
                )

            # ER_CONTRIB_SUMMARY
            headers = ["Period", "Emp ID", "Employee", "Department", "Category", "Employer PF", "Employer ESI", "Employer PT", "Total Employer"]
            rows, ex_rows = [], []
            for p in recs:
                tot = p.employer_pf_paise + p.employer_esi_paise + p.employer_pt_paise
                rows.append([f"{p.period_year}-{p.period_month:02d}", p.emp_code, p.employee_name, p.department_name, p.category_name, format_inr(p.employer_pf_paise), format_inr(p.employer_esi_paise), format_inr(p.employer_pt_paise), format_inr(tot)])
                ex_rows.append([f"{p.period_year}-{p.period_month:02d}", p.emp_code, p.employee_name, p.department_name, p.category_name, paise_to_rupees_float(p.employer_pf_paise), paise_to_rupees_float(p.employer_esi_paise), paise_to_rupees_float(p.employer_pt_paise), paise_to_rupees_float(tot)])
            return TabularReportData(
                report_key=report_key, title=title, subtitle=grp, generated_at=generated_at,
                filter_summary=filter_summary, headers=headers, rows=rows, numeric_cols=frozenset({5, 6, 7, 8}),
                summary_pairs=[("Total Employer Contrib", format_inr(sum(p.employer_pf_paise + p.employer_esi_paise + p.employer_pt_paise for p in recs)))],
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
        cc = max(1, len(report.headers))
        ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=cc)
        ws.cell(1, 1, f"{get_display_company_name(self._db)} — {report.title}").font = Font(bold=True, size=14, color="FFFFFF")
        ws.cell(1, 1).fill = PatternFill("solid", fgColor="0F172A")
        ws.row_dimensions[1].height = 28
        ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=cc)
        ws.cell(2, 1, f"Generated: {report.generated_at}  |  Filter: {report.filter_summary}  |  " + " | ".join(f"{k}: {v}" for k, v in report.summary_pairs)).font = Font(size=9, color="475569")
        ws.cell(2, 1).fill = PatternFill("solid", fgColor="F1F5F9")
        thin = Side(style="thin", color="CBD5E1")
        border = Border(left=thin, right=thin, top=thin, bottom=thin)
        for i, h in enumerate(report.headers, start=1):
            c = ws.cell(4, i, h)
            c.font = Font(bold=True, size=9.5, color="FFFFFF")
            c.fill = PatternFill("solid", fgColor="1E293B")
            c.border = border
            c.alignment = Alignment(horizontal="right" if (i - 1) in report.numeric_cols else "left")
        matrix = report.excel_rows if report.excel_rows else report.rows
        for r_i, vals in enumerate(matrix, start=5):
            fill = PatternFill("solid", fgColor="F8FAFC") if r_i % 2 == 0 else None
            for c_i, val in enumerate(vals, start=1):
                c = ws.cell(r_i, c_i, val)
                c.border = border
                if fill:
                    c.fill = fill
                if (c_i - 1) in report.numeric_cols:
                    c.alignment = Alignment(horizontal="right")
                    if isinstance(val, float):
                        c.number_format = "#,##0.00"
        for i, h in enumerate(report.headers, start=1):
            ws.column_dimensions[get_column_letter(i)].width = max(12, min(28, len(h) + 5))
        ws.freeze_panes = "A5"
        wb.save(str(dest))
        self._audit.log_standalone(
            action="REPORT_EXPORTED_EXCEL", actor_user_id=actor.user.id, actor_username=actor.user.username,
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
            str(dest), pagesize=landscape(A4), leftMargin=8 * mm, rightMargin=8 * mm,
            topMargin=12 * mm, bottomMargin=12 * mm, title=f"{get_display_company_name(self._db)} - {report.title}",
        )
        styles = getSampleStyleSheet()
        ts = ParagraphStyle("P6T", parent=styles["Heading1"], fontName="Helvetica-Bold", fontSize=13, textColor=colors.HexColor("#0F172A"), spaceAfter=2)
        ms = ParagraphStyle("P6M", parent=styles["Normal"], fontName="Helvetica", fontSize=7.5, textColor=colors.HexColor("#475569"), spaceAfter=6)
        fs = 6.0 if len(report.headers) >= 11 else 6.8
        hs = ParagraphStyle("P6H", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=fs, textColor=colors.white)
        cs = ParagraphStyle("P6C", parent=styles["Normal"], fontName="Helvetica", fontSize=fs, textColor=colors.HexColor("#0F172A"))
        ns = ParagraphStyle("P6N", parent=cs, alignment=2)
        summary_txt = " &nbsp;|&nbsp; ".join(f"<b>{html.escape(k)}:</b> {html.escape(v)}" for k, v in report.summary_pairs)
        story = [
            Paragraph(f"{html.escape(get_display_company_name(self._db))} — {html.escape(report.title)}", ts),
            Paragraph(f"Generated: {html.escape(report.generated_at)} &nbsp;|&nbsp; Filter: {html.escape(report.filter_summary)} &nbsp;|&nbsp; {summary_txt}", ms),
        ]
        data = [[Paragraph(html.escape(h), hs) for h in report.headers]]
        if report.rows:
            for r in report.rows:
                data.append([Paragraph(html.escape(v), ns if i in report.numeric_cols else cs) for i, v in enumerate(r)])
        else:
            data.append([Paragraph("No matching records found.", cs)] + [Paragraph("", cs) for _ in range(len(report.headers) - 1)])
        col_w = (landscape(A4)[0] - 16 * mm) / max(1, len(report.headers))
        t = Table(data, colWidths=[col_w] * len(report.headers), repeatRows=1)
        t.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F172A")),
            ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#CBD5E1")),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("LEFTPADDING", (0, 0), (-1, -1), 2),
            ("RIGHTPADDING", (0, 0), (-1, -1), 2),
        ]))
        if not report.rows:
            t.setStyle(TableStyle([("SPAN", (0, 1), (-1, 1))]))
        story.append(t)
        doc.build(story)
        self._audit.log_standalone(
            action="REPORT_EXPORTED_PDF", actor_user_id=actor.user.id, actor_username=actor.user.username,
            entity_type="report", entity_id=report.report_key,
            details={"file_path": str(dest.resolve()), "row_count": len(report.rows)},
        )
        return dest

    def render_printable_html(self, session: SessionContext | None, report: TabularReportData) -> str:
        require_permission(session, Permission.REPORTS_VIEW)
        hdrs = "".join(f"<th style='text-align:{'right' if i in report.numeric_cols else 'left'}'>{html.escape(h)}</th>" for i, h in enumerate(report.headers))
        body = "".join(
            f"<tr style='background:{'#f8fafc' if ri % 2 else '#fff'}'>"
            + "".join(f"<td style='text-align:{'right' if i in report.numeric_cols else 'left'}'>{html.escape(v)}</td>" for i, v in enumerate(r))
            + "</tr>"
            for ri, r in enumerate(report.rows)
        ) if report.rows else f"<tr><td colspan='{len(report.headers)}' style='text-align:center;padding:10px;'>No records found.</td></tr>"
        summary = " | ".join(f"<b>{html.escape(k)}:</b> {html.escape(v)}" for k, v in report.summary_pairs)
        return f"<html><head><style>body{{font-family:Arial;font-size:8pt;color:#0f172a;}}table{{width:100%;border-collapse:collapse;}}th{{background:#0f172a;color:#fff;padding:4px;border:1px solid #cbd5e1;}}td{{padding:3px 4px;border:1px solid #cbd5e1;}}</style></head><body><h2>{html.escape(get_display_company_name(self._db))} — {html.escape(report.title)}</h2><div>Generated: {html.escape(report.generated_at)} | Filter: {html.escape(report.filter_summary)} | {summary}</div><table><thead><tr>{hdrs}</tr></thead><tbody>{body}</tbody></table></body></html>"
