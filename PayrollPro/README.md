# Payroll Pro — Reliance Poly Pack

Desktop payroll management application built with **Python 3.12**, **PySide6**, **SQLite (`sqlite3`)**, **OpenPyXL**, and **ReportLab**.

> **Current Status:** **Phase 1 & Phase 2 Complete** (Foundation, Auth, RBAC, Users, Audit Logs, Backup/Restore, Department/Category/Payment Mode Masters, Employee Master with History, and Employee Reports with Excel/PDF/Print exports). Phases 3–7 are intentionally not yet implemented.

---

## Application Configuration

| Setting | Value |
| :--- | :--- |
| Company | Reliance Poly Pack |
| Deployment | Single computer, single company |
| Employee Capacity | Tested with 500+ employees |
| Salary Period | Calendar month |
| Database | SQLite 3 (`data/payroll_pro.db`, schema v2, WAL mode, foreign keys ON) |
| Employee ID Format | Auto-generated monotonic sequence (`RPP-0001`, `RPP-0002`, …) |
| Default Backup Folder | `backups/` |
| Password Hashing | Python stdlib `hashlib.scrypt` with random 16-byte salt |

---

## Completed Features

### Phase 1: Foundation & Security
1. **First-Time Administrator Setup** — Guided first-run dialog when `payroll_pro.db` has no user accounts.
2. **Secure Login & Logout** — Case-insensitive username lookup, constant-time `scrypt` verification, account lockout after 5 failed attempts (15 minutes), inactive account blocking, and forced password change support.
3. **User Management** — Create, edit, activate/deactivate, unlock, and reset passwords with search and role/status filters.
4. **Role-Based Access Control (RBAC)** — Enforced in the service layer and reflected in the UI:
   - **Administrator**: Full access across all Phase 1 & Phase 2 features (`users.manage`, `backup.restore`, `masters.manage`, `employees.manage`, `reports.export`).
   - **Payroll Manager**: Users view, roles & audit review, backup creation, full masters & employee management, Excel/PDF report exports.
   - **Data Entry**: Dashboard, own password change, read-only masters/employees/report preview & print (no mutations or file exports).
   - **Viewer**: Dashboard, own password change, roles matrix, read-only masters/employees/report preview & print (no mutations or file exports).
5. **Last Active Administrator Protection** — Blocks deactivating or downgrading the last active `ADMIN` account and prevents self-deactivation.
6. **Change Password** — Self-service page and forced-change modal with live password strength checklist.
7. **Dashboard** — Live Phase 1 & Phase 2 KPI cards, company/DB health, role-aware quick actions, recent audit feed, and roadmap strip.
8. **Audit Logs** — Searchable, filterable, paginated immutable event viewer with JSON metadata inspector.
9. **Manual Database Backup & Restore** — SQLite online `.backup()` API, `PRAGMA integrity_check`, SHA-256 checksum, automatic pre-restore safety backup, and automatic migration when restoring older Phase 1 (v1) backups.

### Phase 2: Master Management & Employee Management
1. **Department Master** — Add, edit, search, filter, activate/deactivate, duplicate protection (case-insensitive), employee usage count.
2. **Employee Category Master** — Predefined system categories: **`ESI`**, **`PF`**, **`ESI + PF`**, **`Non`**; supports add/edit/activate/deactivate and duplicate prevention.
3. **Payment Mode Master** — Predefined system modes: **`Cash`**, **`Bank`**; supports add/edit/activate/deactivate and duplicate prevention.
4. **Employee Master** — Auto-generated unique Employee ID (`RPP-XXXX`), Employee Name, Gender, DOB, Joining Date, Department, Designation, Category, Mobile Number, Address, Employment Status (Active/Inactive).
   - View profile & immutable **Employee Change History** (field-level `{from, to}` diffs, actor, timestamps).
   - Search by Employee ID or Name; filter by Department, Category, and Status; SQLite pagination (50 per page).
   - Deactivate/reactivate with confirmation dialogs and optional deactivation reason.
   - Strictly excludes bank account details, photo/document uploads, salary structures, increments, advances, attendance, overtime, payroll processing, and payslips (reserved for Phases 3–6).
5. **Employee Reports & Exports** — 5 reports:
   - Employee Master Report
   - Department-wise Employee Report (with summary counts)
   - Category-wise Employee Report (with summary counts)
   - Active Employee Report
   - Inactive Employee Report
   - Export to **Excel (`.xlsx`)** via OpenPyXL, **PDF (`.pdf`)** via ReportLab, and **Print** via QtPrintSupport.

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

With the virtual environment activated inside `PayrollPro/`:

```bash
pytest -v
```

### Test Environment Note

- Automated tests (**44 passed**) and offscreen PySide6 UI rendering checks were executed on **Linux (Python 3.12.16, PySide6 6.12.1, OpenPyXL 3.1.5, ReportLab 5.2.0, pytest 9.2.0, SQLite 3.45.1)**.
- **Testing has not yet been performed on Windows.** Please validate launch, fonts, print dialogs, Excel/PDF exports, and backup/restore paths on the target Windows workstation during Phase 2 review.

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
| `Alt+7` | Masters (Departments, Categories, Payment Modes) |
| `Alt+8` | Employee Master |
| `Alt+9` | Employee Reports & Exports |
| `F5` | Refresh current page |
| `Ctrl+L` | Sign Out |
| `Enter` | Submit dialogs / run search filters |

---

## Runtime Files & Backups

- Database: `PayrollPro/data/payroll_pro.db` (created/migrated automatically on launch)
- Manual backups: `PayrollPro/backups/payroll_pro_backup_YYYYMMDD_HHMMSS.db`
- Pre-restore safety backups: `PayrollPro/backups/payroll_pro_pre_restore_YYYYMMDD_HHMMSS.db`

Both `data/` and `backups/` are excluded from Git via `.gitignore`.

---

## Planned Future Phases

- **Phase 3**: Fixed salary, increments & advance management
- **Phase 4**: Attendance & overtime
- **Phase 5**: Monthly salary preparation & statutory calculations
- **Phase 6**: Payslips (ReportLab PDF), Excel exports (OpenPyXL) & cash/bank finalisation
- **Phase 7**: Full Windows testing & PyInstaller EXE packaging
