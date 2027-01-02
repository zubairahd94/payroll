# Payroll Pro — Reliance Poly Pack

Desktop payroll management application built with **Python 3.12**, **PySide6**, **SQLite (`sqlite3`)**, **OpenPyXL**, and **ReportLab**.

> **Current Status:** **Phase 1–7 Release v7.0.0 Complete (Linux Verified)** — all modules across Phases 1–7 implemented, **90/90 tests passing**, 500-employee benchmarks verified, security audited, and full Windows packaging scripts (`PayrollPro.spec`, `installer/PayrollPro.iss`, `build_windows.bat`) ready. **Native Windows `.exe` compilation & Windows 10/11 install/uninstall testing must be performed on a Windows PC** (see [docs/INSTALLATION_GUIDE.md](docs/INSTALLATION_GUIDE.md) and [docs/TESTING_REPORT.md](docs/TESTING_REPORT.md)).

---

## Application Configuration

| Setting | Value |
| :--- | :--- |
| Version | `7.0.0 (Phase 7 Release)` |
| Company | Reliance Poly Pack |
| Deployment | Single computer, single company |
| Employee Capacity | Benchmarked with 500 employees |
| Salary Period | Calendar month |
| Database | SQLite 3 (`payroll_pro.db`, schema v6, WAL mode, foreign keys ON) |
| Packaged Data Location (Windows) | `%LOCALAPPDATA%\PayrollPro` (`data/`, `backups/`, `archive/`, optional `config.json`) |
| Monetary Storage | Exact integer paise (`INTEGER`) with `Decimal` `ROUND_HALF_UP` math |
| Sequence Codes | `RPP-XXXX`, `SAL-XXXX`, `REV-XXXX`, `ADV-XXXX`, `RCV-XXXX`, `SHF-XXXX`, `OT-XXXX`, `LV-XXXX`, `IMP-XXXX`, `SCH-XXXX`, `PR-YYYYMM-XXXX`, `PS-XXXX` |
| Password Hashing | Python stdlib `hashlib.scrypt` with random 16-byte salt |

---

## Completed Phases

### Phase 1: Foundation & Security
- First-time Administrator setup, secure salted `scrypt` login/logout, 5-attempt lockout (15 min), inactive account blocking, forced password change on reset.
- Multiple users, RBAC matrix (`Administrator`, `Payroll Manager`, `Data Entry`, `Viewer`), last active administrator protection.
- Searchable, filterable, paginated immutable audit logs with JSON metadata inspector.
- Manual online SQLite backup & restore with `PRAGMA integrity_check`, SHA-256 checksum, automatic pre-restore safety backup, and automatic migration when restoring older v1/v2 backups.

### Phase 2: Master Management & Employee Management
- **Department Master**, **Employee Category Master** (`ESI`, `PF`, `ESI + PF`, `Non`), and **Payment Mode Master** (`Cash`, `Bank`) with CRUD, search/filter, duplicate protection, and activate/deactivate confirmations.
- **Employee Master** with auto-generated `RPP-XXXX` IDs, basic profile details, search/multi-filter, pagination (50/page), deactivation/reactivation with reason, and immutable **Employee Change History**.
- **5 Employee Reports**: Employee Master, Department-wise, Category-wise, Active, Inactive (Excel, PDF, Print).

### Phase 3: Salary Structure, Salary Revision & Employee Advances
- **Salary Structure Master** (`SAL-XXXX`):
  - Default Earnings: Basic Salary, House Rent Allowance (HRA), Conveyance Allowance, Other Allowance, Special Allowance.
  - Default Deductions: PF, ESI, Professional Tax, Other Deductions.
  - **Configurable Salary Components** (add/edit/activate/deactivate Earnings & Deductions).
  - **Configurable Statutory Rules** (`PF`, `ESI`, `PT`) — **no hardcoded statutory percentages**; all rules start disabled at `0.00%` and are stored separately from manual deductions.
  - Live `Gross = Total Earnings`, `Total Deductions = Sum(Deductions)`, `Net = Gross - Total Deductions`.
  - Versioned history (editing creates a new version; historical salary records are never overwritten).
- **Employee Salary Revision** (`REV-XXXX`):
  - Displays current salary side-by-side with revised components.
  - Calculates exact `Increment Amount` and `Increment % = (Increment / Previous Gross) × 100`.
  - Approval workflow (`Pending` → `Approved` / `Rejected`); approving atomically creates a new salary structure version and records approver/timestamp.
- **Employee Advances** (`ADV-XXXX`):
  - Status lifecycle: `Pending`, `Approved`, `Rejected`, `Paid`, `Partially Recovered`, `Fully Recovered`.
  - **Only `Approved` advances can be marked as `Paid`.**
  - Payment mode (`Cash` / `Bank`), unique reference validation, approval & payment tracking.
