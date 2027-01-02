"""Phase 2 Employee Reporting service with Excel (.xlsx), PDF (.pdf), and HTML print output."""

from __future__ import annotations

import html
from collections import defaultdict
from datetime import datetime
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from payroll_pro.company_info import get_display_company_name
from payroll_pro.database.connection import DatabaseManager
from payroll_pro.database.repositories_phase2 import (
    CategoryRepository,
    DepartmentRepository,
    EmployeeRepository,
)
from payroll_pro.exceptions import ValidationError
from payroll_pro.models import Employee, EmployeeReportData, SessionContext
from payroll_pro.security.permissions import Permission, require_permission
from payroll_pro.services.audit_service import AuditService


class ReportKey:
    MASTER = "employee_master"
    BY_DEPARTMENT = "department_wise"
    BY_CATEGORY = "category_wise"
    ACTIVE = "active_employees"
    INACTIVE = "inactive_employees"


REPORT_DEFINITIONS: tuple[tuple[str, str], ...] = (
    (ReportKey.MASTER, "Employee Master Report"),
    (ReportKey.BY_DEPARTMENT, "Department-wise Employee Report"),
    (ReportKey.BY_CATEGORY, "Category-wise Employee Report"),
    (ReportKey.ACTIVE, "Active Employee Report"),
    (ReportKey.INACTIVE, "Inactive Employee Report"),
)

_REPORT_HEADERS = [
    "Emp ID",
    "Employee Name",
    "Gender",
    "DOB",
    "Joining Date",
    "Department",
    "Designation",
    "Category",
    "Mobile",
    "Status",
]


def _employee_row(emp: Employee) -> list[str]:
    return [
        emp.emp_code,
        emp.full_name,
        emp.gender,
        emp.date_of_birth,
        emp.date_of_joining,
        emp.department_name,
        emp.designation,
        emp.category_name,
        emp.mobile_number or "—",
        emp.status_label,
    ]


def _group_employees(
    employees: list[Employee], attr: str
) -> list[tuple[str, int, int, int]]:
    buckets: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0])
    for emp in employees:
        key = str(getattr(emp, attr))
        buckets[key][0] += 1
        if emp.is_active:
            buckets[key][1] += 1
        else:
            buckets[key][2] += 1
    return [
        (name, vals[0], vals[1], vals[2])
        for name, vals in sorted(buckets.items(), key=lambda kv: kv[0].lower())
    ]


