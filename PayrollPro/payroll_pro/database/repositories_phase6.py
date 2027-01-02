"""Pure SQLite repositories for Phase 6 payslip settings, bank details, templates, payslips, and payments."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from payroll_pro.database.repositories_phase3 import _next_sequence_code
from payroll_pro.models import (
    BankExportTemplate,
    EmployeeBankDetail,
    PayslipRecord,
    PayslipSettings,
    SalaryPaymentRecord,
)


class PayslipSettingsRepository:
    def get(self, conn: sqlite3.Connection) -> PayslipSettings:
        r = conn.execute("SELECT * FROM payslip_settings WHERE id = 1").fetchone()
        return PayslipSettings(
            company_name=str(r["company_name"]),
            company_address=str(r["company_address"] or ""),
            company_logo_path=str(r["company_logo_path"] or ""),
            company_phone=str(r["company_phone"] or ""),
            company_email=str(r["company_email"] or ""),
            payslip_title=str(r["payslip_title"]),
            currency_symbol=str(r["currency_symbol"]),
            signatory_name=str(r["signatory_name"] or ""),
            signatory_designation=str(r["signatory_designation"] or ""),
            footer_text=str(r["footer_text"] or ""),
            archive_dir=str(r["archive_dir"] or ""),
            paper_size=str(r["paper_size"]),
            show_employer_contrib=bool(r["show_employer_contrib"]),
            updated_by=int(r["updated_by"]) if r["updated_by"] is not None else None,
            updated_at=str(r["updated_at"]),
        )

    def update(self, conn: sqlite3.Connection, **kw: Any) -> None:
        conn.execute(
            """
            UPDATE payslip_settings
            SET company_name = ?, company_address = ?, company_logo_path = ?,
                company_phone = ?, company_email = ?, payslip_title = ?,
                currency_symbol = ?, signatory_name = ?, signatory_designation = ?,
                footer_text = ?, archive_dir = ?, paper_size = ?,
                show_employer_contrib = ?, updated_by = ?, updated_at = ?
            WHERE id = 1
            """,
            (
                kw["company_name"], kw["company_address"], kw["company_logo_path"],
                kw["company_phone"], kw["company_email"], kw["payslip_title"],
                kw["currency_symbol"], kw["signatory_name"], kw["signatory_designation"],
                kw["footer_text"], kw["archive_dir"], kw["paper_size"],
                1 if kw["show_employer_contrib"] else 0, kw["updated_by"], kw["updated_at"],
            ),
        )


_BANK_SELECT = """
SELECT b.*, e.emp_code, e.full_name AS employee_name, d.name AS department_name
FROM employee_bank_details b
JOIN employees e ON e.id = b.employee_id
JOIN departments d ON d.id = e.department_id
"""


def _row_to_bank(r: sqlite3.Row) -> EmployeeBankDetail:
    return EmployeeBankDetail(
        id=int(r["id"]),
        employee_id=int(r["employee_id"]),
        emp_code=str(r["emp_code"]),
        employee_name=str(r["employee_name"]),
        department_name=str(r["department_name"]),
        account_holder_name=str(r["account_holder_name"]),
        bank_name=str(r["bank_name"]),
        account_number=str(r["account_number"]),
        ifsc_code=str(r["ifsc_code"]),
        branch=str(r["branch"] or ""),
        updated_at=str(r["updated_at"]),
    )


class BankDetailsRepository:
    def upsert(self, conn: sqlite3.Connection, **kw: Any) -> int:
        existing = conn.execute(
            "SELECT id FROM employee_bank_details WHERE employee_id = ?", (kw["employee_id"],)
        ).fetchone()
        if existing:
            bid = int(existing["id"])
            conn.execute(
                """
                UPDATE employee_bank_details
                SET account_holder_name = ?, bank_name = ?, account_number = ?,
                    ifsc_code = ?, branch = ?, updated_by = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    kw["account_holder_name"], kw["bank_name"], kw["account_number"],
                    kw["ifsc_code"], kw["branch"], kw["updated_by"], kw["now"], bid,
                ),
            )
            return bid
        cur = conn.execute(
            """
            INSERT INTO employee_bank_details (
                employee_id, account_holder_name, bank_name, account_number,
                ifsc_code, branch, updated_by, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                kw["employee_id"], kw["account_holder_name"], kw["bank_name"],
                kw["account_number"], kw["ifsc_code"], kw["branch"], kw["updated_by"], kw["now"],
            ),
        )
        return int(cur.lastrowid)

    def get_by_employee(self, conn: sqlite3.Connection, employee_id: int) -> EmployeeBankDetail | None:
        row = conn.execute(f"{_BANK_SELECT} WHERE b.employee_id = ?", (employee_id,)).fetchone()
        return _row_to_bank(row) if row else None

    def list_all(self, conn: sqlite3.Connection, *, search: str = "") -> list[EmployeeBankDetail]:
        where = ""
        params: list[Any] = []
        if search:
            like = f"%{search}%"
            where = "WHERE (e.emp_code LIKE ? OR e.full_name LIKE ? OR b.bank_name LIKE ?)"
            params.extend([like, like, like])
        rows = conn.execute(f"{_BANK_SELECT} {where} ORDER BY e.emp_code COLLATE NOCASE ASC", params).fetchall()
        return [_row_to_bank(r) for r in rows]


class BankTemplateRepository:
    def _row_to_tpl(self, r: sqlite3.Row) -> BankExportTemplate:
        try:
            raw_cols = json.loads(r["columns_json"])
            cols = tuple((str(c[0]), str(c[1])) for c in raw_cols)
        except (json.JSONDecodeError, TypeError, IndexError):
            cols = ()
        return BankExportTemplate(
            id=int(r["id"]),
            template_name=str(r["template_name"]),
            file_format=str(r["file_format"]),
            columns=cols,
            is_default=bool(r["is_default"]),
            updated_at=str(r["updated_at"]),
        )

    def list_all(self, conn: sqlite3.Connection) -> list[BankExportTemplate]:
        rows = conn.execute("SELECT * FROM bank_export_templates ORDER BY is_default DESC, template_name ASC").fetchall()
        return [self._row_to_tpl(r) for r in rows]

    def get_by_id(self, conn: sqlite3.Connection, tpl_id: int) -> BankExportTemplate | None:
        row = conn.execute("SELECT * FROM bank_export_templates WHERE id = ?", (tpl_id,)).fetchone()
        return self._row_to_tpl(row) if row else None

    def upsert(self, conn: sqlite3.Connection, **kw: Any) -> int:
        cols_json = json.dumps([[h, k] for h, k in kw["columns"]], ensure_ascii=False)
        existing = conn.execute(
            "SELECT id FROM bank_export_templates WHERE template_name = ? COLLATE NOCASE", (kw["template_name"],)
        ).fetchone()
        if existing:
            tid = int(existing["id"])
            conn.execute(
                """
                UPDATE bank_export_templates
                SET file_format = ?, columns_json = ?, updated_by = ?, updated_at = ?
                WHERE id = ?
                """,
                (kw["file_format"], cols_json, kw["updated_by"], kw["now"], tid),
            )
            return tid
        cur = conn.execute(
            """
            INSERT INTO bank_export_templates (template_name, file_format, columns_json, is_default, updated_by, updated_at)
            VALUES (?, ?, ?, 0, ?, ?)
            """,
            (kw["template_name"], kw["file_format"], cols_json, kw["updated_by"], kw["now"]),
        )
        return int(cur.lastrowid)


_PS_SELECT = """
SELECT p.*, pr.run_code, e.full_name AS employee_name, d.name AS department_name, e.designation,
       COALESCE(u.username, 'system') AS generated_by_name
FROM payslips p
JOIN payroll_runs pr ON pr.id = p.run_id
JOIN employees e ON e.id = p.employee_id
JOIN departments d ON d.id = e.department_id
LEFT JOIN users u ON u.id = p.generated_by
"""


def _row_to_ps(r: sqlite3.Row) -> PayslipRecord:
    return PayslipRecord(
        id=int(r["id"]),
        payslip_code=str(r["payslip_code"]),
        payroll_record_id=int(r["payroll_record_id"]) if r["payroll_record_id"] is not None else None,
        run_id=int(r["run_id"]),
        run_code=str(r["run_code"]),
        employee_id=int(r["employee_id"]),
        emp_code=str(r["emp_code"]),
        employee_name=str(r["employee_name"]),
        department_name=str(r["department_name"]),
        designation=str(r["designation"]),
        period_year=int(r["period_year"]),
        period_month=int(r["period_month"]),
        financial_year=str(r["financial_year"]),
        version=int(r["version"]),
        is_latest=bool(r["is_latest"]),
        gross_earnings_paise=int(r["gross_earnings_paise"]),
        total_deductions_paise=int(r["total_deductions_paise"]),
        net_salary_paise=int(r["net_salary_paise"]),
        file_path=str(r["file_path"]),
        sha256=str(r["sha256"] or ""),
        generated_by_name=str(r["generated_by_name"]),
        generated_at=str(r["generated_at"]),
        remarks=str(r["remarks"] or ""),
    )


class PayslipRepository:
    def allocate_code(self, conn: sqlite3.Connection, prefix: str) -> str:
        return _next_sequence_code(conn, "payslip", prefix, "payslips", "payslip_code")

    def next_version(self, conn: sqlite3.Connection, employee_id: int, year: int, month: int) -> int:
        row = conn.execute(
            "SELECT COALESCE(MAX(version), 0) AS v FROM payslips WHERE employee_id = ? AND period_year = ? AND period_month = ?",
            (employee_id, year, month),
        ).fetchone()
        return int(row["v"]) + 1

    def create(self, conn: sqlite3.Connection, **kw: Any) -> int:
        # Mark older versions for this employee-month as not latest (preserving full history!)
        conn.execute(
            "UPDATE payslips SET is_latest = 0 WHERE employee_id = ? AND period_year = ? AND period_month = ?",
            (kw["employee_id"], kw["period_year"], kw["period_month"]),
        )
        cur = conn.execute(
            """
            INSERT INTO payslips (
                payslip_code, payroll_record_id, run_id, employee_id, emp_code,
                period_year, period_month, financial_year, version, is_latest,
                gross_earnings_paise, total_deductions_paise, net_salary_paise,
                file_path, sha256, generated_by, generated_at, remarks
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                kw["payslip_code"], kw["payroll_record_id"], kw["run_id"], kw["employee_id"],
                kw["emp_code"], kw["period_year"], kw["period_month"], kw["financial_year"],
                kw["version"], kw["gross_earnings_paise"], kw["total_deductions_paise"],
                kw["net_salary_paise"], kw["file_path"], kw["sha256"],
                kw["generated_by"], kw["now"], kw["remarks"],
            ),
        )
        return int(cur.lastrowid)

    def get_by_id(self, conn: sqlite3.Connection, ps_id: int) -> PayslipRecord | None:
        row = conn.execute(f"{_PS_SELECT} WHERE p.id = ?", (ps_id,)).fetchone()
        return _row_to_ps(row) if row else None

    def list_history(
        self,
        conn: sqlite3.Connection,
        *,
        year: int | None = None,
        month: int | None = None,
        financial_year: str = "",
        department_id: int | None = None,
        employee_id: int | None = None,
        latest_only: bool = False,
        search: str = "",
    ) -> list[PayslipRecord]:
        clauses: list[str] = []
        params: list[Any] = []
        if year is not None:
            clauses.append("p.period_year = ?")
            params.append(year)
        if month is not None:
            clauses.append("p.period_month = ?")
            params.append(month)
        if financial_year:
            clauses.append("p.financial_year = ?")
            params.append(financial_year)
        if department_id is not None:
            clauses.append("e.department_id = ?")
            params.append(department_id)
        if employee_id is not None:
            clauses.append("p.employee_id = ?")
            params.append(employee_id)
        if latest_only:
            clauses.append("p.is_latest = 1")
        if search:
            like = f"%{search}%"
            clauses.append("(p.emp_code LIKE ? OR e.full_name LIKE ? OR p.payslip_code LIKE ?)")
            params.extend([like, like, like])
        where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        rows = conn.execute(
            f"{_PS_SELECT} {where} ORDER BY p.period_year DESC, p.period_month DESC, p.emp_code ASC, p.version DESC",
            params,
        ).fetchall()
        return [_row_to_ps(r) for r in rows]


