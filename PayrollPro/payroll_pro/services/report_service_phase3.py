"""Phase 3 Salary & Advance Reporting service (9 reports, Excel, PDF, and Print HTML)."""

from __future__ import annotations

import html
from collections import defaultdict
from datetime import datetime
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
from payroll_pro.database.repositories_phase3 import (
    AdvanceRecoveryRepository,
    AdvanceRepository,
    SalaryRevisionRepository,
    SalaryStructureRepository,
)
from payroll_pro.exceptions import ValidationError
from payroll_pro.models import SessionContext, TabularReportData
from payroll_pro.money import format_inr, paise_to_rupees_float
from payroll_pro.security.permissions import Permission, require_permission
from payroll_pro.services.audit_service import AuditService


class Phase3ReportKey:
    # Salary Reports
    SALARY_STRUCTURE = "salary_structure"
    DEPT_SALARY_SUMMARY = "department_salary_summary"
    SALARY_REVISION = "salary_revision"
    INCREMENT_REPORT = "increment_report"
    # Advance Reports
    ADVANCE_STATEMENT = "advance_statement"
    OUTSTANDING_ADVANCE = "outstanding_advance"
    ADVANCE_PAYMENT = "advance_payment"
    RECOVERY_REPORT = "advance_recovery"
    PENDING_APPROVAL = "pending_approval"


PHASE3_REPORT_DEFINITIONS: tuple[tuple[str, str, str], ...] = (
    (Phase3ReportKey.SALARY_STRUCTURE, "Employee-wise Salary Structure", "Salary"),
    (Phase3ReportKey.DEPT_SALARY_SUMMARY, "Department-wise Salary Summary", "Salary"),
    (Phase3ReportKey.SALARY_REVISION, "Salary Revision Report", "Salary"),
    (Phase3ReportKey.INCREMENT_REPORT, "Increment Report", "Salary"),
    (Phase3ReportKey.ADVANCE_STATEMENT, "Employee-wise Advance Statement", "Advance"),
    (Phase3ReportKey.OUTSTANDING_ADVANCE, "Outstanding Advance Report", "Advance"),
    (Phase3ReportKey.ADVANCE_PAYMENT, "Advance Payment Report", "Advance"),
    (Phase3ReportKey.RECOVERY_REPORT, "Advance Recovery Report", "Advance"),
    (Phase3ReportKey.PENDING_APPROVAL, "Pending Approval Report", "Advance"),
)


