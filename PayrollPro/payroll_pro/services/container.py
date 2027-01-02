"""Application service container wiring database, repositories, and services."""

from __future__ import annotations

from payroll_pro.config import AppPaths
from payroll_pro.database.connection import DatabaseManager
from payroll_pro.database.schema import initialize_database
from payroll_pro.services.advance_service import AdvanceService
from payroll_pro.services.attendance_service import AttendanceService
from payroll_pro.services.audit_service import AuditService
from payroll_pro.services.auth_service import AuthService
from payroll_pro.services.backup_service import BackupService
from payroll_pro.services.bank_export_service import BankExportService
from payroll_pro.services.biometric_import_service import BiometricImportService
from payroll_pro.services.dashboard_service import DashboardService
from payroll_pro.services.employee_service import EmployeeService
from payroll_pro.services.ledger_service import LedgerService
from payroll_pro.services.master_service import MasterService
from payroll_pro.services.payment_service import PaymentService
from payroll_pro.services.payroll_service import PayrollService
from payroll_pro.services.payslip_service import PayslipService
from payroll_pro.services.report_service import ReportService
from payroll_pro.services.report_service_phase3 import Phase3ReportService
from payroll_pro.services.report_service_phase4 import Phase4ReportService
from payroll_pro.services.report_service_phase5 import Phase5ReportService
from payroll_pro.services.report_service_phase6 import Phase6ReportService
from payroll_pro.services.salary_service import SalaryService
from payroll_pro.services.update_service import UpdateService
from payroll_pro.services.user_service import UserService


class AppContext:
    """Central dependency container passed to UI dialogs and pages."""

    def __init__(self, paths: AppPaths | None = None) -> None:
        self.paths = paths or AppPaths.default()
        self.paths.ensure_directories()
        self.db = DatabaseManager(self.paths.db_path)
        initialize_database(self.db)

        self.audit = AuditService(self.db)
        self.auth = AuthService(self.db, self.audit)
        self.users = UserService(self.db, self.audit)
        self.backups = BackupService(self.db, self.paths.backup_dir, self.audit)
        self.updates = UpdateService(self.db, self.backups)
        self.masters = MasterService(self.db, self.audit)
        self.employees = EmployeeService(self.db, self.audit)
        self.reports = ReportService(self.db, self.audit)
        self.salary = SalaryService(self.db, self.audit)
        self.advances = AdvanceService(self.db, self.audit)
        self.ledger = LedgerService(self.db)
        self.phase3_reports = Phase3ReportService(self.db, self.audit)
        self.attendance = AttendanceService(self.db, self.audit)
        self.biometric_import = BiometricImportService(self.db, self.audit)
        self.phase4_reports = Phase4ReportService(self.db, self.audit)
        self.payroll = PayrollService(self.db, self.audit)
        self.phase5_reports = Phase5ReportService(self.db, self.audit)
        self.payslips = PayslipService(self.db, self.audit, self.paths.resolved_archive_dir)
        self.payments = PaymentService(self.db, self.audit)
        self.bank_export = BankExportService(self.db, self.audit)
        self.phase6_reports = Phase6ReportService(self.db, self.audit)
        self.dashboard = DashboardService(self.db, self.paths.backup_dir)

    def get_company_name(self) -> str:
        """Read configured company name from DB (returns empty string if not set yet)."""
        with self.db.connection() as conn:
            row = conn.execute("SELECT value FROM app_settings WHERE key = 'company_name'").fetchone()
            if row and str(row[0]).strip():
                return str(row[0]).strip()
            row2 = conn.execute("SELECT company_name FROM payslip_settings WHERE id = 1").fetchone()
            if row2 and str(row2[0]).strip():
                return str(row2[0]).strip()
        return ""