_PAY_SELECT = """
SELECT sp.*, e.emp_code, e.full_name AS employee_name, d.name AS department_name,
       COALESCE(pm.name, '') AS payment_mode_name,
       COALESCE(u.username, 'system') AS updated_by_name
FROM salary_payments sp
JOIN employees e ON e.id = sp.employee_id
JOIN departments d ON d.id = e.department_id
LEFT JOIN payment_modes pm ON pm.id = sp.payment_mode_id
LEFT JOIN users u ON u.id = sp.updated_by
"""


def _row_to_pay(r: sqlite3.Row) -> SalaryPaymentRecord:
    return SalaryPaymentRecord(
        id=int(r["id"]),
        payroll_record_id=int(r["payroll_record_id"]) if r["payroll_record_id"] is not None else None,
        employee_id=int(r["employee_id"]),
        emp_code=str(r["emp_code"]),
        employee_name=str(r["employee_name"]),
        department_name=str(r["department_name"]),
        period_year=int(r["period_year"]),
        period_month=int(r["period_month"]),
        net_salary_paise=int(r["net_salary_paise"]),
        payment_mode_id=int(r["payment_mode_id"]) if r["payment_mode_id"] is not None else None,
        payment_mode_name=str(r["payment_mode_name"]),
        payment_date=r["payment_date"],
        transaction_reference=str(r["transaction_reference"] or ""),
        status=str(r["status"]),
        remarks=str(r["remarks"] or ""),
        updated_by_name=str(r["updated_by_name"]),
        created_at=str(r["created_at"]),
        updated_at=str(r["updated_at"]),
    )


