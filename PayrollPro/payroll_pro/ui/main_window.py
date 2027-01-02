"""Main desktop application window with dark navy sidebar and light workspace."""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QAction, QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QButtonGroup,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from payroll_pro.config import APP_NAME, COMPANY_NAME, resource_root
from payroll_pro.exceptions import PayrollProError
from payroll_pro.models import SessionContext
from payroll_pro.security.permissions import Permission
from payroll_pro.services.container import AppContext
from payroll_pro.time_utils import current_salary_period_label
from payroll_pro.ui import theme
from payroll_pro.ui.dialogs.about_dialog import AboutDialog, ReleaseNotesDialog, ShortcutsDialog
from payroll_pro.ui.icons import render_icon
from payroll_pro.ui.pages.advance_recovery_page import AdvanceRecoveryPage
from payroll_pro.ui.pages.advance_schedules_page import AdvanceSchedulesPage
from payroll_pro.ui.pages.advances_page import AdvancesPage
from payroll_pro.ui.pages.attendance_overview_page import AttendanceOverviewPage
from payroll_pro.ui.pages.attendance_page import AttendancePage
from payroll_pro.ui.pages.attendance_settings_page import AttendanceSettingsPage
from payroll_pro.ui.pages.audit_logs_page import AuditLogsPage
from payroll_pro.ui.pages.backup_page import BackupPage
from payroll_pro.ui.pages.biometric_import_page import BiometricImportPage
from payroll_pro.ui.pages.change_password_page import ChangePasswordPage
from payroll_pro.ui.pages.dashboard_page import DashboardPage
from payroll_pro.ui.pages.employee_reports_page import EmployeeReportsPage
from payroll_pro.ui.pages.employees_page import EmployeesPage
from payroll_pro.ui.pages.financial_ledger_page import FinancialLedgerPage
from payroll_pro.ui.pages.holidays_leaves_page import HolidaysLeavesPage
from payroll_pro.ui.pages.masters_page import MastersPage
from payroll_pro.ui.pages.overtime_page import OvertimePage
from payroll_pro.ui.pages.payroll_processing_page import PayrollProcessingPage
from payroll_pro.ui.pages.payroll_register_page import PayrollRegisterPage
from payroll_pro.ui.pages.payroll_settings_page import PayrollSettingsPage
from payroll_pro.ui.pages.bank_export_page import BankExportPage
from payroll_pro.ui.pages.bulk_payslip_page import BulkPayslipPage
from payroll_pro.ui.pages.payment_register_page import PaymentRegisterPage
from payroll_pro.ui.pages.payslip_generation_page import PayslipGenerationPage
from payroll_pro.ui.pages.payslip_history_page import PayslipHistoryPage
from payroll_pro.ui.pages.payslip_settings_page import PayslipSettingsPage
from payroll_pro.ui.pages.phase3_reports_page import Phase3ReportsPage
from payroll_pro.ui.pages.phase4_reports_page import Phase4ReportsPage
from payroll_pro.ui.pages.phase5_reports_page import Phase5ReportsPage
from payroll_pro.ui.pages.phase6_reports_page import Phase6ReportsPage
from payroll_pro.ui.pages.roles_page import RolesPage
from payroll_pro.ui.pages.salary_revision_page import SalaryRevisionPage
from payroll_pro.ui.pages.salary_structure_page import SalaryStructurePage
from payroll_pro.ui.pages.shifts_page import ShiftsPage
from payroll_pro.ui.pages.users_page import UsersPage
from payroll_pro.ui.widgets import make_badge


@dataclass(frozen=True)
class NavItem:
    key: str
    label: str
    breadcrumb: str
    icon: str
    section: str
    required_permission: str | None = None
    phase_tag: str = ""
    shortcut: str = ""


