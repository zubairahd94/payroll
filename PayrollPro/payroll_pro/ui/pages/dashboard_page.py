"""Executive Dashboard page displaying live Phase 1 metrics and audit activity."""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from payroll_pro.exceptions import PayrollProError
from payroll_pro.security.permissions import Permission
from payroll_pro.services.container import AppContext
from payroll_pro.time_utils import format_display_timestamp
from payroll_pro.ui import theme
from payroll_pro.ui.icons import render_icon
from payroll_pro.ui.widgets import InfoBanner, PageHeader, StatCard, make_badge, make_card


def _format_bytes(size: int) -> str:
    if size < 1024:
        return f"{size} B"
    if size < 1024 * 1024:
        return f"{size / 1024:.1f} KB"
    return f"{size / (1024 * 1024):.2f} MB"


class DashboardPage(QWidget):
    """Main landing workspace with real KPIs, system health, quick actions, and roadmap."""

    def __init__(
        self,
        ctx: AppContext,
        navigate_cb: Callable[[str], None],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self._navigate = navigate_cb

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        outer.addWidget(scroll)

        content = QWidget()
        self._root = QVBoxLayout(content)
        self._root.setContentsMargins(24, 20, 24, 24)
        self._root.setSpacing(18)
        scroll.setWidget(content)

        # Header
        header = PageHeader(
            "Dashboard Overview",
            "Live summary across Phase 1–7: employees, compensation, attendance, overtime, monthly payroll, payslips, users, and database health.",
        )
        self._refresh_btn = QPushButton("Refresh")
        self._refresh_btn.setIcon(render_icon("refresh", theme.TEXT_SECONDARY, 15))
        self._refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._refresh_btn.clicked.connect(self.refresh)
        header.actions_layout.addWidget(self._refresh_btn)
        self._root.addWidget(header)

        self._banner = InfoBanner()
        self._root.addWidget(self._banner)

        # KPI Grid (4 cards)
        kpi_grid = QGridLayout()
        kpi_grid.setSpacing(14)
        self._card_employees = StatCard("EMPLOYEES", "0", "0 active • 0 inactive", "idcard", "#2563EB")
        self._card_salary = StatCard("SALARY ASSIGNED", "0", "0 pending revisions", "wallet", "#059669")
        self._card_advances = StatCard("OUTSTANDING ADVANCE", "₹0.00", "0 pending requests", "clock", "#D97706")
        self._card_users = StatCard("SYSTEM USERS", "0", "0 active • 0 locked", "users", "#7C3AED")
        kpi_grid.addWidget(self._card_employees, 0, 0)
        kpi_grid.addWidget(self._card_salary, 0, 1)
        kpi_grid.addWidget(self._card_advances, 0, 2)
        kpi_grid.addWidget(self._card_users, 0, 3)
        self._root.addLayout(kpi_grid)

        # Today's Attendance Summary Strip (Phase 4)
        att_card = make_card()
        att_layout = QVBoxLayout(att_card)
        att_layout.setContentsMargins(20, 14, 20, 14)
        att_layout.setSpacing(10)
        att_hdr = QHBoxLayout()
        att_title = QLabel("Today's Attendance Summary")
        att_title.setObjectName("CardTitle")
        att_hdr.addWidget(att_title)
        att_hdr.addStretch()
        self._open_att_btn = QPushButton("Open Attendance →")
        self._open_att_btn.setProperty("variant", "ghost")
        self._open_att_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._open_att_btn.clicked.connect(lambda: self._navigate("attendance_daily"))
        att_hdr.addWidget(self._open_att_btn)
        att_layout.addLayout(att_hdr)

        att_grid = QHBoxLayout()
        att_grid.setSpacing(8)
        self._att_tiles: dict[str, QLabel] = {}
        att_specs = [
            ("active", "Active Employees", theme.PRIMARY_SOFT, theme.PRIMARY_BORDER, theme.PRIMARY_PRESSED),
            ("present", "Present Today", theme.SUCCESS_BG, theme.SUCCESS_BORDER, theme.SUCCESS_TEXT),
            ("absent", "Absent Today", theme.DANGER_BG, theme.DANGER_BORDER, theme.DANGER_TEXT),
            ("leave", "On Leave", theme.WARNING_BG, theme.WARNING_BORDER, theme.WARNING_TEXT),
            ("wo", "Weekly Off", theme.BG_SUBTLE, theme.BORDER, theme.TEXT_SECONDARY),
            ("holiday", "Holiday", theme.BG_SUBTLE, theme.BORDER, theme.TEXT_SECONDARY),
            ("pending_ot", "Pending OT", theme.PRIMARY_SOFT, theme.PRIMARY_BORDER, theme.PRIMARY_PRESSED),
        ]
        for key, label, bg, brd, fg in att_specs:
            tile = QFrame()
            tile.setStyleSheet(f"background: {bg}; border: 1px solid {brd}; border-radius: 7px;")
            tl = QVBoxLayout(tile)
            tl.setContentsMargins(10, 8, 10, 8)
            tl.setSpacing(2)
            v = QLabel("0")
            v.setStyleSheet(f"font-size: 18px; font-weight: 700; color: {fg}; border: none; background: transparent;")
            k = QLabel(label)
            k.setStyleSheet(f"font-size: 10.5px; font-weight: 600; color: {theme.TEXT_SECONDARY}; border: none; background: transparent;")
            tl.addWidget(v)
            tl.addWidget(k)
            att_grid.addWidget(tile, 1)
            self._att_tiles[key] = v
        att_layout.addLayout(att_grid)
        self._root.addWidget(att_card)

        # Middle split: Company & System Info + Quick Actions
        mid_row = QHBoxLayout()
        mid_row.setSpacing(14)

        sys_card = make_card()
        sys_layout = QVBoxLayout(sys_card)
        sys_layout.setContentsMargins(20, 16, 20, 16)
        sys_layout.setSpacing(10)
        sys_title_row = QHBoxLayout()
        sys_title = QLabel("Company & Database Configuration")
        sys_title.setObjectName("CardTitle")
        sys_title_row.addWidget(sys_title)
        sys_title_row.addStretch()
        self._health_badge = make_badge("Healthy", "success")
        sys_title_row.addWidget(self._health_badge)
        sys_layout.addLayout(sys_title_row)

        self._sys_grid = QGridLayout()
        self._sys_grid.setHorizontalSpacing(18)
        self._sys_grid.setVerticalSpacing(8)
        self._sys_values: dict[str, QLabel] = {}
        rows = [
            ("company", "Company Name"),
            ("period", "Salary Period"),
            ("payroll", "Current Payroll"),
            ("capacity", "Employee Capacity"),
            ("masters", "Reference Masters"),
            ("db_size", "Database Size"),
            ("schema", "Schema Version"),
            ("last_backup", "Last Backup"),
            ("audit_count", "Audit Events"),
            ("db_path", "Database File"),
        ]
        for idx, (key, label) in enumerate(rows):
            k_lbl = QLabel(label)
            k_lbl.setStyleSheet(f"color: {theme.TEXT_MUTED}; font-size: 12px; font-weight: 600;")
            v_lbl = QLabel("—")
            v_lbl.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            v_lbl.setWordWrap(True)
            v_lbl.setStyleSheet(f"color: {theme.TEXT_PRIMARY}; font-size: 12.5px; font-weight: 600;")
            self._sys_grid.addWidget(k_lbl, idx, 0, Qt.AlignmentFlag.AlignTop)
            self._sys_grid.addWidget(v_lbl, idx, 1, Qt.AlignmentFlag.AlignTop)
            self._sys_values[key] = v_lbl
        self._sys_grid.setColumnStretch(1, 1)
        sys_layout.addLayout(self._sys_grid)
        sys_layout.addStretch()
        mid_row.addWidget(sys_card, 3)

        qa_card = make_card()
        qa_layout = QVBoxLayout(qa_card)
        qa_layout.setContentsMargins(20, 16, 20, 16)
        qa_layout.setSpacing(10)
        qa_title = QLabel("Quick Actions")
        qa_title.setObjectName("CardTitle")
        qa_sub = QLabel("Shortcuts available for your assigned role.")
        qa_sub.setObjectName("CardSubtitle")
        qa_layout.addWidget(qa_title)
        qa_layout.addWidget(qa_sub)

        self._qa_buttons: dict[str, QPushButton] = {}
        actions = [
            ("salary_structure", "Salary Structure Master", "wallet", Permission.SALARY_VIEW),
            ("salary_revision", "Salary Revision & Increments", "calculator", Permission.SALARY_VIEW),
            ("employee_advances", "Employee Advances", "clock", Permission.ADVANCES_VIEW),
            ("financial_ledger", "Employee Financial Ledger", "audit", Permission.SALARY_VIEW),
            ("employees", "Employee Master", "idcard", Permission.EMPLOYEES_VIEW),
            ("backup", "Backup & Restore Database", "database", Permission.BACKUP_CREATE),
        ]
        for key, text, icon_name, _perm in actions:
            btn = QPushButton(f"  {text.replace('&', '&&')}")
            btn.setIcon(render_icon(icon_name, theme.PRIMARY, 16))
            btn.setMinimumHeight(34)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setStyleSheet("text-align: left; padding-left: 12px;")
            btn.clicked.connect(lambda _checked=False, k=key: self._navigate(k))
            qa_layout.addWidget(btn)
            self._qa_buttons[key] = btn
        self._qa_perms = {k: perm for k, _t, _i, perm in actions}
        qa_layout.addStretch()
        mid_row.addWidget(qa_card, 2)
        self._root.addLayout(mid_row)

        # Recent Audit Activity Card
        audit_card = make_card()
        audit_layout = QVBoxLayout(audit_card)
        audit_layout.setContentsMargins(20, 16, 20, 16)
        audit_layout.setSpacing(10)
        a_hdr = QHBoxLayout()
        a_title = QLabel("Recent Audit Activity")
        a_title.setObjectName("CardTitle")
        a_hdr.addWidget(a_title)
        a_hdr.addStretch()
        self._view_all_audit_btn = QPushButton("View All Logs →")
        self._view_all_audit_btn.setProperty("variant", "ghost")
        self._view_all_audit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._view_all_audit_btn.clicked.connect(lambda: self._navigate("audit"))
        a_hdr.addWidget(self._view_all_audit_btn)
        audit_layout.addLayout(a_hdr)

        self._audit_restricted_lbl = QLabel(
            "Audit log details are visible only to Administrator and Payroll Manager roles."
        )
        self._audit_restricted_lbl.setStyleSheet(
            f"color: {theme.TEXT_MUTED}; font-size: 12.5px; padding: 12px 0;"
        )
        audit_layout.addWidget(self._audit_restricted_lbl)

        self._audit_table = QTableWidget(0, 5)
        self._audit_table.setHorizontalHeaderLabels(["Timestamp", "User", "Action", "Target", "Status"])
        self._audit_table.setAlternatingRowColors(True)
        self._audit_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._audit_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._audit_table.verticalHeader().setVisible(False)
        self._audit_table.setMinimumHeight(200)
        hdr = self._audit_table.horizontalHeader()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        audit_layout.addWidget(self._audit_table)
        self._root.addWidget(audit_card)

        # Development Roadmap Strip
        road_card = make_card()
        road_layout = QVBoxLayout(road_card)
        road_layout.setContentsMargins(20, 14, 20, 14)
        road_layout.setSpacing(10)
        r_title = QLabel("Payroll Pro Implementation Roadmap")
        r_title.setObjectName("CardTitle")
        road_layout.addWidget(r_title)

        phases_row = QHBoxLayout()
        phases_row.setSpacing(8)
        phases = [
            ("P1", "Foundation & Security", "COMPLETE"),
            ("P2", "Masters & Employees", "COMPLETE"),
            ("P3", "Salary & Advances", "COMPLETE"),
            ("P4", "Attendance & OT", "COMPLETE"),
            ("P5", "Monthly Payroll", "COMPLETE"),
            ("P6", "Payslips & Reports", "COMPLETE"),
            ("P7", "Testing & EXE", "ACTIVE"),
        ]
        for code, name, state in phases:
            active = state in ("ACTIVE", "COMPLETE")
            chip = QFrame()
            chip.setStyleSheet(
                f"background-color: {theme.PRIMARY_SOFT if state == 'ACTIVE' else (theme.SUCCESS_BG if state == 'COMPLETE' else theme.BG_SUBTLE)};"
                f"border: 1px solid {theme.PRIMARY_BORDER if state == 'ACTIVE' else (theme.SUCCESS_BORDER if state == 'COMPLETE' else theme.BORDER)};"
                "border-radius: 7px;"
            )
            cl = QVBoxLayout(chip)
            cl.setContentsMargins(10, 7, 10, 7)
            cl.setSpacing(2)
            c_lbl = QLabel(f"{code} • {state}")
            c_lbl.setStyleSheet(
                f"font-size: 10px; font-weight: 700; border: none; background: transparent;"
                f"color: {theme.PRIMARY_PRESSED if state == 'ACTIVE' else (theme.SUCCESS_TEXT if state == 'COMPLETE' else theme.TEXT_MUTED)};"
            )
            n_lbl = QLabel(name)
            n_lbl.setStyleSheet(
                f"font-size: 11.5px; font-weight: 600; border: none; background: transparent;"
                f"color: {theme.TEXT_PRIMARY if active else theme.TEXT_SECONDARY};"
            )
            cl.addWidget(c_lbl)
            cl.addWidget(n_lbl)
            phases_row.addWidget(chip)
        road_layout.addLayout(phases_row)
        self._root.addWidget(road_card)

    def refresh(self) -> None:
        self._banner.clear()
        session = self._ctx.auth.current_session
        if session is None:
            return
        try:
            summary = self._ctx.dashboard.get_summary(session)
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return

        from payroll_pro.money import format_inr

        self._card_employees.update_values(
            str(summary.total_employees),
            f"{summary.active_employees} active  •  {summary.inactive_employees} inactive",
        )
        self._card_salary.update_values(
            str(summary.employees_with_salary),
            f"{summary.pending_revisions} pending revision(s)",
        )
        self._card_advances.update_values(
            format_inr(summary.outstanding_advance_paise),
            f"{summary.pending_advances} pending advance request(s)",
        )
        self._card_users.update_values(
            str(summary.total_users),
            f"{summary.active_users} active  •  {summary.active_admins} admin(s)  •  {summary.locked_users} locked",
        )

        self._att_tiles["active"].setText(str(summary.active_employees))
        self._att_tiles["present"].setText(str(summary.present_today))
        self._att_tiles["absent"].setText(str(summary.absent_today))
        self._att_tiles["leave"].setText(str(summary.on_leave_today))
        self._att_tiles["wo"].setText(str(summary.weekly_off_today))
        self._att_tiles["holiday"].setText(str(summary.holiday_today))
        self._att_tiles["pending_ot"].setText(str(summary.pending_overtime))
        self._open_att_btn.setVisible(session.has_permission(Permission.ATTENDANCE_VIEW))

        self._sys_values["company"].setText(summary.company_name)
        self._sys_values["period"].setText(f"Calendar Month ({summary.salary_period_label})")
        self._sys_values["payroll"].setText(
            f"{summary.current_payroll_status}  ({summary.current_payroll_count} emp, Net {format_inr(summary.current_payroll_net_paise)})"
            if summary.current_payroll_count
            else summary.current_payroll_status
        )
        self._sys_values["capacity"].setText(f"{summary.total_employees} / {summary.max_employees} employees")
        self._sys_values["masters"].setText(
            f"{summary.total_departments} depts • {summary.total_categories} categories • {summary.total_payment_modes} modes"
        )
        self._sys_values["db_size"].setText(_format_bytes(summary.db_size_bytes))
        self._sys_values["schema"].setText(f"v{summary.schema_version} (SQLite 3, WAL mode)")
        self._sys_values["last_backup"].setText(
            f"{format_display_timestamp(summary.last_backup_at)} ({summary.total_backups} file(s))"
            if summary.last_backup_at
            else f"None ({summary.total_backups} file(s))"
        )
        self._sys_values["audit_count"].setText(
            f"{summary.total_audit_events} total ({summary.today_audit_events} today)"
        )
        self._sys_values["db_path"].setText(summary.db_path)

        is_ok = summary.db_integrity == "Healthy"
        self._health_badge.setText("Healthy" if is_ok else "Check Needed")
        self._health_badge.setStyleSheet(
            f"background-color: {theme.SUCCESS_BG if is_ok else theme.DANGER_BG};"
            f"color: {theme.SUCCESS_TEXT if is_ok else theme.DANGER_TEXT};"
            f"border: 1px solid {theme.SUCCESS_BORDER if is_ok else theme.DANGER_BORDER};"
            "border-radius: 10px; padding: 2px 9px; font-size: 11px; font-weight: 700;"
        )

        # Quick action gating
        for key, btn in self._qa_buttons.items():
            allowed = session.has_permission(self._qa_perms[key])
            btn.setEnabled(allowed)
            btn.setVisible(allowed or key != "audit")

        can_audit = session.has_permission(Permission.AUDIT_VIEW)
        self._audit_restricted_lbl.setVisible(not can_audit)
        self._audit_table.setVisible(can_audit)
        self._view_all_audit_btn.setVisible(can_audit)

        self._audit_table.setRowCount(0)
        if can_audit:
            for row_idx, entry in enumerate(summary.recent_logs):
                self._audit_table.insertRow(row_idx)
                target = f"{entry.entity_type}:{entry.entity_id}" if entry.entity_id else (entry.entity_type or "—")
                self._audit_table.setItem(row_idx, 0, QTableWidgetItem(format_display_timestamp(entry.timestamp)))
                self._audit_table.setItem(row_idx, 1, QTableWidgetItem(entry.actor_username))
                self._audit_table.setItem(row_idx, 2, QTableWidgetItem(entry.action))
                self._audit_table.setItem(row_idx, 3, QTableWidgetItem(target))
                status_item = QTableWidgetItem(entry.status)
                status_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if entry.status == "SUCCESS":
                    status_item.setForeground(Qt.GlobalColor.darkGreen)
                elif entry.status in ("FAILED", "DENIED"):
                    status_item.setForeground(Qt.GlobalColor.red)
                elif entry.status == "WARNING":
                    status_item.setForeground(Qt.GlobalColor.darkYellow)
                self._audit_table.setItem(row_idx, 4, status_item)
