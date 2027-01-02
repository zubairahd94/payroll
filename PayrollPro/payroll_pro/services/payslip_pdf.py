"""ReportLab A4 / Letter PDF generator for individual and combined multi-employee payslips."""

from __future__ import annotations

from datetime import date, datetime
import html
from pathlib import Path
from typing import Sequence

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, LETTER
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Image, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from payroll_pro.models import Employee, PayrollRecord, PayrollRun, PayslipSettings
from payroll_pro.money import format_inr
from payroll_pro.number_words import paise_to_words
from payroll_pro.services.attendance_engine import format_minutes_hhmm


def _money_str(paise: int, symbol: str) -> str:
    plain = format_inr(paise, with_symbol=False)
    sym = symbol.strip() or "₹"
    # ReportLab built-in Helvetica lacks the Unicode ₹ glyph; render "Rs." cleanly in PDFs
    if sym == "₹":
        sym = "Rs. "
    else:
        sym = f"{sym} "
    return f"-{sym}{plain[1:]}" if plain.startswith("-") else f"{sym}{plain}"


def _build_payslip_flowables(
    *,
    settings: PayslipSettings,
    rec: PayrollRecord,
    run: PayrollRun,
    employee: Employee | None,
    payslip_code: str,
    version: int,
    generated_at_str: str,
    content_width: float,
) -> list:
    styles = getSampleStyleSheet()
    navy = colors.HexColor("#0F172A")
    slate = colors.HexColor("#475569")
    border_col = colors.HexColor("#CBD5E1")
    bg_soft = colors.HexColor("#F8FAFC")
    accent_bg = colors.HexColor("#EFF6FF")

    co_title = ParagraphStyle("PSCo", parent=styles["Heading1"], fontName="Helvetica-Bold", fontSize=15, leading=18, textColor=navy)
    co_sub = ParagraphStyle("PSCoSub", parent=styles["Normal"], fontName="Helvetica", fontSize=8.5, leading=11, textColor=slate)
    slip_title = ParagraphStyle("PSTitle", parent=styles["Heading2"], fontName="Helvetica-Bold", fontSize=11, leading=14, textColor=colors.white, alignment=1)
    lbl_s = ParagraphStyle("PSLbl", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=8, leading=10, textColor=slate)
    val_s = ParagraphStyle("PSVal", parent=styles["Normal"], fontName="Helvetica", fontSize=8.5, leading=10.5, textColor=navy)
    num_s = ParagraphStyle("PSNum", parent=val_s, alignment=2)
    num_b = ParagraphStyle("PSNumB", parent=num_s, fontName="Helvetica-Bold")
    lbl_b = ParagraphStyle("PSLblB", parent=val_s, fontName="Helvetica-Bold")
    foot_s = ParagraphStyle("PSFoot", parent=styles["Normal"], fontName="Helvetica", fontSize=7.5, leading=10, textColor=slate, alignment=1)

    story: list = []

    # 1. Company Header (with optional logo)
    logo_cell: object = Paragraph("", co_sub)
    logo_p = Path(settings.company_logo_path) if settings.company_logo_path else None
    if logo_p and logo_p.is_file():
        try:
            logo_cell = Image(str(logo_p), width=22 * mm, height=22 * mm, kind="proportional")
        except Exception:
            logo_cell = Paragraph("", co_sub)

    contact_parts = []
    if settings.company_phone:
        contact_parts.append(f"Phone: {html.escape(settings.company_phone)}")
    if settings.company_email:
        contact_parts.append(f"Email: {html.escape(settings.company_email)}")
    co_lines = [f"<b>{html.escape(settings.company_name)}</b>"]
    if settings.company_address:
        co_lines.append(html.escape(settings.company_address))
    if contact_parts:
        co_lines.append("  |  ".join(contact_parts))
    co_para = Paragraph("<br/>".join(co_lines), co_sub)

    meta_para = Paragraph(
        f"<b>Payslip No:</b> {html.escape(payslip_code)}<br/>"
        f"<b>Version:</b> v{version}<br/>"
        f"<b>Generated:</b> {html.escape(generated_at_str)}",
        ParagraphStyle("PSMeta", parent=co_sub, alignment=2, fontSize=7.5, leading=10),
    )

    has_logo = bool(logo_p and logo_p.is_file() and not isinstance(logo_cell, Paragraph))
    if has_logo:
        hdr_tbl = Table(
            [[logo_cell, co_para, meta_para]],
            colWidths=[25 * mm, content_width - 77 * mm, 52 * mm],
        )
        hdr_style = [
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("LEFTPADDING", (0, 0), (0, 0), 0),
            ("RIGHTPADDING", (-1, 0), (-1, 0), 0),
            ("LEFTPADDING", (1, 0), (-1, 0), 4),
            ("RIGHTPADDING", (0, 0), (-2, 0), 4),
            ("TOPPADDING", (0, 0), (-1, -1), 2),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ]
    else:
        hdr_tbl = Table(
            [[co_para, meta_para]],
            colWidths=[content_width - 52 * mm, 52 * mm],
        )
        hdr_style = [
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("LEFTPADDING", (0, 0), (0, 0), 0),
            ("RIGHTPADDING", (1, 0), (1, 0), 0),
            ("TOPPADDING", (0, 0), (-1, -1), 2),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ]
    hdr_tbl.setStyle(TableStyle(hdr_style))
    story.append(hdr_tbl)

    # Banner
    period_label = date(rec.period_year, rec.period_month, 1).strftime("%B %Y")
    banner_tbl = Table(
        [[Paragraph(f"{html.escape(settings.payslip_title)} — {html.escape(period_label)}", slip_title)]],
        colWidths=[content_width],
    )
    banner_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), navy),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    story.append(banner_tbl)
    story.append(Spacer(1, 3 * mm))

    # 2. Employee Details Grid
    doj = employee.date_of_joining if employee else "—"
    pay_date = rec.payment_date or run.payment_date or "Pending"
    pay_mode = rec.payment_mode_name or run.payment_mode_name or "—"
    emp_rows = [
        [Paragraph("Employee ID", lbl_s), Paragraph(html.escape(rec.emp_code), val_s),
         Paragraph("Payroll Month", lbl_s), Paragraph(html.escape(period_label), val_s)],
        [Paragraph("Employee Name", lbl_s), Paragraph(html.escape(rec.employee_name), val_s),
         Paragraph("Payroll Year", lbl_s), Paragraph(str(rec.period_year), val_s)],
        [Paragraph("Department", lbl_s), Paragraph(html.escape(rec.department_name), val_s),
         Paragraph("Payment Date", lbl_s), Paragraph(html.escape(pay_date), val_s)],
        [Paragraph("Designation", lbl_s), Paragraph(html.escape(rec.designation), val_s),
         Paragraph("Payment Mode", lbl_s), Paragraph(html.escape(pay_mode), val_s)],
        [Paragraph("Date of Joining", lbl_s), Paragraph(html.escape(doj), val_s),
         Paragraph("Category / Run", lbl_s), Paragraph(f"{html.escape(rec.category_name)} / {html.escape(run.run_code)}", val_s)],
    ]
    cw = content_width
    emp_tbl = Table(emp_rows, colWidths=[cw * 0.18, cw * 0.32, cw * 0.18, cw * 0.32])
    emp_tbl.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.4, border_col),
        ("BACKGROUND", (0, 0), (0, -1), bg_soft),
        ("BACKGROUND", (2, 0), (2, -1), bg_soft),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    story.append(emp_tbl)
    story.append(Spacer(1, 3 * mm))

    # 3. Attendance Summary Grid
    att_hdr = ["Calendar Days", "Working Days", "Present Days", "Paid Leave", "Weekly Offs", "Holidays", "LOP Days", "OT Hours"]
    att_vals = [
        str(rec.calendar_days), rec.scheduled_working_days, rec.present_days,
        rec.paid_leave_days, rec.weekly_off_days, rec.holiday_days,
        rec.lop_days, format_minutes_hhmm(rec.overtime_minutes),
    ]
    att_tbl = Table(
        [
            [Paragraph(h, ParagraphStyle("PSAH", parent=lbl_s, alignment=1, fontSize=7.2)) for h in att_hdr],
            [Paragraph(v, ParagraphStyle("PSAV", parent=val_s, alignment=1, fontName="Helvetica-Bold")) for v in att_vals],
        ],
        colWidths=[cw / 8.0] * 8,
    )
    att_tbl.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.4, border_col),
        ("BACKGROUND", (0, 0), (-1, 0), bg_soft),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    story.append(att_tbl)
    story.append(Spacer(1, 3.5 * mm))

    # 4. Earnings vs Deductions Side-by-Side
    sym = settings.currency_symbol
    earnings = [
        ("Basic Salary", rec.basic_paise),
        ("House Rent Allowance (HRA)", rec.hra_paise),
        ("Conveyance Allowance", rec.conveyance_paise),
        ("Special Allowance", rec.special_allowance_paise),
        ("Other Allowances", rec.other_allowance_paise),
        ("Overtime", rec.overtime_paise),
        ("Other Earnings", rec.other_earnings_paise),
    ]
    deductions = [
        ("Provident Fund (PF)", rec.employee_pf_paise),
        ("ESI", rec.employee_esi_paise),
        ("Professional Tax", rec.employee_pt_paise),
        ("LOP Deduction", rec.lop_deduction_paise),
        ("Advance Recovery", rec.advance_recovery_paise),
        ("Other Deductions", rec.other_deductions_paise),
        ("", None),
    ]

    ed_rows = [[
        Paragraph("EARNINGS", ParagraphStyle("EDH1", parent=lbl_b, textColor=colors.white)),
        Paragraph("AMOUNT", ParagraphStyle("EDH2", parent=lbl_b, textColor=colors.white, alignment=2)),
        Paragraph("DEDUCTIONS", ParagraphStyle("EDH3", parent=lbl_b, textColor=colors.white)),
        Paragraph("AMOUNT", ParagraphStyle("EDH4", parent=lbl_b, textColor=colors.white, alignment=2)),
    ]]
    for (el, ea), (dl, da) in zip(earnings, deductions):
        ed_rows.append([
            Paragraph(html.escape(el), val_s),
            Paragraph(_money_str(ea, sym), num_s),
            Paragraph(html.escape(dl), val_s),
            Paragraph(_money_str(da, sym) if da is not None else "", num_s),
        ])
    ed_rows.append([
        Paragraph("Gross Earnings", lbl_b),
        Paragraph(_money_str(rec.gross_earnings_paise, sym), num_b),
        Paragraph("Total Deductions", lbl_b),
        Paragraph(_money_str(rec.total_deductions_paise, sym), num_b),
    ])

    ed_tbl = Table(ed_rows, colWidths=[cw * 0.33, cw * 0.17, cw * 0.33, cw * 0.17])
    ed_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), navy),
        ("GRID", (0, 0), (-1, -1), 0.4, border_col),
        ("ROWBACKGROUNDS", (0, 1), (-1, -2), [colors.white, bg_soft]),
        ("BACKGROUND", (0, -1), (-1, -1), bg_soft),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 4.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4.5),
    ]))
    story.append(ed_tbl)
    story.append(Spacer(1, 3 * mm))

    # 5. Net Salary Summary & Amount in Words
    net_words = paise_to_words(rec.net_salary_paise)
    rnd_note = f"  (includes rounding: {_money_str(rec.rounding_diff_paise, sym)})" if rec.rounding_diff_paise else ""
    net_tbl = Table(
        [
            [
                Paragraph(f"<b>Net Salary Payable{html.escape(rnd_note)}</b>", ParagraphStyle("NetL", parent=val_s, fontSize=10, textColor=navy)),
                Paragraph(f"<b>{_money_str(rec.net_salary_paise, sym)}</b>", ParagraphStyle("NetV", parent=num_b, fontSize=12, textColor=navy)),
            ],
            [
                Paragraph(f"<b>In Words:</b> {html.escape(net_words)}", ParagraphStyle("NetW", parent=val_s, fontSize=8.5, textColor=slate)),
                Paragraph("", val_s),
            ],
        ],
        colWidths=[cw * 0.65, cw * 0.35],
    )
    net_tbl.setStyle(TableStyle([
        ("SPAN", (0, 1), (1, 1)),
        ("BACKGROUND", (0, 0), (-1, -1), accent_bg),
        ("BOX", (0, 0), (-1, -1), 0.8, colors.HexColor("#93C5FD")),
        ("LINEBELOW", (0, 0), (-1, 0), 0.4, colors.HexColor("#BFDBFE")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    story.append(net_tbl)

    # Optional separate Employer Contribution note
    if settings.show_employer_contrib and (rec.employer_pf_paise or rec.employer_esi_paise or rec.employer_pt_paise):
        story.append(Spacer(1, 2.5 * mm))
        er_txt = (
            f"<b>Employer Contributions (Separate — not deducted from Net Salary):</b>  "
            f"Employer PF: {_money_str(rec.employer_pf_paise, sym)}  |  "
            f"Employer ESI: {_money_str(rec.employer_esi_paise, sym)}  |  "
            f"Employer PT: {_money_str(rec.employer_pt_paise, sym)}"
        )
        er_tbl = Table([[Paragraph(er_txt, ParagraphStyle("ErNote", parent=val_s, fontSize=7.5, textColor=slate))]], colWidths=[cw])
        er_tbl.setStyle(TableStyle([
            ("BOX", (0, 0), (-1, -1), 0.4, border_col),
            ("BACKGROUND", (0, 0), (-1, -1), bg_soft),
            ("LEFTPADDING", (0, 0), (-1, -1), 6),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ]))
        story.append(er_tbl)

    # 6. Authorized Signatory Block
    story.append(Spacer(1, 14 * mm))
    sig_name = html.escape(settings.signatory_name) if settings.signatory_name else "&nbsp;"
    sig_desig = html.escape(settings.signatory_designation or "Authorized Signatory")
    sig_tbl = Table(
        [
            [
                Paragraph("Employee Signature", ParagraphStyle("SigL", parent=lbl_s, alignment=0)),
                Paragraph(f"For {html.escape(settings.company_name)}", ParagraphStyle("SigR", parent=lbl_s, alignment=2)),
            ],
            [Paragraph("", val_s), Paragraph(f"<b>{sig_name}</b><br/>{sig_desig}", ParagraphStyle("SigR2", parent=val_s, alignment=2))],
        ],
        colWidths=[cw * 0.5, cw * 0.5],
    )
    sig_tbl.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "BOTTOM"),
        ("TOPPADDING", (0, 1), (-1, 1), 16),
    ]))
    story.append(sig_tbl)

    if settings.footer_text:
        story.append(Spacer(1, 8 * mm))
        story.append(Paragraph(html.escape(settings.footer_text), foot_s))

    return story