- **Advance Recovery** (`RCV-XXXX`):
  - Displays exact `Outstanding = Total Paid Advances - Total Recoveries`.
  - Supports **partial and full recovery** with FIFO allocation (or targeted advance selection).
  - Blocks recoveries exceeding balance, blocks recovery of Pending/Rejected/Approved advances, prevents duplicate recovery references/entries, and preserves immutable transaction history (no deletes).
- **Employee Financial Ledger**:
  - Unified statement displaying employee profile, current salary & history, revisions, advances, recoveries, outstanding balance, and chronological date-wise transaction history with running balance.
- **9 Salary & Advance Reports** (Excel `.xlsx`, PDF `.pdf`, and Print):
  - Salary: Employee-wise Salary Structure, Department-wise Salary Summary, Salary Revision Report, Increment Report.
  - Advance: Employee-wise Advance Statement, Outstanding Advance Report, Advance Payment Report, Advance Recovery Report, Pending Approval Report.
- **Strictly excluded from Phase 3:** Attendance, overtime, leave management, monthly payroll processing, payslip generation, and salary disbursement processing (Phases 4–6).

### Phase 4: Attendance, Shift & Overtime Management
- **Attendance Settings**: Administrator-configured working days, weekly off days, full/half-day working minutes, grace period, duplicate punch window, overtime eligibility, minimum OT minutes, and Normal Day / Weekly Off / Holiday OT rates. **No hardcoded company working hours or statutory/OT rates** (all default to `0` / disabled).
- **Shift Master (`SHF-XXXX`)**: Create/edit/activate/deactivate regular and **overnight shifts**; assign shifts individually or by department/bulk with preserved history.
- **Daily Attendance Entry**: Individual, bulk, and department-wise entry with duplicate prevention per `(employee, date, shift)`, statuses (`Present`, `Absent`, `Half Day`, `Weekly Off`, `Holiday`, `Leave`, `Work From Home`), manual corrections with immutable `attendance_history` diffs, and approval workflow.
- **Biometric Attendance Import (`IMP-XXXX`)**: CSV and Excel (`.xlsx`) log import with flexible column mapping, duplicate punch filtering, missing-punch detection, preview table, exportable error report (`.xlsx`/`.csv`), and atomic commit. Includes an abstract `BiometricSourceAdapter` interface ready for future verified hardware integration — **direct eSSL LAN communication is NOT implemented** in Phase 4.
- **Attendance Processing Engine**: First In, Last Out, Gross/Break/Net hours, Late Arrival, Early Departure, Shortage, Extra Hours, overnight shift wrap, holiday & weekly off handling.
- **Overtime Management (`OT-XXXX`)**: Normal Day, Weekly Off, and Holiday overtime with configurable rates and lifecycle (`Pending`, `Approved`, `Rejected`, `Paid`). **Only `Approved` OT is eligible for Phase 5 payroll.**
- **Holiday Master & Basic Leave Register (`LV-XXXX`)**: Holidays (`Public`, `Company`, `Festival`, `Optional`) and basic leaves (`Casual Leave`, `Sick Leave`, `Earned Leave`, `Loss of Pay`, `Other Leave`) with approval workflow (no accrual/balance engine in Phase 4).
- **12 Attendance Reports** (date range, department, and employee filters; Excel `.xlsx`, PDF `.pdf`, and Print): Daily Attendance, Monthly Attendance, Employee Attendance Register, Department-wise Attendance, Present / Absent, Late Arrival, Early Departure, Missing Punch, Overtime, Holiday Attendance, Weekly Off Attendance, and Leave Register.
- **Dashboard Summary**: Live Today's Attendance Summary strip (Active Employees, Present Today, Absent Today, On Leave, Weekly Off, Holiday, Pending OT).
- **Strictly excluded from Phase 4:** Monthly payroll processing, attendance-based salary calculation, payslips, salary disbursement, statutory payroll deduction processing, and unverified direct eSSL LAN API integration.