class SalaryPaymentRepository:
    def upsert_for_record(self, conn: sqlite3.Connection, **kw: Any) -> int:
        existing = conn.execute(
            "SELECT id FROM salary_payments WHERE payroll_record_id = ?", (kw["payroll_record_id"],)
        ).fetchone()
        if existing:
            pid = int(existing["id"])
            conn.execute(
                """
                UPDATE salary_payments
                SET net_salary_paise = ?, payment_mode_id = ?, payment_date = ?,
                    transaction_reference = ?, status = ?, remarks = ?, updated_by = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    kw["net_salary_paise"], kw["payment_mode_id"], kw["payment_date"],
                    kw["transaction_reference"], kw["status"], kw["remarks"],
                    kw["updated_by"], kw["now"], pid,
                ),
            )
            return pid
        cur = conn.execute(
            """
            INSERT INTO salary_payments (
                payroll_record_id, employee_id, period_year, period_month, net_salary_paise,
                payment_mode_id, payment_date, transaction_reference, status, remarks,
                updated_by, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                kw["payroll_record_id"], kw["employee_id"], kw["period_year"], kw["period_month"],
                kw["net_salary_paise"], kw["payment_mode_id"], kw["payment_date"],
                kw["transaction_reference"], kw["status"], kw["remarks"],
                kw["updated_by"], kw["now"], kw["now"],
            ),
        )
        return int(cur.lastrowid)

    def get_by_record(self, conn: sqlite3.Connection, payroll_record_id: int) -> SalaryPaymentRecord | None:
        row = conn.execute(f"{_PAY_SELECT} WHERE sp.payroll_record_id = ?", (payroll_record_id,)).fetchone()
        return _row_to_pay(row) if row else None

    def get_by_id(self, conn: sqlite3.Connection, payment_id: int) -> SalaryPaymentRecord | None:
        row = conn.execute(f"{_PAY_SELECT} WHERE sp.id = ?", (payment_id,)).fetchone()
        return _row_to_pay(row) if row else None

    def list_payments(
        self,
        conn: sqlite3.Connection,
        *,
        year: int | None = None,
        month: int | None = None,
        department_id: int | None = None,
        employee_id: int | None = None,
        status: str = "",
        payment_mode_name: str = "",
        search: str = "",
    ) -> list[SalaryPaymentRecord]:
        clauses: list[str] = []
        params: list[Any] = []
        if year is not None:
            clauses.append("sp.period_year = ?")
            params.append(year)
        if month is not None:
            clauses.append("sp.period_month = ?")
            params.append(month)
        if department_id is not None:
            clauses.append("e.department_id = ?")
            params.append(department_id)
        if employee_id is not None:
            clauses.append("sp.employee_id = ?")
            params.append(employee_id)
        if status:
            clauses.append("sp.status = ?")
            params.append(status)
        if payment_mode_name:
            clauses.append("pm.name = ? COLLATE NOCASE")
            params.append(payment_mode_name)
        if search:
            like = f"%{search}%"
            clauses.append("(e.emp_code LIKE ? OR e.full_name LIKE ? OR sp.transaction_reference LIKE ?)")
            params.extend([like, like, like])
        where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        rows = conn.execute(
            f"{_PAY_SELECT} {where} ORDER BY sp.period_year DESC, sp.period_month DESC, e.emp_code ASC",
            params,
        ).fetchall()
        return [_row_to_pay(r) for r in rows]