class Phase3ReportService:
    """Builds and exports all 9 Phase 3 Salary & Advance reports."""

    def __init__(
        self,
        db: DatabaseManager,
        audit_service: AuditService,
        department_repo: DepartmentRepository | None = None,
        employee_repo: EmployeeRepository | None = None,
        structure_repo: SalaryStructureRepository | None = None,
        revision_repo: SalaryRevisionRepository | None = None,
        advance_repo: AdvanceRepository | None = None,
        recovery_repo: AdvanceRecoveryRepository | None = None,
    ) -> None:
        self._db = db
        self._audit = audit_service
        self._departments = department_repo or DepartmentRepository()
        self._employees = employee_repo or EmployeeRepository()
        self._structures = structure_repo or SalaryStructureRepository()
        self._revisions = revision_repo or SalaryRevisionRepository()
        self._advances = advance_repo or AdvanceRepository()
        self._recoveries = recovery_repo or AdvanceRecoveryRepository()

    def build_report(
        self,
        session: SessionContext | None,
        report_key: str,
        *,
        department_id: int | None = None,
        employee_id: int | None = None,
    ) -> TabularReportData:
        require_permission(session, Permission.SALARY_VIEW)
        meta = {k: (title, grp) for k, title, grp in PHASE3_REPORT_DEFINITIONS}
        if report_key not in meta:
            raise ValidationError(f"Unknown report type: '{report_key}'.")

        title, grp = meta[report_key]
        generated_at = datetime.now().strftime("%d %b %Y, %I:%M %p")
        filters: list[str] = []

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

            if report_key == Phase3ReportKey.SALARY_STRUCTURE:
                structs = self._structures.list_current(conn, department_id=department_id)
                if employee_id is not None:
                    structs = [s for s in structs if s.employee_id == employee_id]
                headers = ["Emp ID", "Employee Name", "Department", "Structure ID", "Effective Date", "Gross (₹)", "Deductions (₹)", "Net (₹)"]
                rows: list[list[str]] = []
                ex_rows: list[list[Any]] = []
                tot_g = tot_d = tot_n = 0
                for s in structs:
                    tot_g += s.gross_paise
                    tot_d += s.total_deductions_paise
                    tot_n += s.net_paise
                    rows.append([
                        s.emp_code, s.employee_name, s.department_name, s.structure_code, s.effective_date,
                        format_inr(s.gross_paise, with_symbol=False),
                        format_inr(s.total_deductions_paise, with_symbol=False),
                        format_inr(s.net_paise, with_symbol=False),
                    ])
                    ex_rows.append([
                        s.emp_code, s.employee_name, s.department_name, s.structure_code, s.effective_date,
                        paise_to_rupees_float(s.gross_paise),
                        paise_to_rupees_float(s.total_deductions_paise),
                        paise_to_rupees_float(s.net_paise),
                    ])
                summary = [
                    ("Employees", str(len(structs))),
                    ("Total Gross", format_inr(tot_g)),
                    ("Total Deductions", format_inr(tot_d)),
                    ("Total Net", format_inr(tot_n)),
                ]
                numeric = frozenset({5, 6, 7})

            elif report_key == Phase3ReportKey.DEPT_SALARY_SUMMARY:
                structs = self._structures.list_current(conn, department_id=department_id)
                buckets: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0, 0])
                for s in structs:
                    b = buckets[s.department_name]
                    b[0] += 1
                    b[1] += s.gross_paise
                    b[2] += s.total_deductions_paise
                    b[3] += s.net_paise
                headers = ["Department", "Employees", "Total Gross (₹)", "Total Deductions (₹)", "Total Net (₹)"]
                rows, ex_rows = [], []
                tot_emp = tot_g = tot_d = tot_n = 0
                for dept_name in sorted(buckets.keys(), key=str.lower):
                    cnt, g, d, n = buckets[dept_name]
                    tot_emp += cnt
                    tot_g += g
                    tot_d += d
                    tot_n += n
                    rows.append([
                        dept_name, str(cnt),
                        format_inr(g, with_symbol=False),
                        format_inr(d, with_symbol=False),
                        format_inr(n, with_symbol=False),
                    ])
                    ex_rows.append([
                        dept_name, cnt,
                        paise_to_rupees_float(g),
                        paise_to_rupees_float(d),
                        paise_to_rupees_float(n),
                    ])
                summary = [
                    ("Departments", str(len(buckets))),
                    ("Employees", str(tot_emp)),
                    ("Total Gross", format_inr(tot_g)),
                    ("Total Net", format_inr(tot_n)),
                ]
                numeric = frozenset({1, 2, 3, 4})

            elif report_key == Phase3ReportKey.SALARY_REVISION:
                revs = self._revisions.list_revisions(conn, employee_id=employee_id, department_id=department_id)
                headers = ["Rev ID", "Emp ID", "Employee Name", "Effective Date", "Prev Gross (₹)", "New Gross (₹)", "Increment (₹)", "Inc %", "Status", "Approved By"]
                rows, ex_rows = [], []
                for r in revs:
                    rows.append([
                        r.revision_code, r.emp_code, r.employee_name, r.effective_date,
                        format_inr(r.previous_gross_paise, with_symbol=False),
                        format_inr(r.revised_gross_paise, with_symbol=False),
                        format_inr(r.increment_amount_paise, with_symbol=False),
                        f"{r.increment_percent}%",
                        r.status,
                        r.approved_by_name or "—",
                    ])
                    ex_rows.append([
                        r.revision_code, r.emp_code, r.employee_name, r.effective_date,
                        paise_to_rupees_float(r.previous_gross_paise),
                        paise_to_rupees_float(r.revised_gross_paise),
                        paise_to_rupees_float(r.increment_amount_paise),
                        f"{r.increment_percent}%",
                        r.status,
                        r.approved_by_name or "—",
                    ])
                summary = [
                    ("Revisions", str(len(revs))),
                    ("Approved", str(sum(1 for r in revs if r.status == "Approved"))),
                    ("Pending", str(sum(1 for r in revs if r.status == "Pending"))),
                ]
                numeric = frozenset({4, 5, 6})

            elif report_key == Phase3ReportKey.INCREMENT_REPORT:
                revs = [
                    r for r in self._revisions.list_revisions(
                        conn, employee_id=employee_id, department_id=department_id, status="Approved"
                    )
                    if r.increment_amount_paise > 0
                ]
                headers = ["Rev ID", "Emp ID", "Employee Name", "Department", "Effective Date", "Prev Gross (₹)", "New Gross (₹)", "Increment (₹)", "Inc %", "Reason"]
                rows, ex_rows = [], []
                tot_inc = 0
                for r in revs:
                    tot_inc += r.increment_amount_paise
                    rows.append([
                        r.revision_code, r.emp_code, r.employee_name, r.department_name, r.effective_date,
                        format_inr(r.previous_gross_paise, with_symbol=False),
                        format_inr(r.revised_gross_paise, with_symbol=False),
                        format_inr(r.increment_amount_paise, with_symbol=False),
                        f"{r.increment_percent}%",
                        r.reason,
                    ])
                    ex_rows.append([
                        r.revision_code, r.emp_code, r.employee_name, r.department_name, r.effective_date,
                        paise_to_rupees_float(r.previous_gross_paise),
                        paise_to_rupees_float(r.revised_gross_paise),
                        paise_to_rupees_float(r.increment_amount_paise),
                        f"{r.increment_percent}%",
                        r.reason,
                    ])
                summary = [
                    ("Approved Increments", str(len(revs))),
                    ("Total Increment", format_inr(tot_inc)),
                ]
                numeric = frozenset({5, 6, 7})

            elif report_key == Phase3ReportKey.ADVANCE_STATEMENT:
                advs = self._advances.list_advances(conn, employee_id=employee_id, department_id=department_id)
                headers = ["Adv No", "Emp ID", "Employee Name", "Date", "Mode", "Amount (₹)", "Recovered (₹)", "Balance (₹)", "Status"]
                rows, ex_rows = [], []
                tot_amt = tot_rec = tot_bal = 0
                for a in advs:
                    tot_amt += a.amount_paise
                    tot_rec += a.recovered_paise
                    tot_bal += a.outstanding_paise
                    rows.append([
                        a.advance_number, a.emp_code, a.employee_name, a.advance_date, a.payment_mode_name,
                        format_inr(a.amount_paise, with_symbol=False),
                        format_inr(a.recovered_paise, with_symbol=False),
                        format_inr(a.outstanding_paise, with_symbol=False),
                        a.status,
                    ])
                    ex_rows.append([
                        a.advance_number, a.emp_code, a.employee_name, a.advance_date, a.payment_mode_name,
                        paise_to_rupees_float(a.amount_paise),
                        paise_to_rupees_float(a.recovered_paise),
                        paise_to_rupees_float(a.outstanding_paise),
                        a.status,
                    ])
                summary = [
                    ("Records", str(len(advs))),
                    ("Total Requested", format_inr(tot_amt)),
                    ("Total Recovered", format_inr(tot_rec)),
                    ("Outstanding", format_inr(tot_bal)),
                ]
                numeric = frozenset({5, 6, 7})

            elif report_key == Phase3ReportKey.OUTSTANDING_ADVANCE:
                advs = self._advances.list_advances(
                    conn,
                    employee_id=employee_id,
                    department_id=department_id,
                    statuses=("Paid", "Partially Recovered"),
                )
                emp_buckets: dict[int, dict[str, Any]] = {}
                for a in advs:
                    b = emp_buckets.setdefault(
                        a.employee_id,
                        {
                            "code": a.emp_code,
                            "name": a.employee_name,
                            "dept": a.department_name,
                            "count": 0,
                            "paid": 0,
                            "rec": 0,
                            "bal": 0,
                        },
                    )
                    b["count"] += 1
                    b["paid"] += a.amount_paise
                    b["rec"] += a.recovered_paise
                    b["bal"] += a.outstanding_paise
                headers = ["Emp ID", "Employee Name", "Department", "Open Advances", "Paid (₹)", "Recovered (₹)", "Outstanding (₹)"]
                rows, ex_rows = [], []
                tot_bal = 0
                for b in sorted(emp_buckets.values(), key=lambda x: x["code"]):
                    tot_bal += b["bal"]
                    rows.append([
                        b["code"], b["name"], b["dept"], str(b["count"]),
                        format_inr(b["paid"], with_symbol=False),
                        format_inr(b["rec"], with_symbol=False),
                        format_inr(b["bal"], with_symbol=False),
                    ])
                    ex_rows.append([
                        b["code"], b["name"], b["dept"], b["count"],
                        paise_to_rupees_float(b["paid"]),
                        paise_to_rupees_float(b["rec"]),
                        paise_to_rupees_float(b["bal"]),
                    ])
                summary = [
                    ("Employees with Balance", str(len(emp_buckets))),
                    ("Total Outstanding", format_inr(tot_bal)),
                ]
                numeric = frozenset({3, 4, 5, 6})

            elif report_key == Phase3ReportKey.ADVANCE_PAYMENT:
                advs = self._advances.list_advances(
                    conn,
                    employee_id=employee_id,
                    department_id=department_id,
                    statuses=("Paid", "Partially Recovered", "Fully Recovered"),
                )
                headers = ["Adv No", "Emp ID", "Employee Name", "Paid Date", "Mode", "Reference", "Amount (₹)", "Status"]
                rows, ex_rows = [], []
                tot_paid = 0
                for a in advs:
                    tot_paid += a.amount_paise
                    pdate = (a.paid_at or a.advance_date)[:10]
                    ref = a.paid_reference or a.reference_number or "—"
                    rows.append([
                        a.advance_number, a.emp_code, a.employee_name, pdate, a.payment_mode_name,
                        ref, format_inr(a.amount_paise, with_symbol=False), a.status,
                    ])
                    ex_rows.append([
                        a.advance_number, a.emp_code, a.employee_name, pdate, a.payment_mode_name,
                        ref, paise_to_rupees_float(a.amount_paise), a.status,
                    ])
                summary = [
                    ("Paid Advances", str(len(advs))),
                    ("Total Disbursed", format_inr(tot_paid)),
                ]
                numeric = frozenset({6})

            elif report_key == Phase3ReportKey.RECOVERY_REPORT:
                recs = self._recoveries.list_recoveries(conn, employee_id=employee_id, department_id=department_id)
                headers = ["Rec No", "Emp ID", "Employee Name", "Department", "Date", "Reference", "Amount (₹)", "Allocated To", "Recorded By"]
                rows, ex_rows = [], []
                tot_rec = 0
                for rc in recs:
                    tot_rec += rc.amount_paise
                    alloc = ", ".join(a.advance_number for a in rc.allocations) or "—"
                    rows.append([
                        rc.recovery_number, rc.emp_code, rc.employee_name, rc.department_name,
                        rc.recovery_date, rc.recovery_reference or "—",
                        format_inr(rc.amount_paise, with_symbol=False),
                        alloc, rc.recorded_by_name,
                    ])
                    ex_rows.append([
                        rc.recovery_number, rc.emp_code, rc.employee_name, rc.department_name,
                        rc.recovery_date, rc.recovery_reference or "—",
                        paise_to_rupees_float(rc.amount_paise),
                        alloc, rc.recorded_by_name,
                    ])
                summary = [
                    ("Recoveries", str(len(recs))),
                    ("Total Recovered", format_inr(tot_rec)),
                ]
                numeric = frozenset({6})

            else:  # PENDING_APPROVAL
                revs = self._revisions.list_revisions(conn, employee_id=employee_id, department_id=department_id, status="Pending")
                advs = self._advances.list_advances(conn, employee_id=employee_id, department_id=department_id, status="Pending")
                headers = ["Type", "Ref No", "Emp ID", "Employee Name", "Department", "Date", "Amount / Increment (₹)", "Reason"]
                rows, ex_rows = [], []
                for r in revs:
                    rows.append([
                        "Salary Revision", r.revision_code, r.emp_code, r.employee_name, r.department_name,
                        r.effective_date, format_inr(r.increment_amount_paise, with_symbol=False), r.reason,
                    ])
                    ex_rows.append([
                        "Salary Revision", r.revision_code, r.emp_code, r.employee_name, r.department_name,
                        r.effective_date, paise_to_rupees_float(r.increment_amount_paise), r.reason,
                    ])
                for a in advs:
                    rows.append([
                        "Advance Request", a.advance_number, a.emp_code, a.employee_name, a.department_name,
                        a.advance_date, format_inr(a.amount_paise, with_symbol=False), a.reason,
                    ])
                    ex_rows.append([
                        "Advance Request", a.advance_number, a.emp_code, a.employee_name, a.department_name,
                        a.advance_date, paise_to_rupees_float(a.amount_paise), a.reason,
                    ])
                summary = [
                    ("Pending Revisions", str(len(revs))),
                    ("Pending Advances", str(len(advs))),
                    ("Total Pending", str(len(revs) + len(advs))),
                ]
                numeric = frozenset({6})

        return TabularReportData(
            report_key=report_key,
            title=title,
            subtitle=f"{get_display_company_name(self._db)} — Phase 3 {grp} Report",
            generated_at=generated_at,
            filter_summary=filter_summary,
            headers=headers,
            rows=rows,
            numeric_cols=numeric,
            summary_pairs=summary,
            excel_rows=ex_rows,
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
        ws.title = "Report"
        navy_fill = PatternFill("solid", fgColor="0F172A")
        accent_fill = PatternFill("solid", fgColor="1E3A8A")
        sub_fill = PatternFill("solid", fgColor="EFF6FF")
        zebra_fill = PatternFill("solid", fgColor="F8FAFC")
        thin_side = Side(style="thin", color="CBD5E1")
        border = Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)

        col_count = len(report.headers)
        last_col = get_column_letter(col_count)
        ws.merge_cells(f"A1:{last_col}1")
        ws["A1"] = f"{get_display_company_name(self._db).upper()} — {report.title.upper()}"
        ws["A1"].font = Font(name="Calibri", size=14, bold=True, color="FFFFFF")
        ws["A1"].fill = navy_fill
        ws["A1"].alignment = Alignment(horizontal="left", vertical="center", indent=1)
        ws.row_dimensions[1].height = 28

        summary_txt = "   |   ".join(f"{k}: {v}" for k, v in report.summary_pairs)
        ws.merge_cells(f"A2:{last_col}2")
        ws["A2"] = f"Generated: {report.generated_at}   |   Filter: {report.filter_summary}   |   {summary_txt}"
        ws["A2"].font = Font(name="Calibri", size=10, color="1E3A8A")
        ws["A2"].fill = sub_fill
        ws["A2"].alignment = Alignment(horizontal="left", vertical="center", indent=1)
        ws.row_dimensions[2].height = 20

        hdr_row = 4
        for idx, h in enumerate(report.headers, start=1):
            c = ws.cell(row=hdr_row, column=idx, value=h)
            c.font = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
            c.fill = accent_fill
            c.border = border
            c.alignment = Alignment(
                horizontal="right" if (idx - 1) in report.numeric_cols else "left",
                vertical="center",
            )
        ws.row_dimensions[hdr_row].height = 22

        src_rows = report.excel_rows if report.excel_rows else report.rows
        for r_idx, row_vals in enumerate(src_rows):
            r = hdr_row + 1 + r_idx
            fill = zebra_fill if r_idx % 2 == 1 else None
            for c_idx, val in enumerate(row_vals, start=1):
                c = ws.cell(row=r, column=c_idx, value=val)
                c.font = Font(name="Calibri", size=10, color="0F172A")
                c.border = border
                if fill:
                    c.fill = fill
                if (c_idx - 1) in report.numeric_cols:
                    c.alignment = Alignment(horizontal="right", vertical="center")
                    if isinstance(val, float):
                        c.number_format = "#,##0.00"
                else:
                    c.alignment = Alignment(horizontal="left", vertical="center")
            ws.row_dimensions[r].height = 18

        for c_idx, h in enumerate(report.headers, start=1):
            max_len = len(str(h))
            for r_vals in report.rows[:200]:
                if c_idx - 1 < len(r_vals):
                    max_len = max(max_len, len(str(r_vals[c_idx - 1])))
            ws.column_dimensions[get_column_letter(c_idx)].width = min(max(max_len + 3, 12), 40)

        ws.freeze_panes = f"A{hdr_row + 1}"
        ws.auto_filter.ref = f"A{hdr_row}:{last_col}{max(hdr_row, hdr_row + len(src_rows))}"

        wb.save(str(dest))
        self._audit.log_standalone(
            action="REPORT_EXPORTED_EXCEL",
            actor_user_id=actor.user.id,
            actor_username=actor.user.username,
            entity_type="report",
            entity_id=report.report_key,
            status="SUCCESS",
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
        title_style = ParagraphStyle("P3Title", parent=styles["Heading1"], fontName="Helvetica-Bold", fontSize=14, textColor=colors.HexColor("#0F172A"), spaceAfter=2)
        meta_style = ParagraphStyle("P3Meta", parent=styles["Normal"], fontName="Helvetica", fontSize=8, textColor=colors.HexColor("#475569"), spaceAfter=8)
        hdr_style = ParagraphStyle("P3Hdr", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=7, leading=9, textColor=colors.white)
        cell_style = ParagraphStyle("P3Cell", parent=styles["Normal"], fontName="Helvetica", fontSize=7, leading=9, textColor=colors.HexColor("#0F172A"))
        num_style = ParagraphStyle("P3Num", parent=cell_style, alignment=2)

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
                    Paragraph(
                        html.escape(val),
                        num_style if idx in report.numeric_cols else cell_style,
                    )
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
                    ("LEFTPADDING", (0, 0), (-1, -1), 3),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 3),
                    ("TOPPADDING", (0, 0), (-1, -1), 3),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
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
            status="SUCCESS",
            details={"file_path": str(dest.resolve()), "row_count": len(report.rows)},
        )
        return dest

    def render_printable_html(
        self,
        session: SessionContext | None,
        report: TabularReportData,
    ) -> str:
        require_permission(session, Permission.SALARY_VIEW)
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
            th {{ background: #0f172a; color: #fff; padding: 5px; font-size: 7.5pt; border: 1px solid #cbd5e1; }}
            td {{ padding: 4px 5px; font-size: 7.5pt; border: 1px solid #cbd5e1; }}
        </style></head><body>
            <h1>{html.escape(get_display_company_name(self._db))} — {html.escape(report.title)}</h1>
            <div class="meta">Generated: {html.escape(report.generated_at)} | Filter: {html.escape(report.filter_summary)} | {summary_html}</div>
            <table><thead><tr>{headers_html}</tr></thead><tbody>{body_html}</tbody></table>
        </body></html>
        """