class ReportService:
    """Generates Phase 2 employee master reports and Excel/PDF/print outputs."""

    def __init__(
        self,
        db: DatabaseManager,
        audit_service: AuditService,
        employee_repo: EmployeeRepository | None = None,
        department_repo: DepartmentRepository | None = None,
        category_repo: CategoryRepository | None = None,
    ) -> None:
        self._db = db
        self._audit = audit_service
        self._employees = employee_repo or EmployeeRepository()
        self._departments = department_repo or DepartmentRepository()
        self._categories = category_repo or CategoryRepository()

    def build_report(
        self,
        session: SessionContext | None,
        report_key: str,
        *,
        department_id: int | None = None,
        category_id: int | None = None,
    ) -> EmployeeReportData:
        require_permission(session, Permission.EMPLOYEES_VIEW)
        titles = dict(REPORT_DEFINITIONS)
        if report_key not in titles:
            raise ValidationError(f"Unknown report type: '{report_key}'.")

        is_active_filter: bool | None = None
        order_by = "code"
        if report_key == ReportKey.ACTIVE:
            is_active_filter = True
        elif report_key == ReportKey.INACTIVE:
            is_active_filter = False
        elif report_key == ReportKey.BY_DEPARTMENT:
            order_by = "department"
        elif report_key == ReportKey.BY_CATEGORY:
            order_by = "category"

        filters: list[str] = []
        with self._db.connection() as conn:
            if department_id is not None:
                dept = self._departments.get_by_id(conn, department_id)
                if dept:
                    filters.append(f"Department: {dept.name}")
            if category_id is not None:
                cat = self._categories.get_by_id(conn, category_id)
                if cat:
                    filters.append(f"Category: {cat.name}")
            if is_active_filter is True:
                filters.append("Status: Active")
            elif is_active_filter is False:
                filters.append("Status: Inactive")

            employees = self._employees.list_for_report(
                conn,
                department_id=department_id,
                category_id=category_id,
                is_active=is_active_filter,
                order_by=order_by,
            )

        group_counts: list[tuple[str, int, int, int]] = []
        if report_key == ReportKey.BY_DEPARTMENT:
            group_counts = _group_employees(employees, "department_name")
        elif report_key == ReportKey.BY_CATEGORY:
            group_counts = _group_employees(employees, "category_name")

        active_count = sum(1 for e in employees if e.is_active)
        inactive_count = len(employees) - active_count
        generated_at = datetime.now().strftime("%d %b %Y, %I:%M %p")

        return EmployeeReportData(
            report_key=report_key,
            title=titles[report_key],
            subtitle=f"{get_display_company_name(self._db)} — Phase 2 Employee Report",
            generated_at=generated_at,
            filter_summary=" | ".join(filters) if filters else "All records",
            employees=employees,
            group_counts=group_counts,
            total_count=len(employees),
            active_count=active_count,
            inactive_count=inactive_count,
        )

    def export_excel(
        self,
        session: SessionContext | None,
        report: EmployeeReportData,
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
        cell_border = Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)

        col_count = len(_REPORT_HEADERS)
        last_col = get_column_letter(col_count)

        # Company & Title banner
        ws.merge_cells(f"A1:{last_col}1")
        ws["A1"] = f"{get_display_company_name(self._db).upper()} — {report.title.upper()}"
        ws["A1"].font = Font(name="Calibri", size=14, bold=True, color="FFFFFF")
        ws["A1"].fill = navy_fill
        ws["A1"].alignment = Alignment(horizontal="left", vertical="center", indent=1)
        ws.row_dimensions[1].height = 28

        ws.merge_cells(f"A2:{last_col}2")
        ws["A2"] = (
            f"Generated: {report.generated_at}   |   Filter: {report.filter_summary}   |   "
            f"Total: {report.total_count} (Active: {report.active_count}, Inactive: {report.inactive_count})"
        )
        ws["A2"].font = Font(name="Calibri", size=10, color="1E3A8A")
        ws["A2"].fill = sub_fill
        ws["A2"].alignment = Alignment(horizontal="left", vertical="center", indent=1)
        ws.row_dimensions[2].height = 20

        # Header row
        header_row = 4
        for col_idx, header in enumerate(_REPORT_HEADERS, start=1):
            cell = ws.cell(row=header_row, column=col_idx, value=header)
            cell.font = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
            cell.fill = accent_fill
            cell.alignment = Alignment(horizontal="center" if col_idx in (1, 3, 4, 5, 10) else "left", vertical="center")
            cell.border = cell_border
        ws.row_dimensions[header_row].height = 22

        # Data rows
        for idx, emp in enumerate(report.employees):
            r = header_row + 1 + idx
            vals = _employee_row(emp)
            fill = zebra_fill if idx % 2 == 1 else None
            for col_idx, value in enumerate(vals, start=1):
                cell = ws.cell(row=r, column=col_idx, value=value)
                cell.font = Font(name="Calibri", size=10, color="0F172A")
                cell.border = cell_border
                if fill is not None:
                    cell.fill = fill
                cell.alignment = Alignment(
                    horizontal="center" if col_idx in (1, 3, 4, 5, 10) else "left",
                    vertical="center",
                )
            ws.row_dimensions[r].height = 18

        ws.freeze_panes = f"A{header_row + 1}"
        end_row = max(header_row, header_row + len(report.employees))
        ws.auto_filter.ref = f"A{header_row}:{last_col}{end_row}"

        # Column widths
        col_widths = [12, 26, 9, 13, 13, 20, 20, 12, 16, 11]
        for col_idx, width in enumerate(col_widths, start=1):
            ws.column_dimensions[get_column_letter(col_idx)].width = width

        # Optional group summary sheet
        if report.group_counts:
            gs = wb.create_sheet(title="Summary")
            group_label = "Department" if report.report_key == ReportKey.BY_DEPARTMENT else "Category"
            gs.merge_cells("A1:D1")
            gs["A1"] = f"{report.title} — Summary"
            gs["A1"].font = Font(name="Calibri", size=13, bold=True, color="FFFFFF")
            gs["A1"].fill = navy_fill
            gs["A1"].alignment = Alignment(horizontal="left", vertical="center", indent=1)
            gs.row_dimensions[1].height = 26

            for c_idx, h in enumerate([group_label, "Total", "Active", "Inactive"], start=1):
                cell = gs.cell(row=3, column=c_idx, value=h)
                cell.font = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
                cell.fill = accent_fill
                cell.border = cell_border
                cell.alignment = Alignment(horizontal="left" if c_idx == 1 else "center", vertical="center")

            for i, (name, total, active, inactive) in enumerate(report.group_counts):
                r = 4 + i
                for c_idx, val in enumerate([name, total, active, inactive], start=1):
                    cell = gs.cell(row=r, column=c_idx, value=val)
                    cell.border = cell_border
                    cell.alignment = Alignment(horizontal="left" if c_idx == 1 else "center")
            for c_idx, w in enumerate([28, 12, 12, 12], start=1):
                gs.column_dimensions[get_column_letter(c_idx)].width = w

        wb.save(str(dest))
        self._audit.log_standalone(
            action="REPORT_EXPORTED_EXCEL",
            actor_user_id=actor.user.id,
            actor_username=actor.user.username,
            entity_type="report",
            entity_id=report.report_key,
            status="SUCCESS",
            details={
                "file_path": str(dest.resolve()),
                "row_count": report.total_count,
                "filter": report.filter_summary,
            },
        )
        return dest

    def export_pdf(
        self,
        session: SessionContext | None,
        report: EmployeeReportData,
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
            leftMargin=12 * mm,
            rightMargin=12 * mm,
            topMargin=14 * mm,
            bottomMargin=14 * mm,
            title=f"{get_display_company_name(self._db)} - {report.title}",
            author=get_display_company_name(self._db),
        )

        styles = getSampleStyleSheet()
        title_style = ParagraphStyle(
            "PayrollTitle",
            parent=styles["Heading1"],
            fontName="Helvetica-Bold",
            fontSize=15,
            textColor=colors.HexColor("#0F172A"),
            spaceAfter=2,
        )
        meta_style = ParagraphStyle(
            "PayrollMeta",
            parent=styles["Normal"],
            fontName="Helvetica",
            fontSize=8.5,
            textColor=colors.HexColor("#475569"),
            spaceAfter=8,
        )
        cell_style = ParagraphStyle(
            "PayrollCell",
            parent=styles["Normal"],
            fontName="Helvetica",
            fontSize=7.5,
            leading=9.5,
            textColor=colors.HexColor("#0F172A"),
        )
        hdr_style = ParagraphStyle(
            "PayrollHdr",
            parent=styles["Normal"],
            fontName="Helvetica-Bold",
            fontSize=7.5,
            leading=9.5,
            textColor=colors.white,
        )

        story = [
            Paragraph(f"{html.escape(get_display_company_name(self._db))} — {html.escape(report.title)}", title_style),
            Paragraph(
                f"Generated: {html.escape(report.generated_at)} &nbsp;|&nbsp; "
                f"Filter: {html.escape(report.filter_summary)} &nbsp;|&nbsp; "
                f"Total: <b>{report.total_count}</b> "
                f"(Active: {report.active_count}, Inactive: {report.inactive_count})",
                meta_style,
            ),
        ]

        if report.group_counts:
            group_label = "Department" if report.report_key == ReportKey.BY_DEPARTMENT else "Category"
            summary_rows = [[group_label, "Total", "Active", "Inactive"]]
            for name, total, active, inactive in report.group_counts:
                summary_rows.append([name, str(total), str(active), str(inactive)])
            st = Table(summary_rows, colWidths=[70 * mm, 24 * mm, 24 * mm, 24 * mm], hAlign="LEFT")
            st.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E3A8A")),
                        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                        ("FONTSIZE", (0, 0), (-1, -1), 8),
                        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
                        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
                        ("ALIGN", (1, 0), (-1, -1), "CENTER"),
                        ("TOPPADDING", (0, 0), (-1, -1), 3),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                    ]
                )
            )
            story.append(st)
            story.append(Spacer(1, 5 * mm))

        data = [[Paragraph(html.escape(h), hdr_style) for h in _REPORT_HEADERS]]
        if report.employees:
            for emp in report.employees:
                data.append([Paragraph(html.escape(val), cell_style) for val in _employee_row(emp)])
        else:
            data.append(
                [Paragraph("No matching employee records found.", cell_style)]
                + [Paragraph("", cell_style) for _ in range(len(_REPORT_HEADERS) - 1)]
            )

        col_widths = [
            20 * mm,  # Emp ID
            44 * mm,  # Name
            14 * mm,  # Gender
            20 * mm,  # DOB
            22 * mm,  # DOJ
            36 * mm,  # Department
            37 * mm,  # Designation
            20 * mm,  # Category
            27 * mm,  # Mobile
            17 * mm,  # Status
        ]
        # Pad/trim to fit printable width (~273mm on landscape A4)
        col_widths[-1] += 16 * mm

        table = Table(data, colWidths=col_widths, repeatRows=1)
        table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F172A")),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#CBD5E1")),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
                    ("LEFTPADDING", (0, 0), (-1, -1), 4),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        if not report.employees:
            table.setStyle(TableStyle([("SPAN", (0, 1), (-1, 1))]))
        story.append(table)

        def _draw_footer(canvas, doc_obj) -> None:
            canvas.saveState()
            canvas.setFont("Helvetica", 7.5)
            canvas.setFillColor(colors.HexColor("#64748B"))
            canvas.drawString(12 * mm, 8 * mm, f"{get_display_company_name(self._db)} — Payroll Pro (Confidential)")
            canvas.drawRightString(
                landscape(A4)[0] - 12 * mm, 8 * mm, f"Page {doc_obj.page}"
            )
            canvas.restoreState()

        doc.build(story, onFirstPage=_draw_footer, onLaterPages=_draw_footer)
        self._audit.log_standalone(
            action="REPORT_EXPORTED_PDF",
            actor_user_id=actor.user.id,
            actor_username=actor.user.username,
            entity_type="report",
            entity_id=report.report_key,
            status="SUCCESS",
            details={
                "file_path": str(dest.resolve()),
                "row_count": report.total_count,
                "filter": report.filter_summary,
            },
        )
        return dest

    def render_printable_html(
        self,
        session: SessionContext | None,
        report: EmployeeReportData,
    ) -> str:
        require_permission(session, Permission.EMPLOYEES_VIEW)
        headers_html = "".join(f"<th>{html.escape(h)}</th>" for h in _REPORT_HEADERS)
        if report.employees:
            body_rows = []
            for idx, emp in enumerate(report.employees):
                bg = "#f8fafc" if idx % 2 else "#ffffff"
                tds = "".join(f"<td>{html.escape(v)}</td>" for v in _employee_row(emp))
                body_rows.append(f'<tr style="background:{bg}">{tds}</tr>')
            body_html = "".join(body_rows)
        else:
            body_html = (
                f'<tr><td colspan="{len(_REPORT_HEADERS)}" style="text-align:center;padding:12px;">'
                "No matching employee records found.</td></tr>"
            )

        summary_html = ""
        if report.group_counts:
            label = "Department" if report.report_key == ReportKey.BY_DEPARTMENT else "Category"
            srows = "".join(
                f"<tr><td>{html.escape(n)}</td><td style='text-align:center'>{t}</td>"
                f"<td style='text-align:center'>{a}</td><td style='text-align:center'>{i}</td></tr>"
                for n, t, a, i in report.group_counts
            )
            summary_html = (
                f"<table class='summary'><thead><tr><th>{label}</th><th>Total</th>"
                f"<th>Active</th><th>Inactive</th></tr></thead><tbody>{srows}</tbody></table>"
            )

        return f"""
        <html>
        <head>
        <style>
            body {{ font-family: Arial, sans-serif; color: #0f172a; font-size: 9pt; }}
            h1 {{ font-size: 15pt; margin: 0 0 4px 0; color: #0f172a; }}
            .meta {{ font-size: 8.5pt; color: #475569; margin-bottom: 10px; }}
            table {{ width: 100%; border-collapse: collapse; margin-top: 8px; }}
            th {{ background: #0f172a; color: #ffffff; padding: 5px 6px; font-size: 8pt; text-align: left; border: 1px solid #cbd5e1; }}
            td {{ padding: 4px 6px; font-size: 8pt; border: 1px solid #cbd5e1; }}
            table.summary {{ width: 50%; margin-bottom: 12px; }}
            table.summary th {{ background: #1e3a8a; }}
        </style>
        </head>
        <body>
            <h1>{html.escape(get_display_company_name(self._db))} — {html.escape(report.title)}</h1>
            <div class="meta">
                Generated: {html.escape(report.generated_at)} &nbsp;|&nbsp;
                Filter: {html.escape(report.filter_summary)} &nbsp;|&nbsp;
                Total: <b>{report.total_count}</b>
                (Active: {report.active_count}, Inactive: {report.inactive_count})
            </div>
            {summary_html}
            <table><thead><tr>{headers_html}</tr></thead><tbody>{body_html}</tbody></table>
        </body>
        </html>
        """