### Phase 5: Monthly Payroll Processing & Salary Calculation Engine
- **Payroll Settings**: Administrator-configured default payroll month/year, salary calculation method (`CALENDAR_DAYS`, `FIXED_DAYS`, `WORKING_DAYS`), standard monthly working days, rounding mode (`NONE`, `NEAREST_RUPEE`, `ROUND_UP`, `ROUND_DOWN`), cut-off day, default payment mode, approval requirement, and auto-inclusion toggles for Approved OT and recovery schedules. **No hardcoded company policies or statutory rates.**
- **Configurable Statutory Rules (`PF`, `ESI`, `PT`)**: Effective-dated rules with eligible employee categories, wage ceilings/limits (PF cap vs ESI eligibility threshold), separate **Employee & Employer** percentages or fixed amounts, and immutable statutory change history. All rules start disabled at `0.00%` / `₹0.00`. Employer contributions are stored separately and never deducted from employee Net Salary.
- **Monthly Payroll Generation (`PR-YYYYMM-XXXX`)**: Generate for all active employees (+ mid-month leavers), department-wise, or individual employee. Preview breakdown, recalculate draft/calculated/reopened runs, and prevent duplicate employee-month payroll (`UNIQUE(period_year, period_month, employee_id)`).
- **Attendance, Revision, OT & Advance Integration**:
  - Decimal-safe integer paise math with joiner/leaver active-window proration and **zero double-deduction** of weekly offs, paid holidays, or `Absent` + LOP leave on the same date.
  - Effective-dated salary structure lookup (`effective_date <= period_end`) so future-dated revisions never leak backwards.
  - Approved Phase 4 overtime linked via `overtime_id UNIQUE` to prevent duplicate payouts; marked `Paid` automatically when payroll is paid.
  - Approved recurring **Advance Recovery Schedules (`SCH-XXXX`)** + authorized manual adjustment capped at outstanding balance; when payroll is marked `Paid`, recoveries post atomically into `advance_recoveries` + `advance_recovery_allocations` so the **Employee Financial Ledger** stays in exact sync.
- **Validations & Controlled Workflow**:
  - Checks missing salary structure, missing attendance, missing punches, unapproved OT, pending revisions, invalid status, duplicate payroll, invalid advance recovery, missing statutory config, and negative net salary. Critical `ERROR`s block approval/finalisation; `WARNING`s can be overridden with remarks by authorized users.
  - Workflow: `Draft → Calculated → Pending Approval → Approved → Finalized → Paid`. Finalized runs are locked against silent edits; controlled reopening (`Reopened`) requires `payroll.reopen` permission and a mandatory reason. `Paid` runs cannot be reopened.
- **Monthly Payroll Register**: 18-column employee register, department-wise summary, monthly totals, and separate employer statutory contribution summary.
- **11 Payroll Reports** (Excel `.xlsx`, PDF `.pdf`, and Print): Monthly Payroll Register, Employee Salary Statement, Department-wise Payroll Summary, Gross Salary, Net Salary, Deduction, Overtime Payment, LOP, Advance Recovery, Employer Contribution, and Payroll Status.
- **Strictly excluded from Phase 5:** Payslip PDF design/bulk distribution, bank salary transfer files, direct bank integration, automated email distribution, TDS annual tax computation, and Form 16 generation (Phases 6+).

### Phase 6: Payslip Generation, Salary Reports & Payroll Documents
- **Company Payslip Settings**: Administrator-configured company name, address, logo upload, phone, email, payslip title, currency symbol, authorized signatory name/designation, footer text, paper size (`A4` / `LETTER`), configurable local archive folder, and employer contribution visibility toggle.
- **Individual Payslip Generation (`PS-XXXX`) & Preview/Print**: Side-by-side earnings/deductions layout, attendance summary, Indian Rupee amount in words (`paise_to_words`), signatory block, generation date & version. HTML preview with direct Qt print dialog. Uses ReportLab (`Rs. ` prefix in built-in Helvetica PDF font for cross-platform compatibility).
- **Bulk Payslip Generation**: Filter by month/year/department, progress bar, succeeded/failed counters, retry failed button, individual PDFs archived under `<archive>/<FY>/<YYYY-MM>/<EMP_CODE>/Payslip_<CODE>_<YYYYMM>_v<V>.pdf`, plus optional combined multi-page PDF. **Strictly restricted to `Finalized` or `Paid` payroll runs** — never Draft or unapproved.
- **Payslip History & Document Archive**: Filter by year, month, Indian financial year (`FY2026-27`), department, latest-only flag, and employee/code search. Preserves older versions (`is_latest = 0`) when payroll is reopened and revised (`v1`, `v2`, ...). Reopen/recalculate preserves historical payslip snapshots via nullable `ON DELETE SET NULL` foreign keys.
- **Salary Payment Register**: Tracks `Pending`, `Paid`, `Failed`, and `Cancelled` payments independently of payslip generation (**never auto-marks Paid on payslip generation; never initiates actual bank transfers**). Supports sync from finalized payroll (defaulting to `PayrollSettings.default_payment_mode_id`), individual & bulk status updates, Cash/Bank modes, and unique transaction reference enforcement.
- **Bank Salary Transfer Export**: Securely stores employee bank details locally, displays **masked account numbers and IFSC (`****1234`)** in normal UI screens, and **never logs raw account numbers or IFSC in audit logs**. Supports admin-configurable Excel (`.xlsx`) and CSV column-mapping templates (generic defaults only — no invented bank-specific upload format).
- **12 Management Reports** (period, department, and employee filters; Excel `.xlsx`, PDF `.pdf`, and Print): Monthly Salary Summary, Employee Salary Statement, Department-wise Salary Summary, Annual Salary Summary, Salary Payment Register, Pending Salary Payment, Paid Salary, Failed Payment, Overtime Payment Summary, Advance Recovery Summary, Employee Deduction Summary, and Employer Contribution Summary.
- **Strictly excluded from Phase 6:** Windows EXE packaging via PyInstaller (Phase 7), actual bank API transfers, automated email distribution, TDS annual tax computation, and Form 16 generation.