def render_payslip_pdf(
    output_path: Path,
    *,
    settings: PayslipSettings,
    entries: Sequence[tuple[PayrollRecord, PayrollRun, Employee | None, str, int]],
) -> Path:
    """Render one or multiple payslips (one per page) into output_path using ReportLab."""
    dest = Path(output_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    psize = LETTER if settings.paper_size == "LETTER" else A4
    margin_x = 14 * mm
    margin_y = 14 * mm
    content_w = psize[0] - (2 * margin_x)
    gen_str = datetime.now().strftime("%d %b %Y, %I:%M %p")

    doc = SimpleDocTemplate(
        str(dest),
        pagesize=psize,
        leftMargin=margin_x,
        rightMargin=margin_x,
        topMargin=margin_y,
        bottomMargin=margin_y,
        title=f"{settings.company_name} - {settings.payslip_title}",
    )
    story: list = []
    for idx, (rec, run, emp, ps_code, version) in enumerate(entries):
        if idx > 0:
            story.append(PageBreak())
        story.extend(
            _build_payslip_flowables(
                settings=settings, rec=rec, run=run, employee=emp,
                payslip_code=ps_code, version=version,
                generated_at_str=gen_str, content_width=content_w,
            )
        )
    doc.build(story)
    return dest


def render_payslip_preview_html(
    *,
    settings: PayslipSettings,
    rec: PayrollRecord,
    run: PayrollRun,
    employee: Employee | None,
    payslip_code: str = "PREVIEW",
    version: int = 1,
) -> str:
    """Build clean HTML preview matching the PDF layout for Qt preview & direct printing."""
    sym = settings.currency_symbol or "₹"
    period_label = date(rec.period_year, rec.period_month, 1).strftime("%B %Y")
    doj = employee.date_of_joining if employee else "—"
    pay_date = rec.payment_date or run.payment_date or "Pending"
    pay_mode = rec.payment_mode_name or run.payment_mode_name or "—"
    net_words = paise_to_words(rec.net_salary_paise)
    er_html = ""
    if settings.show_employer_contrib and (rec.employer_pf_paise or rec.employer_esi_paise or rec.employer_pt_paise):
        er_html = (
            f"<div class='er'><b>Employer Contributions (Separate):</b> "
            f"PF: {html.escape(format_inr(rec.employer_pf_paise))} &nbsp;|&nbsp; "
            f"ESI: {html.escape(format_inr(rec.employer_esi_paise))} &nbsp;|&nbsp; "
            f"PT: {html.escape(format_inr(rec.employer_pt_paise))}</div>"
        )
    return f"""
    <html><head><style>
        body {{ font-family: Arial, sans-serif; color:#0f172a; font-size:9pt; margin:12px; }}
        .co {{ font-size:14pt; font-weight:bold; }}
        .sub {{ color:#475569; font-size:8pt; }}
        .bar {{ background:#0f172a; color:#fff; text-align:center; font-weight:bold; padding:6px; margin:8px 0; }}
        table {{ width:100%; border-collapse:collapse; margin-bottom:8px; }}
        th, td {{ border:1px solid #cbd5e1; padding:4px 6px; font-size:8.2pt; }}
        th {{ background:#0f172a; color:#fff; text-align:left; }}
        .lbl {{ background:#f8fafc; font-weight:bold; color:#475569; width:18%; }}
        .num {{ text-align:right; }}
        .net {{ background:#eff6ff; border:1px solid #93c5fd; padding:8px; margin-top:6px; }}
        .er {{ background:#f8fafc; border:1px solid #cbd5e1; padding:5px 8px; font-size:7.6pt; color:#475569; margin-top:6px; }}
        .foot {{ text-align:center; color:#64748b; font-size:7.5pt; margin-top:16px; }}
    </style></head><body>
        <table style="border:none;"><tr>
            <td style="border:none;"><div class="co">{html.escape(settings.company_name)}</div>
            <div class="sub">{html.escape(settings.company_address)} {(' | ' + html.escape(settings.company_phone)) if settings.company_phone else ''} {(' | ' + html.escape(settings.company_email)) if settings.company_email else ''}</div></td>
            <td style="border:none;text-align:right;" class="sub"><b>{html.escape(payslip_code)}</b> (v{version})</td>
        </tr></table>
        <div class="bar">{html.escape(settings.payslip_title)} — {html.escape(period_label)}</div>
        <table>
            <tr><td class="lbl">Employee ID</td><td>{html.escape(rec.emp_code)}</td><td class="lbl">Period</td><td>{html.escape(period_label)}</td></tr>
            <tr><td class="lbl">Name</td><td>{html.escape(rec.employee_name)}</td><td class="lbl">Payment Date</td><td>{html.escape(pay_date)}</td></tr>
            <tr><td class="lbl">Department</td><td>{html.escape(rec.department_name)}</td><td class="lbl">Payment Mode</td><td>{html.escape(pay_mode)}</td></tr>
            <tr><td class="lbl">Designation</td><td>{html.escape(rec.designation)}</td><td class="lbl">Date of Joining</td><td>{html.escape(doj)}</td></tr>
        </table>
        <table>
            <tr style="background:#f8fafc;"><th>Cal Days</th><th>Work Days</th><th>Present</th><th>Paid Leave</th><th>WO</th><th>Holidays</th><th>LOP</th><th>OT Hrs</th></tr>
            <tr>
                <td class="num">{rec.calendar_days}</td><td class="num">{rec.scheduled_working_days}</td>
                <td class="num">{rec.present_days}</td><td class="num">{rec.paid_leave_days}</td>
                <td class="num">{rec.weekly_off_days}</td><td class="num">{rec.holiday_days}</td>
                <td class="num">{rec.lop_days}</td><td class="num">{format_minutes_hhmm(rec.overtime_minutes)}</td>
            </tr>
        </table>
        <table>
            <tr><th>Earnings</th><th class="num">Amount ({html.escape(sym)})</th><th>Deductions</th><th class="num">Amount ({html.escape(sym)})</th></tr>
            <tr><td>Basic Salary</td><td class="num">{format_inr(rec.basic_paise, with_symbol=False)}</td><td>PF</td><td class="num">{format_inr(rec.employee_pf_paise, with_symbol=False)}</td></tr>
            <tr><td>HRA</td><td class="num">{format_inr(rec.hra_paise, with_symbol=False)}</td><td>ESI</td><td class="num">{format_inr(rec.employee_esi_paise, with_symbol=False)}</td></tr>
            <tr><td>Conveyance</td><td class="num">{format_inr(rec.conveyance_paise, with_symbol=False)}</td><td>Professional Tax</td><td class="num">{format_inr(rec.employee_pt_paise, with_symbol=False)}</td></tr>
            <tr><td>Special Allowance</td><td class="num">{format_inr(rec.special_allowance_paise, with_symbol=False)}</td><td>LOP Deduction</td><td class="num">{format_inr(rec.lop_deduction_paise, with_symbol=False)}</td></tr>
            <tr><td>Other Allowances</td><td class="num">{format_inr(rec.other_allowance_paise, with_symbol=False)}</td><td>Advance Recovery</td><td class="num">{format_inr(rec.advance_recovery_paise, with_symbol=False)}</td></tr>
            <tr><td>Overtime</td><td class="num">{format_inr(rec.overtime_paise, with_symbol=False)}</td><td>Other Deductions</td><td class="num">{format_inr(rec.other_deductions_paise, with_symbol=False)}</td></tr>
            <tr><td>Other Earnings</td><td class="num">{format_inr(rec.other_earnings_paise, with_symbol=False)}</td><td></td><td></td></tr>
            <tr style="background:#f8fafc;font-weight:bold;">
                <td>Gross Earnings</td><td class="num">{format_inr(rec.gross_earnings_paise)}</td>
                <td>Total Deductions</td><td class="num">{format_inr(rec.total_deductions_paise)}</td>
            </tr>
        </table>
        <div class="net"><b>Net Salary Payable: {format_inr(rec.net_salary_paise)}</b><br/>
        <span class="sub"><b>In Words:</b> {html.escape(net_words)}</span></div>
        {er_html}
        <table style="border:none;margin-top:24px;"><tr>
            <td style="border:none;"><b>Employee Signature</b></td>
            <td style="border:none;text-align:right;"><b>For {html.escape(settings.company_name)}</b><br/>{html.escape(settings.signatory_name)}<br/>{html.escape(settings.signatory_designation)}</td>
        </tr></table>
        <div class="foot">{html.escape(settings.footer_text)}</div>
    </body></html>
    """
