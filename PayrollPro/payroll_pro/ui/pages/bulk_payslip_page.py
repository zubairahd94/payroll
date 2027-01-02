"""Phase 6 Bulk Payslip Generation page with progress bar, combined PDF option & retry failed."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QProgressBar,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from payroll_pro.exceptions import PayrollProError
from payroll_pro.models import PayrollRecord, PayrollRun
from payroll_pro.money import format_inr
from payroll_pro.security.permissions import Permission
from payroll_pro.services.container import AppContext
from payroll_pro.ui.widgets import InfoBanner, PageHeader, make_badge, make_card


class BulkPayslipPage(QWidget):
    """Bulk generate individual (+ optional combined) payslip PDFs with progress and retry."""

    def __init__(self, ctx: AppContext, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._ctx = ctx
        self._items: list[tuple[PayrollRecord, PayrollRun]] = []
        self._failed_ids: list[int] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(12)

        root.addWidget(
            PageHeader(
                "Bulk Payslip Generation",
                "Generate all eligible payslips from Finalized/Paid payroll with progress tracking, combined PDF option, and retry.",
            )
        )

        self._banner = InfoBanner()
        root.addWidget(self._banner)

        ctrl = make_card()
        cl = QHBoxLayout(ctrl)
        cl.setContentsMargins(14, 10, 14, 10)
        cl.setSpacing(8)
        self._month = QComboBox()
        for m in range(1, 13):
            self._month.addItem(date(2000, m, 1).strftime("%B"), m)
        self._month.setCurrentIndex(date.today().month - 1)
        self._year = QSpinBox()
        self._year.setRange(2000, 2100)
        self._year.setValue(date.today().year)
        self._dept = QComboBox()
        self._dept.addItem("All Departments", None)
        load_btn = QPushButton("Load Eligible")
        load_btn.clicked.connect(self._load_rows)
        self._combine_cb = QCheckBox("Also export combined PDF")
        self._run_btn = QPushButton("Generate All")
        self._run_btn.setProperty("variant", "primary")
        self._run_btn.clicked.connect(self._on_generate_all)
        self._retry_btn = QPushButton("Retry Failed")
        self._retry_btn.setEnabled(False)
        self._retry_btn.clicked.connect(self._on_retry)

        cl.addWidget(QLabel("Month"))
        cl.addWidget(self._month)
        cl.addWidget(QLabel("Year"))
        cl.addWidget(self._year)
        cl.addWidget(self._dept, 1)
        cl.addWidget(load_btn)
        cl.addWidget(self._combine_cb)
        cl.addWidget(self._run_btn)
        cl.addWidget(self._retry_btn)
        root.addWidget(ctrl)

        self._progress = QProgressBar()
        self._progress.setValue(0)
        root.addWidget(self._progress)

        stats = QHBoxLayout()
        self._ok_badge = make_badge("Succeeded: 0", "success")
        self._fail_badge = make_badge("Failed: 0", "danger")
        self._elig_badge = make_badge("Eligible: 0", "info")
        stats.addWidget(self._elig_badge)
        stats.addWidget(self._ok_badge)
        stats.addWidget(self._fail_badge)
        stats.addStretch()
        root.addLayout(stats)

        card = make_card()
        tl = QVBoxLayout(card)
        tl.setContentsMargins(14, 10, 14, 10)
        self._table = QTableWidget(0, 6)
        self._table.setHorizontalHeaderLabels(["Emp ID", "Employee", "Department", "Net Salary", "Result", "File / Message"])
        self._table.setAlternatingRowColors(True)
        self._table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._table.verticalHeader().setVisible(False)
        th = self._table.horizontalHeader()
        for c in (0, 1, 2, 3, 4):
            th.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        th.setSectionResizeMode(5, QHeaderView.ResizeMode.Stretch)
        tl.addWidget(self._table, 1)
        root.addWidget(card, 1)

    def refresh(self) -> None:
        self._banner.clear()
        session = self._ctx.auth.current_session
        if session is None:
            return
        can_gen = session.has_permission(Permission.PAYSLIP_GENERATE)
        self._run_btn.setEnabled(can_gen)
        try:
            depts = self._ctx.masters.list_departments(session)
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        cur_d = self._dept.currentData()
        self._dept.blockSignals(True)
        self._dept.clear()
        self._dept.addItem("All Departments", None)
        for d in depts:
            self._dept.addItem(d.name, d.id)
        self._dept.setCurrentIndex(max(0, self._dept.findData(cur_d)))
        self._dept.blockSignals(False)
        self._load_rows()

    def _load_rows(self) -> None:
        session = self._ctx.auth.current_session
        if session is None:
            return
        d = self._dept.currentData()
        try:
            self._items = self._ctx.payslips.list_eligible_records(
                session,
                year=self._year.value(),
                month=int(self._month.currentData()),
                department_id=int(d) if d is not None else None,
            )
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return
        self._elig_badge.setText(f"Eligible: {len(self._items)}")
        self._ok_badge.setText("Succeeded: 0")
        self._fail_badge.setText("Failed: 0")
        self._failed_ids = []
        self._retry_btn.setEnabled(False)
        self._table.setRowCount(len(self._items))
        for i, (rec, _run) in enumerate(self._items):
            self._table.setItem(i, 0, QTableWidgetItem(rec.emp_code))
            self._table.setItem(i, 1, QTableWidgetItem(rec.employee_name))
            self._table.setItem(i, 2, QTableWidgetItem(rec.department_name))
            ni = QTableWidgetItem(format_inr(rec.net_salary_paise))
            ni.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self._table.setItem(i, 3, ni)
            self._table.setItem(i, 4, QTableWidgetItem("Ready"))
            self._table.setItem(i, 5, QTableWidgetItem("—"))

    def _execute(self, ids: list[int]) -> None:
        if not ids:
            return
        combine_path: Path | None = None
        if self._combine_cb.isChecked():
            dest, _ = QFileDialog.getSaveFileName(
                self, "Save Combined Payslips PDF",
                f"Payslips_{self._year.value()}_{int(self._month.currentData()):02d}_Combined.pdf",
                "PDF (*.pdf)",
            )
            if dest:
                combine_path = Path(dest)
        self._progress.setMaximum(len(ids))
        self._progress.setValue(0)

        def _prog(cur: int, tot: int, _label: str) -> None:
            self._progress.setValue(cur)
            QApplication.processEvents()

        try:
            ok_list, fail_list, combined_out = self._ctx.payslips.generate_bulk(
                self._ctx.auth.current_session,
                payroll_record_ids=ids,
                combine_pdf_path=combine_path,
                progress_cb=_prog,
            )
        except PayrollProError as exc:
            self._banner.set_message(str(exc), "danger")
            return

        ok_by_rec = {p.payroll_record_id: p for p in ok_list}
        fail_by_rec = {rid: msg for rid, msg in fail_list}
        self._failed_ids = [rid for rid, _ in fail_list]
        self._retry_btn.setEnabled(bool(self._failed_ids))
        self._ok_badge.setText(f"Succeeded: {len(ok_list)}")
        self._fail_badge.setText(f"Failed: {len(fail_list)}")

        for i, (rec, _run) in enumerate(self._items):
            if rec.id in ok_by_rec:
                ps = ok_by_rec[rec.id]
                st = QTableWidgetItem(f"OK (v{ps.version})")
                st.setForeground(Qt.GlobalColor.darkGreen)
                self._table.setItem(i, 4, st)
                self._table.setItem(i, 5, QTableWidgetItem(ps.file_path))
            elif rec.id in fail_by_rec:
                st = QTableWidgetItem("Failed")
                st.setForeground(Qt.GlobalColor.red)
                self._table.setItem(i, 4, st)
                self._table.setItem(i, 5, QTableWidgetItem(fail_by_rec[rec.id]))

        msg = f"Bulk generation finished: {len(ok_list)} succeeded, {len(fail_list)} failed."
        if combined_out:
            msg += f" Combined PDF: {combined_out}"
        self._banner.set_message(msg, "success" if not fail_list else "warning")

    def _on_generate_all(self) -> None:
        self._execute([rec.id for rec, _run in self._items])

    def _on_retry(self) -> None:
        self._execute(list(self._failed_ids))