---

## Installation & Launch

### Windows (PowerShell)

```powershell
cd PayrollPro
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
python main.py
```

### Windows (Command Prompt / cmd)

```cmd
cd PayrollPro
py -3.12 -m venv .venv
.venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r requirements.txt
python main.py
```

### Linux / macOS

```bash
cd PayrollPro
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
python main.py
```

---

## Running Automated Tests

```bash
pytest -v
```

### Test Environment Note

- Automated tests (**90 / 90 passed** across 32 test modules), 500-employee performance benchmarks, static security audit (103 files), and offscreen PySide6 UI screenshot checks (+ sample A4 PDF visual check) were executed on **Linux (Python 3.12.16, PySide6 6.12.1, OpenPyXL 3.1.5, ReportLab 5.2.0, pytest 9.2.0, SQLite 3.45.1)**.
- **Testing & native `.exe` compilation have not yet been performed on Windows.** Run `build_windows.bat` on a Windows 10/11 PC and complete the checklist in [docs/TESTING_REPORT.md](docs/TESTING_REPORT.md).

---

## Documentation Deliverables

- [docs/USER_MANUAL.md](docs/USER_MANUAL.md) — End-to-end user guide
- [docs/INSTALLATION_GUIDE.md](docs/INSTALLATION_GUIDE.md) — Windows Installer, `build_windows.bat`, PyInstaller, Inno Setup & external `config.json`
- [docs/BACKUP_AND_RESTORE_GUIDE.md](docs/BACKUP_AND_RESTORE_GUIDE.md) — Manual, Automatic Daily, Pre-Restore & Pre-Update backup procedures
- [docs/RELEASE_NOTES.md](docs/RELEASE_NOTES.md) — Full changelog (v1.0.0 → v7.0.0)
- [docs/TESTING_REPORT.md](docs/TESTING_REPORT.md) — Test results, 500-employee benchmarks, security audit & Windows checklist

---

## Keyboard Shortcuts

| Shortcut | Action |
| :--- | :--- |
| `Alt+1` | Dashboard |
| `Alt+2` | User Management |
| `Alt+3` | Roles & Permissions |
| `Alt+4` | Audit Logs |
| `Alt+5` | Backup & Restore |
| `Alt+6` | Change Password |
| `Alt+7` | Masters |
| `Alt+8` | Employees |
| `Alt+9` | Employee Reports |
| `F5` | Refresh current page |
| `Ctrl+L` | Sign Out |
| `Enter` | Submit dialogs / run search filters |

---

## Runtime Files & Backups

- Database: `data/payroll_pro.db` (or `%LOCALAPPDATA%\PayrollPro\data\payroll_pro.db` when packaged on Windows)
- Manual / Auto / Pre-Restore / Pre-Update backups: `backups/` (or `%LOCALAPPDATA%\PayrollPro\backups\`)
- Archived payslips: `archive/<FY>/<YYYY-MM>/<EMP_CODE>/Payslip_<CODE>_<YYYYMM>_v<V>.pdf`
- External config: `config.json` (template at `packaging/external_config.example.json`)

`data/`, `backups/`, `archive/`, `exports/`, `build/`, `dist/`, `installer/output/`, and `*.exe` are all excluded from Git via `.gitignore`.

---

## Windows EXE Packaging (Phase 7)

Run `build_windows.bat` on a Windows 10/11 PC (Python 3.12 + optional Inno Setup 6) to produce:
- `dist\PayrollPro\PayrollPro.exe` (via [PayrollPro.spec](PayrollPro.spec))
- `installer\output\PayrollPro_Setup_v7.0.0.exe` (via [installer/PayrollPro.iss](installer/PayrollPro.iss))