class MainWindow(QMainWindow):
    """Primary desktop shell shown after successful authentication."""

    logout_requested = Signal(str, str)  # (notice_message, tone)

    def __init__(self, ctx: AppContext, session: SessionContext) -> None:
        super().__init__()
        self._ctx = ctx
        self._session = session
        self._ctx.auth.set_session(session)

        co_name = self._ctx.get_company_name()
        self.setWindowTitle(f"{APP_NAME} — {co_name}" if co_name else APP_NAME)
        icon_file = resource_root() / "assets" / "payroll_pro.png"
        if icon_file.is_file():
            self.setWindowIcon(QIcon(str(icon_file)))
        self.resize(1360, 840)
        self.setMinimumSize(1024, 680)
        self._build_menu_bar()

        self._nav_items: list[NavItem] = [
            NavItem("dashboard", "Dashboard", "Core  /  Dashboard", "dashboard", "CORE", Permission.DASHBOARD_VIEW, shortcut="Alt+1"),
            NavItem("masters", "Masters", "Masters  /  Departments, Categories & Modes", "building", "MASTER & EMPLOYEES", Permission.EMPLOYEES_VIEW, shortcut="Alt+7"),
            NavItem("employees", "Employees", "Masters  /  Employee Master", "idcard", "MASTER & EMPLOYEES", Permission.EMPLOYEES_VIEW, shortcut="Alt+8"),
            NavItem("emp_reports", "Employee Reports", "Masters  /  Reports & Exports", "file_text", "MASTER & EMPLOYEES", Permission.EMPLOYEES_VIEW, shortcut="Alt+9"),
            # Phase 3 active modules
            NavItem("salary_structure", "Salary Structure", "Compensation  /  Salary Structure", "wallet", "COMPENSATION & ADVANCES", Permission.SALARY_VIEW),
            NavItem("salary_revision", "Salary Revision", "Compensation  /  Salary Revision", "calculator", "COMPENSATION & ADVANCES", Permission.SALARY_VIEW),
            NavItem("employee_advances", "Employee Advances", "Compensation  /  Employee Advances", "wallet", "COMPENSATION & ADVANCES", Permission.ADVANCES_VIEW),
            NavItem("advance_recovery", "Advance Recovery", "Compensation  /  Advance Recovery", "clock", "COMPENSATION & ADVANCES", Permission.ADVANCES_VIEW),
            NavItem("financial_ledger", "Employee Financial Ledger", "Compensation  /  Financial Ledger", "audit", "COMPENSATION & ADVANCES", Permission.SALARY_VIEW),
            NavItem("phase3_reports", "Salary & Advance Reports", "Compensation  /  Reports & Exports", "file_text", "COMPENSATION & ADVANCES", Permission.SALARY_VIEW),
            # Phase 4 active modules
            NavItem("attendance_overview", "Attendance Overview", "Attendance  /  Excel Monthly Grid (P/A/H/O)", "clock", "ATTENDANCE & OVERTIME", Permission.ATTENDANCE_VIEW),
            NavItem("attendance_daily", "Daily Attendance", "Attendance  /  Daily Attendance", "clock", "ATTENDANCE & OVERTIME", Permission.ATTENDANCE_VIEW),
            NavItem("shifts", "Shift Master", "Attendance  /  Shift Master", "clock", "ATTENDANCE & OVERTIME", Permission.ATTENDANCE_VIEW),
            NavItem("biometric_import", "Biometric Import", "Attendance  /  Biometric Import", "database", "ATTENDANCE & OVERTIME", Permission.ATTENDANCE_VIEW),
            NavItem("overtime", "Overtime Management", "Attendance  /  Overtime", "calculator", "ATTENDANCE & OVERTIME", Permission.ATTENDANCE_VIEW),
            NavItem("holidays_leaves", "Holidays & Leaves", "Attendance  /  Holidays & Leaves", "clock", "ATTENDANCE & OVERTIME", Permission.ATTENDANCE_VIEW),
            NavItem("attendance_settings", "Attendance Settings", "Attendance  /  Settings", "shield", "ATTENDANCE & OVERTIME", Permission.ATTENDANCE_VIEW),
            NavItem("phase4_reports", "Attendance & OT Reports", "Attendance  /  Reports & Exports", "file_text", "ATTENDANCE & OVERTIME", Permission.ATTENDANCE_VIEW),
            # Phase 5 active modules
            NavItem("payroll_processing", "Payroll Processing", "Payroll  /  Monthly Processing", "calculator", "MONTHLY PAYROLL", Permission.PAYROLL_VIEW),
            NavItem("payroll_register", "Payroll Register", "Payroll  /  Monthly Register", "file_text", "MONTHLY PAYROLL", Permission.PAYROLL_VIEW),
            NavItem("advance_schedules", "Recovery Schedules", "Payroll  /  Advance Schedules", "clock", "MONTHLY PAYROLL", Permission.PAYROLL_VIEW),
            NavItem("payroll_settings", "Payroll Settings", "Payroll  /  Settings & Statutory", "shield", "MONTHLY PAYROLL", Permission.PAYROLL_VIEW),
            NavItem("phase5_reports", "Payroll Reports", "Payroll  /  Reports & Exports", "file_text", "MONTHLY PAYROLL", Permission.PAYROLL_VIEW),
            # Phase 6 active modules
            NavItem("payslip_generation", "Payslip Generation", "Payslips  /  Individual Payslips", "file_text", "PAYSLIPS & DOCUMENTS", Permission.PAYSLIP_VIEW),
            NavItem("bulk_payslip", "Bulk Payslip", "Payslips  /  Bulk Generation", "file_text", "PAYSLIPS & DOCUMENTS", Permission.PAYSLIP_VIEW),
            NavItem("payslip_history", "Payslip History", "Payslips  /  History & Archive", "audit", "PAYSLIPS & DOCUMENTS", Permission.PAYSLIP_VIEW),
            NavItem("payment_register", "Salary Payment Register", "Payslips  /  Payment Register", "wallet", "PAYSLIPS & DOCUMENTS", Permission.PAYSLIP_VIEW),
            NavItem("bank_export", "Bank Transfer Export", "Payslips  /  Bank Export", "database", "PAYSLIPS & DOCUMENTS", Permission.PAYSLIP_VIEW),
            NavItem("phase6_reports", "Management Reports", "Payslips  /  Management Reports", "file_text", "PAYSLIPS & DOCUMENTS", Permission.REPORTS_VIEW),
            NavItem("payslip_settings", "Payslip Settings", "Payslips  /  Branding & Archive", "shield", "PAYSLIPS & DOCUMENTS", Permission.PAYSLIP_VIEW),
            # Administration
            NavItem("users", "User Management", "Administration  /  Users", "users", "ADMINISTRATION", Permission.USERS_VIEW, shortcut="Alt+2"),
            NavItem("roles", "Roles & Permissions", "Administration  /  Roles", "shield", "ADMINISTRATION", Permission.ROLES_VIEW, shortcut="Alt+3"),
            NavItem("audit", "Audit Logs", "Administration  /  Audit Logs", "audit", "ADMINISTRATION", Permission.AUDIT_VIEW, shortcut="Alt+4"),
            NavItem("backup", "Backup & Restore", "Administration  /  Backup", "database", "ADMINISTRATION", Permission.BACKUP_CREATE, shortcut="Alt+5"),
            NavItem("password", "Change Password", "Administration  /  Password", "key", "ADMINISTRATION", Permission.PASSWORD_CHANGE_OWN, shortcut="Alt+6"),
        ]
        self._nav_meta = {item.key: item for item in self._nav_items}
        self._nav_buttons: dict[str, QPushButton] = {}
        self._pages: dict[str, QWidget] = {}

        central = QWidget()
        central.setObjectName("WorkspaceRoot")
        self.setCentralWidget(central)
        outer = QHBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        outer.addWidget(self._build_sidebar())

        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(0)
        right_layout.addWidget(self._build_header())

        self._stack = QStackedWidget()
        right_layout.addWidget(self._stack, 1)
        outer.addWidget(right, 1)

        self._build_pages()
        self._register_shortcuts()
        self.navigate_to("dashboard")

    def _build_sidebar(self) -> QFrame:
        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(268)

        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Brand block
        brand = QFrame()
        brand.setObjectName("SidebarBrand")
        bl = QVBoxLayout(brand)
        bl.setContentsMargins(18, 18, 18, 16)
        bl.setSpacing(2)
        b_title = QLabel("PAYROLL PRO")
        b_title.setObjectName("BrandTitle")
        self._brand_sub = QLabel(self._ctx.get_company_name() or "Company Not Set")
        self._brand_sub.setObjectName("BrandSubtitle")
        bl.addWidget(b_title)
        bl.addWidget(self._brand_sub)
        layout.addWidget(brand)

        # Scrollable nav list
        nav_scroll = QScrollArea()
        nav_scroll.setWidgetResizable(True)
        nav_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        nav_scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        nav_container = QWidget()
        nav_container.setStyleSheet("background: transparent;")
        nl = QVBoxLayout(nav_container)
        nl.setContentsMargins(10, 6, 10, 12)
        nl.setSpacing(2)

        self._btn_group = QButtonGroup(self)
        self._btn_group.setExclusive(True)

        current_section = ""
        for item in self._nav_items:
            if item.section != current_section:
                current_section = item.section
                sec_lbl = QLabel(current_section)
                sec_lbl.setObjectName("NavSectionLabel")
                nl.addWidget(sec_lbl)

            safe_label = item.label.replace("&", "&&")
            display = f"  {safe_label}"
            if item.phase_tag:
                display = f"  {safe_label}  [{item.phase_tag}]"

            btn = QPushButton(display)
            btn.setProperty("navItem", True)
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)

            allowed = (
                item.required_permission is None
                or self._session.has_permission(item.required_permission)
            )
            icon_color = "#CBD5E1" if (allowed and not item.phase_tag) else "#64748B"
            btn.setIcon(render_icon(item.icon, icon_color, 16))
            btn.setEnabled(allowed)
            if not allowed:
                btn.setToolTip(f"Restricted for role: {self._session.user.role_name}")
            elif item.shortcut:
                btn.setToolTip(f"{item.label} ({item.shortcut})")

            btn.clicked.connect(lambda _checked=False, k=item.key: self.navigate_to(k))
            self._btn_group.addButton(btn)
            nl.addWidget(btn)
            self._nav_buttons[item.key] = btn

        nl.addStretch()
        nav_scroll.setWidget(nav_container)
        layout.addWidget(nav_scroll, 1)

        # User profile footer
        footer = QFrame()
        footer.setObjectName("SidebarFooter")
        fl = QVBoxLayout(footer)
        fl.setContentsMargins(14, 12, 14, 14)
        fl.setSpacing(10)

        profile_row = QHBoxLayout()
        profile_row.setSpacing(10)
        initials = "".join(part[0] for part in self._session.user.full_name.split()[:2]).upper() or "U"
        avatar = QLabel(initials)
        avatar.setFixedSize(36, 36)
        avatar.setAlignment(Qt.AlignmentFlag.AlignCenter)
        avatar.setStyleSheet(
            f"background-color: {theme.PRIMARY}; color: #FFFFFF; border-radius: 18px;"
            "font-size: 13px; font-weight: 700;"
        )
        profile_row.addWidget(avatar)

        text_col = QVBoxLayout()
        text_col.setSpacing(1)
        u_name = QLabel(self._session.user.full_name)
        u_name.setObjectName("SidebarUserName")
        u_name.setWordWrap(True)
        u_role = QLabel(f"{self._session.user.role_name} • @{self._session.user.username}")
        u_role.setObjectName("SidebarUserRole")
        text_col.addWidget(u_name)
        text_col.addWidget(u_role)
        profile_row.addLayout(text_col, 1)
        fl.addLayout(profile_row)

        logout_btn = QPushButton("  Sign Out  (Ctrl+L)")
        logout_btn.setObjectName("SidebarLogoutBtn")
        logout_btn.setIcon(render_icon("logout", "#E2E8F0", 15))
        logout_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        logout_btn.clicked.connect(self._on_logout_clicked)
        fl.addWidget(logout_btn)

        layout.addWidget(footer)
        return sidebar

    def _build_header(self) -> QFrame:
        header = QFrame()
        header.setObjectName("TopHeader")
        header.setFixedHeight(64)
        hl = QHBoxLayout(header)
        hl.setContentsMargins(24, 0, 24, 0)
        hl.setSpacing(12)

        title_col = QVBoxLayout()
        title_col.setSpacing(0)
        title_col.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        self._header_title = QLabel("Dashboard")
        self._header_title.setObjectName("HeaderTitle")
        self._header_crumb = QLabel("Core  /  Dashboard")
        self._header_crumb.setObjectName("HeaderBreadcrumb")
        title_col.addWidget(self._header_title)
        title_col.addWidget(self._header_crumb)
        hl.addLayout(title_col)

        hl.addStretch()

        period_badge = make_badge(f"Period: {current_salary_period_label()}", "info")
        role_badge = make_badge(self._session.user.role_name, "neutral")
        hl.addWidget(period_badge)
        hl.addWidget(role_badge)
        return header

    def _build_pages(self) -> None:
        self._pages["dashboard"] = DashboardPage(self._ctx, self.navigate_to)
        self._pages["users"] = UsersPage(self._ctx)
        self._pages["roles"] = RolesPage(self._ctx)
        self._pages["audit"] = AuditLogsPage(self._ctx)
        self._pages["backup"] = BackupPage(self._ctx, self._on_database_restored)
        self._pages["password"] = ChangePasswordPage(self._ctx)

        self._pages["masters"] = MastersPage(self._ctx)
        self._pages["employees"] = EmployeesPage(self._ctx)
        self._pages["emp_reports"] = EmployeeReportsPage(self._ctx)
        self._pages["salary_structure"] = SalaryStructurePage(self._ctx)
        self._pages["salary_revision"] = SalaryRevisionPage(self._ctx)
        self._pages["employee_advances"] = AdvancesPage(self._ctx)
        self._pages["advance_recovery"] = AdvanceRecoveryPage(self._ctx)
        self._pages["financial_ledger"] = FinancialLedgerPage(self._ctx)
        self._pages["phase3_reports"] = Phase3ReportsPage(self._ctx)
        self._pages["attendance_overview"] = AttendanceOverviewPage(self._ctx)
        self._pages["attendance_daily"] = AttendancePage(self._ctx)
        self._pages["shifts"] = ShiftsPage(self._ctx)
        self._pages["biometric_import"] = BiometricImportPage(self._ctx)
        self._pages["overtime"] = OvertimePage(self._ctx)
        self._pages["holidays_leaves"] = HolidaysLeavesPage(self._ctx)
        self._pages["attendance_settings"] = AttendanceSettingsPage(self._ctx)
        self._pages["phase4_reports"] = Phase4ReportsPage(self._ctx)
        self._pages["payroll_processing"] = PayrollProcessingPage(self._ctx)
        self._pages["payroll_register"] = PayrollRegisterPage(self._ctx)
        self._pages["advance_schedules"] = AdvanceSchedulesPage(self._ctx)
        self._pages["payroll_settings"] = PayrollSettingsPage(self._ctx)
        self._pages["phase5_reports"] = Phase5ReportsPage(self._ctx)
        self._pages["payslip_generation"] = PayslipGenerationPage(self._ctx)
        self._pages["bulk_payslip"] = BulkPayslipPage(self._ctx)
        self._pages["payslip_history"] = PayslipHistoryPage(self._ctx)
        self._pages["payment_register"] = PaymentRegisterPage(self._ctx)
        self._pages["bank_export"] = BankExportPage(self._ctx)
        self._pages["phase6_reports"] = Phase6ReportsPage(self._ctx)
        self._pages["payslip_settings"] = PayslipSettingsPage(self._ctx)

        for page in self._pages.values():
            self._stack.addWidget(page)

    def _register_shortcuts(self) -> None:
        for item in self._nav_items:
            if item.shortcut:
                sc = QShortcut(QKeySequence(item.shortcut), self)
                sc.activated.connect(lambda k=item.key: self.navigate_to(k))
        logout_sc = QShortcut(QKeySequence("Ctrl+L"), self)
        logout_sc.activated.connect(self._on_logout_clicked)
        refresh_sc = QShortcut(QKeySequence("F5"), self)
        refresh_sc.activated.connect(self._refresh_current_page)

    def navigate_to(self, key: str) -> None:
        item = self._nav_meta.get(key)
        page = self._pages.get(key)
        if item is None or page is None:
            return
        if item.required_permission and not self._session.has_permission(item.required_permission):
            QMessageBox.warning(
                self,
                "Access Denied",
                f"Your role ({self._session.user.role_name}) does not have permission to open '{item.label}'.",
            )
            return

        co_name = self._ctx.get_company_name()
        self._brand_sub.setText(co_name or "Company Not Set")
        self.setWindowTitle(f"{APP_NAME} — {co_name}" if co_name else APP_NAME)

        self._stack.setCurrentWidget(page)
        self._header_title.setText(item.label)
        self._header_crumb.setText(item.breadcrumb)
        btn = self._nav_buttons.get(key)
        if btn is not None:
            btn.setChecked(True)
        if hasattr(page, "refresh"):
            page.refresh()

    def _refresh_current_page(self) -> None:
        page = self._stack.currentWidget()
        if page is not None and hasattr(page, "refresh"):
            page.refresh()

    def _build_menu_bar(self) -> None:
        mb = self.menuBar()
        mb.setStyleSheet(
            f"QMenuBar {{ background: #FFFFFF; color: {theme.TEXT_PRIMARY}; border-bottom: 1px solid {theme.BORDER}; padding: 2px 6px; font-size: 12px; }}"
            f"QMenuBar::item {{ padding: 4px 10px; border-radius: 4px; }}"
            f"QMenuBar::item:selected {{ background: {theme.PRIMARY_SOFT}; color: {theme.PRIMARY_PRESSED}; }}"
        )

        # File menu
        file_menu = mb.addMenu("&File")
        refresh_act = QAction("&Refresh Current Page", self)
        refresh_act.triggered.connect(self._refresh_current_page)
        file_menu.addAction(refresh_act)

        if self._session.has_permission(Permission.BACKUP_CREATE):
            backup_act = QAction("&Backup & Restore...", self)
            backup_act.triggered.connect(lambda: self.navigate_to("backup"))
            file_menu.addAction(backup_act)

        file_menu.addSeparator()
        signout_act = QAction("&Sign Out", self)
        signout_act.triggered.connect(self._on_logout_clicked)
        file_menu.addAction(signout_act)
        exit_act = QAction("E&xit", self)
        exit_act.triggered.connect(self.close)
        file_menu.addAction(exit_act)

        # Tools menu
        tools_menu = mb.addMenu("&Tools")
        health_act = QAction("Check Database &Integrity", self)
        health_act.triggered.connect(self._on_quick_integrity_check)
        tools_menu.addAction(health_act)
        if self._session.has_permission(Permission.BACKUP_CREATE):
            pre_upd_act = QAction("Create &Pre-Update Safety Backup", self)
            pre_upd_act.triggered.connect(self._on_pre_update_backup)
            tools_menu.addAction(pre_upd_act)
        compat_act = QAction("Check Update &Compatibility (Local Manifest)...", self)
        compat_act.triggered.connect(self._on_check_update_manifest)
        tools_menu.addAction(compat_act)

        # Help menu
        help_menu = mb.addMenu("&Help")
        sc_act = QAction("&Keyboard Shortcuts", self)
        sc_act.triggered.connect(lambda: ShortcutsDialog(self).exec())
        help_menu.addAction(sc_act)
        rn_act = QAction("&Release Notes", self)
        rn_act.triggered.connect(
            lambda: ReleaseNotesDialog(self._ctx.updates.load_release_notes(), self).exec()
        )
        help_menu.addAction(rn_act)
        help_menu.addSeparator()
        about_act = QAction(f"&About {APP_NAME}", self)
        about_act.triggered.connect(lambda: AboutDialog(self._ctx, self).exec())
        help_menu.addAction(about_act)

    def _on_quick_integrity_check(self) -> None:
        ok, msg = self._ctx.backups.run_health_check(self._session)
        if ok:
            QMessageBox.information(self, "Database Integrity", "Active payroll_pro.db passed PRAGMA integrity_check (ok).")
        else:
            QMessageBox.critical(self, "Database Integrity Issue", f"Integrity check reported:\n{msg}")

    def _on_pre_update_backup(self) -> None:
        try:
            info = self._ctx.updates.prepare_for_update(self._session)
            QMessageBox.information(
                self,
                "Pre-Update Safety Backup",
                f"Verified pre-update safety backup created:\n\n{info.file_path}\n\nSHA-256: {info.sha256[:24]}…",
            )
        except PayrollProError as exc:
            QMessageBox.warning(self, "Backup Failed", str(exc))

    def _on_check_update_manifest(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Select Local Update Manifest (JSON)", str(self._ctx.paths.base_dir), "JSON Files (*.json)"
        )
        if not path:
            return
        try:
            res = self._ctx.updates.check_compatibility(path)
        except PayrollProError as exc:
            QMessageBox.warning(self, "Update Compatibility Check", str(exc))
            return
        if res.is_compatible:
            QMessageBox.information(self, f"Update Check — {res.status}", res.message)
        else:
            QMessageBox.warning(self, f"Update Check — {res.status}", res.message)

    def _on_database_restored(self, message: str) -> None:
        self._ctx.auth.set_session(None)
        self.logout_requested.emit(message, "success")
        self.close()

    def _on_logout_clicked(self) -> None:
        self._ctx.auth.logout(self._session)
        self.logout_requested.emit("You have been signed out safely.", "info")
        self.close()
