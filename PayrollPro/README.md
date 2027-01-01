# Payroll Pro — Reliance Poly Pack

Desktop payroll management application built with **Python 3.12**, **PySide6**, and **SQLite (`sqlite3`)**.

> **Current Status:** **Phase 1 Complete** (Foundation, Authentication, User Management, RBAC Permissions, Dashboard, Audit Logs, Manual Backup & Restore). Phases 2–7 are intentionally not yet implemented and are awaiting Phase 1 review and approval.

---

## Application Configuration

| Setting | Value |
| :--- | :--- |
| Company | Reliance Poly Pack |
| Deployment | Single computer, single company |
| Employee Capacity | Up to 500 employees |
| Salary Period | Calendar month |
| Database | SQLite 3 (`data/payroll_pro.db`, WAL mode, foreign keys ON) |
| Default Backup Folder | `backups/` |
| Password Hashing | Python stdlib `hashlib.scrypt` with random 16-byte salt |

---

## Phase 1 Features

1. **First-Time Administrator Setup** — Automatically launches when `payroll_pro.db` has no user accounts; cannot be repeated once initialized.
2. **Secure Login & Logout** — Case-insensitive username lookup, constant-time `scrypt` verification, account lockout after 5 failed attempts (15 minutes), inactive account blocking, and forced password change support.
3. **User Management** — Create, edit, activate/deactivate, unlock, and reset passwords for multiple accounts with search and role/status filtering.
4. **Role-Based Access Control (RBAC)** — Enforced in the service layer and reflected in the UI:
   - **Administrator**: Full system access (`users.manage`, `backup.restore`, all Phase 1–6 permissions).
   - **Payroll Manager**: View users, view roles & audit logs, create backups, plus planned employee/payroll management permissions.
   - **Data Entry**: Dashboard, own password change, company settings, plus planned attendance/advance operational permissions.
   - **Viewer**: Dashboard, own password change, company settings, roles matrix, plus planned read-only views.
5. **Last Active Administrator Protection** — Blocks deactivating or downgrading the last active `ADMIN` account, and prevents self-deactivation.
6. **Change Password** — Self-service page and forced-change modal with live password strength checklist (min 8 chars, uppercase, lowercase, digit, special character).
7. **Dashboard & Roadmap Navigation** — Live KPI cards, company/database status, role-aware quick actions, recent audit feed, and honest placeholders for Phases 2–6.
8. **Audit Logs** — Searchable, filterable (action, status, date range), paginated event viewer with JSON detail inspector.
9. **Manual Database Backup & Restore** — Uses SQLite's online `.backup()` API, validates with `PRAGMA integrity_check` + table schema check + SHA-256 checksum, creates an automatic pre-restore safety backup, and forces re-login after restore.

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

- Automated tests (**31 passed**) and offscreen PySide6 UI rendering checks were executed on **Linux (Python 3.12.16, PySide6 6.12.1, pytest 9.2.0, SQLite 3.45.1)**.
- **Testing has not yet been performed on Windows.** Please validate launch, fonts, dialogs, and backup/restore paths on the target Windows workstation during Phase 1 review (and final Windows EXE packaging is scheduled for Phase 7 with PyInstaller).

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
| `F5` | Refresh current page |
| `Ctrl+L` | Sign Out |
| `Enter` | Submit dialogs / apply audit search filter |

---

## Runtime Files & Backups

- Database: `PayrollPro/data/payroll_pro.db` (created automatically on first launch)
- Manual backups: `PayrollPro/backups/payroll_pro_backup_YYYYMMDD_HHMMSS.db`
- Pre-restore safety backups: `PayrollPro/backups/payroll_pro_pre_restore_YYYYMMDD_HHMMSS.db`

Both `data/` and `backups/` are excluded from Git via `.gitignore`.

---

## Planned Future Phases

- **Phase 2**: Department, category, payment mode & employee master
- **Phase 3**: Fixed salary, increments & advance management
- **Phase 4**: Attendance & overtime
- **Phase 5**: Monthly salary preparation & statutory calculations
- **Phase 6**: Payslips (ReportLab PDF), Excel exports (OpenPyXL) & cash/bank finalisation
- **Phase 7**: Full Windows testing & PyInstaller EXE packaging
