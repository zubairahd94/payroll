"""Main desktop application window with dark navy sidebar and light workspace."""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QButtonGroup,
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

from payroll_pro.config import APP_NAME, COMPANY_NAME
from payroll_pro.models import SessionContext
from payroll_pro.security.permissions import Permission
from payroll_pro.services.container import AppContext
from payroll_pro.time_utils import current_salary_period_label
from payroll_pro.ui import theme
from payroll_pro.ui.icons import render_icon
from payroll_pro.ui.pages.audit_logs_page import AuditLogsPage
from payroll_pro.ui.pages.backup_page import BackupPage
from payroll_pro.ui.pages.change_password_page import ChangePasswordPage
from payroll_pro.ui.pages.dashboard_page import DashboardPage
from payroll_pro.ui.pages.placeholder_page import PlaceholderPage
from payroll_pro.ui.pages.roles_page import RolesPage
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

        self.setWindowTitle(f"{APP_NAME} — {COMPANY_NAME}")
        self.resize(1340, 820)
        self.setMinimumSize(1024, 680)

        self._nav_items: list[NavItem] = [
            NavItem("dashboard", "Dashboard", "Core  /  Dashboard", "dashboard", "CORE", Permission.DASHBOARD_VIEW, shortcut="Alt+1"),
            NavItem("users", "User Management", "Administration  /  Users", "users", "ADMINISTRATION", Permission.USERS_VIEW, shortcut="Alt+2"),
            NavItem("roles", "Roles & Permissions", "Administration  /  Roles", "shield", "ADMINISTRATION", Permission.ROLES_VIEW, shortcut="Alt+3"),
            NavItem("audit", "Audit Logs", "Administration  /  Audit Logs", "audit", "ADMINISTRATION", Permission.AUDIT_VIEW, shortcut="Alt+4"),
            NavItem("backup", "Backup & Restore", "Administration  /  Backup", "database", "ADMINISTRATION", Permission.BACKUP_CREATE, shortcut="Alt+5"),
            NavItem("password", "Change Password", "Administration  /  Password", "key", "ADMINISTRATION", Permission.PASSWORD_CHANGE_OWN, shortcut="Alt+6"),
            # Upcoming Phase 2-6 placeholders
            NavItem("masters", "Departments & Masters", "Upcoming  /  Phase 2", "building", "UPCOMING MODULES", phase_tag="P2"),
            NavItem("employees", "Employees", "Upcoming  /  Phase 2", "idcard", "UPCOMING MODULES", phase_tag="P2"),
            NavItem("salary", "Salary & Advances", "Upcoming  /  Phase 3", "wallet", "UPCOMING MODULES", phase_tag="P3"),
            NavItem("attendance", "Attendance & OT", "Upcoming  /  Phase 4", "clock", "UPCOMING MODULES", phase_tag="P4"),
            NavItem("payroll", "Monthly Payroll", "Upcoming  /  Phase 5", "calculator", "UPCOMING MODULES", phase_tag="P5"),
            NavItem("reports", "Payslips & Reports", "Upcoming  /  Phase 6", "file_text", "UPCOMING MODULES", phase_tag="P6"),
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
        sidebar.setFixedWidth(252)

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
        b_sub = QLabel(COMPANY_NAME)
        b_sub.setObjectName("BrandSubtitle")
        bl.addWidget(b_title)
        bl.addWidget(b_sub)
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

        self._pages["masters"] = PlaceholderPage(
            "Departments, Categories & Payment Modes",
            "Phase 2",
            "building",
            "Central master records used to classify Reliance Poly Pack employees and payroll groups.",
            [
                "Department master (Production, Packing, Accounts, Dispatch, etc.)",
                "Employee category master (Staff, Operator, Helper, Contract)",
                "Payment mode master (Cash, Bank Transfer, Cheque)",
            ],
        )
        self._pages["employees"] = PlaceholderPage(
            "Employee Master",
            "Phase 2",
            "idcard",
            "Single-company employee directory supporting up to 500 Reliance Poly Pack employees.",
            [
                "Employee code, personal details, joining/exit dates",
                "Department, category, and payment mode assignment",
                "Bank account details and statutory identifiers (PF / ESI / PAN)",
            ],
        )
        self._pages["salary"] = PlaceholderPage(
            "Fixed Salary, Increments & Advances",
            "Phase 3",
            "wallet",
            "Compensation setup, effective-dated salary revisions, and advance recovery tracking.",
            [
                "Fixed salary structure per employee",
                "Increment history with effective dates and audit trail",
                "Employee advance ledger and monthly installment recovery",
            ],
        )
        self._pages["attendance"] = PlaceholderPage(
            "Attendance & Overtime",
            "Phase 4",
            "clock",
            "Monthly calendar-month attendance entry and overtime tracking for up to 500 employees.",
            [
                "Present days, paid/unpaid leave, holidays, and weekly offs",
                "Overtime hours and shift tracking",
                "Fast keyboard-friendly bulk entry grid",
            ],
        )
        self._pages["payroll"] = PlaceholderPage(
            "Monthly Salary Preparation & Statutory",
            "Phase 5",
            "calculator",
            "Automated calendar-month salary calculation with statutory deductions and validations.",
            [
                "Pro-rata earnings, overtime pay, and advance deductions",
                "Configurable statutory calculation rules (PF / ESI / PT / TDS)",
                "Draft review, variance checks, and lock preparation workflow",
            ],
        )
        self._pages["reports"] = PlaceholderPage(
            "Payslips, Reports & Cash/Bank Finalisation",
            "Phase 6",
            "file_text",
            "Printable PDF payslips, Excel payroll registers, and final payout sheets.",
            [
                "PDF payslips (ReportLab) and bulk monthly printing",
                "Excel exports (OpenPyXL) for salary sheets and bank transfer files",
                "Cash vs bank finalisation summary and period lock",
            ],
        )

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

    def _on_database_restored(self, message: str) -> None:
        self._ctx.auth.set_session(None)
        self.logout_requested.emit(message, "success")
        self.close()

    def _on_logout_clicked(self) -> None:
        self._ctx.auth.logout(self._session)
        self.logout_requested.emit("You have been signed out safely.", "info")
        self.close()
