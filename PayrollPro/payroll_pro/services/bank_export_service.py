"""Phase 6 Bank Details & Configurable Bank Salary Transfer Export service.

SECURITY RULES:
- Raw account numbers are NEVER written to audit logs (only masked ****1234 values).
- Normal UI listings display masked_account_number.
- Export formats are 100% admin-configurable via bank_export_templates (no invented bank upload format).
"""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill

from payroll_pro.database.connection import DatabaseManager
from payroll_pro.database.repositories_phase2 import EmployeeRepository
from payroll_pro.database.repositories_phase6 import (
    BankDetailsRepository,
    BankTemplateRepository,
    SalaryPaymentRepository,
)
from payroll_pro.exceptions import NotFoundError, ValidationError
from payroll_pro.models import (
    BankExportTemplate,
    EmployeeBankDetail,
    SessionContext,
    mask_account_number,
)
from payroll_pro.money import paise_to_rupees_float
from payroll_pro.security.permissions import Permission, require_permission
from payroll_pro.services.audit_service import AuditService
from payroll_pro.time_utils import utc_now_iso

EXPORTABLE_BANK_FIELDS: tuple[tuple[str, str], ...] = (
    ("emp_code", "Employee ID"),
    ("employee_name", "Employee Name"),
    ("department_name", "Department"),
    ("account_holder_name", "Account Holder Name"),
    ("bank_name", "Bank Name"),
    ("account_number", "Account Number"),
    ("ifsc_code", "IFSC Code"),
    ("branch", "Branch"),
    ("net_salary", "Net Salary (₹)"),
    ("payment_reference", "Payment Reference"),
    ("payment_date", "Payment Date"),
    ("period", "Payroll Period"),
)


class BankExportService:
    """Manages employee bank details (masked in views/logs) and configurable Excel/CSV bank transfer exports."""

    def __init__(self, db: DatabaseManager, audit_service: AuditService) -> None:
        self._db = db
        self._audit = audit_service
        self._bank = BankDetailsRepository()
        self._templates = BankTemplateRepository()
        self._payments = SalaryPaymentRepository()
        self._employees = EmployeeRepository()

    def save_bank_detail(
        self,
        session: SessionContext | None,
        *,
        employee_id: int,
        account_holder_name: str,
        bank_name: str,
        account_number: str,
        ifsc_code: str,
        branch: str = "",
    ) -> EmployeeBankDetail:
        actor = require_permission(session, Permission.BANK_DETAILS_MANAGE)
        holder = account_holder_name.strip()
        bank = bank_name.strip()
        acct = account_number.strip().replace(" ", "")
        ifsc = ifsc_code.strip().upper()
        if not holder or not bank:
            raise ValidationError("Account holder name and bank name are required.")
        if len(acct) < 6 or not acct.isalnum():
            raise ValidationError("Account number must be at least 6 alphanumeric characters.")
        if len(ifsc) < 4:
            raise ValidationError("IFSC code must be at least 4 characters.")
        now = utc_now_iso()

        with self._db.transaction() as conn:
            emp = self._employees.get_by_id(conn, employee_id)
            if not emp:
                raise NotFoundError("Employee not found.")
            self._bank.upsert(
                conn,
                employee_id=employee_id,
                account_holder_name=holder,
                bank_name=bank,
                account_number=acct,
                ifsc_code=ifsc,
                branch=branch.strip(),
                updated_by=actor.user.id,
                now=now,
            )
            # NEVER log raw account number or IFSC! Only masked value.
            self._audit.log(
                conn,
                action="BANK_DETAIL_UPDATED",
                actor_user_id=actor.user.id,
                actor_username=actor.user.username,
                entity_type="employee_bank",
                entity_id=emp.emp_code,
                details={"bank_name": bank, "masked_account": mask_account_number(acct)},
            )
            saved = self._bank.get_by_employee(conn, employee_id)
            assert saved is not None
            return saved

    def list_bank_details(self, session: SessionContext | None, *, search: str = "") -> list[EmployeeBankDetail]:
        require_permission(session, Permission.PAYSLIP_VIEW)
        with self._db.connection() as conn:
            return self._bank.list_all(conn, search=search.strip())

    def list_templates(self, session: SessionContext | None) -> list[BankExportTemplate]:
        require_permission(session, Permission.PAYSLIP_VIEW)
        with self._db.connection() as conn:
            return self._templates.list_all(conn)

    def save_template(
        self,
        session: SessionContext | None,
        *,
        template_name: str,
        file_format: str,
        columns: list[tuple[str, str]],
    ) -> BankExportTemplate:
        actor = require_permission(session, Permission.PAYSLIP_SETTINGS_MANAGE)
        name = template_name.strip()
        if not name:
            raise ValidationError("Template name is required.")
        fmt = file_format.strip().upper()
        if fmt not in ("EXCEL", "CSV"):
            raise ValidationError("Format must be EXCEL or CSV.")
        valid_keys = {k for k, _ in EXPORTABLE_BANK_FIELDS}
        clean_cols = [(h.strip(), k.strip()) for h, k in columns if h.strip() and k.strip() in valid_keys]
        if not clean_cols:
            raise ValidationError("Template must include at least one valid mapped column.")
        now = utc_now_iso()

        with self._db.transaction() as conn:
            tid = self._templates.upsert(
                conn, template_name=name, file_format=fmt, columns=clean_cols,
                updated_by=actor.user.id, now=now,
            )
            self._audit.log(
                conn,
                action="BANK_TEMPLATE_SAVED",
                actor_user_id=actor.user.id,
                actor_username=actor.user.username,
                entity_type="bank_export_template",
                entity_id=name,
                details={"format": fmt, "columns": [h for h, _ in clean_cols]},
            )
            tpl = self._templates.get_by_id(conn, tid)
            assert tpl is not None
            return tpl

    def export_transfer_file(
        self,
        session: SessionContext | None,
        *,
        year: int,
        month: int,
        template_id: int,
        output_path: Path | str,
        department_id: int | None = None,
    ) -> tuple[Path, int, list[str]]:
        """Export Bank-mode employee salary payments to Excel/CSV.

        Returns (output_path, exported_count, missing_bank_emp_codes).
        """
        actor = require_permission(session, Permission.BANK_EXPORT)
        dest = Path(output_path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        missing_bank: list[str] = []

        with self._db.connection() as conn:
            tpl = self._templates.get_by_id(conn, template_id)
            if not tpl:
                raise NotFoundError("Bank export template not found.")
            payments = self._payments.list_payments(
                conn, year=year, month=month, department_id=department_id, payment_mode_name="Bank"
            )
            banks = {b.employee_id: b for b in self._bank.list_all(conn)}

        rows: list[list[Any]] = []
        headers = [h for h, _ in tpl.columns]
        field_keys = [k for _, k in tpl.columns]
        period_str = f"{year}-{month:02d}"

        for p in payments:
            if p.status == "Cancelled":
                continue
            b = banks.get(p.employee_id)
            if b is None:
                missing_bank.append(p.emp_code)
                continue
            lookup = {
                "emp_code": p.emp_code,
                "employee_name": p.employee_name,
                "department_name": p.department_name,
                "account_holder_name": b.account_holder_name,
                "bank_name": b.bank_name,
                "account_number": b.account_number,
                "ifsc_code": b.ifsc_code,
                "branch": b.branch,
                "net_salary": paise_to_rupees_float(p.net_salary_paise),
                "payment_reference": p.transaction_reference or f"SAL-{year}{month:02d}-{p.emp_code}",
                "payment_date": p.payment_date or "",
                "period": period_str,
            }
            rows.append([lookup[k] for k in field_keys])

        if tpl.file_format == "CSV":
            if dest.suffix.lower() != ".csv":
                dest = dest.with_suffix(".csv")
            with dest.open("w", encoding="utf-8", newline="") as f:
                w = csv.writer(f)
                w.writerow(headers)
                for r in rows:
                    w.writerow(r)
        else:
            if dest.suffix.lower() != ".xlsx":
                dest = dest.with_suffix(".xlsx")
            wb = Workbook()
            ws = wb.active
            ws.title = f"Bank Transfer {period_str}"[:31]
            ws.append(headers)
            for cell in ws[1]:
                cell.font = Font(bold=True, color="FFFFFF")
                cell.fill = PatternFill("solid", fgColor="0F172A")
            for r in rows:
                ws.append(r)
            for col_i in range(1, len(headers) + 1):
                ws.column_dimensions[ws.cell(1, col_i).column_letter].width = 20
            wb.save(str(dest))

        # Log metadata ONLY — NEVER raw account numbers or IFSC!
        self._audit.log_standalone(
            action="BANK_TRANSFER_EXPORTED",
            actor_user_id=actor.user.id,
            actor_username=actor.user.username,
            entity_type="bank_export",
            entity_id=period_str,
            details={
                "template": tpl.template_name,
                "format": tpl.file_format,
                "exported_count": len(rows),
                "missing_bank_count": len(missing_bank),
            },
        )
        return dest, len(rows), missing_bank
