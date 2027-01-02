# Payroll Pro — User Manual
**Version:** 7.0.0 (Phase 7 Release)  
**Organization:** Reliance Poly Pack

---

## 1. First-Time Setup Wizard
When launching Payroll Pro for the first time (no user accounts exist in `payroll_pro.db`):
1. **Step 1 — Company & Initial Settings:** Enter Company Name, Address, Contact Phone, Contact Email, Financial Year (April–March), and whether to enable **Automatic Daily Backups** (recommended).
2. **Step 2 — Administrator Account:** Create the primary Administrator account (strong password: ≥8 characters with upper, lower, digit, and special symbol).
3. On subsequent launches, the **Sign In** dialog appears directly. Existing administrator accounts and payroll databases are never reset.

---

## 2. User Roles & Permissions
| Role | Access Level |
| :--- | :--- |
| **Administrator** | Full system access: users, roles, audit logs, backups, payroll reopening, statutory/payslip/attendance settings |
| **Payroll Manager** | Employees, masters, salary, advances, attendance/OT, payroll processing/finalisation, payslips, payment register, bank export, reports |
| **Data Entry** | Operational data entry: employees, attendance, shifts, overtime, leaves (read/create according to RBAC matrix) |
| **Viewer** | Read-only access to dashboard, employees, salary, attendance, payroll, payslips, and reports (no edits or exports) |

---

## 3. Navigation & Workflow Overview

### Core & Administration
- **Dashboard:** Live KPIs (employees, salary assigned, outstanding advances, users), Today's Attendance Summary strip, company/DB health, quick actions, recent audit events, and roadmap.
- **User Management (`Alt+2`):** Create/edit/deactivate/unlock accounts, assign roles, force password resets. Last active administrator is always protected.
- **Roles & Permissions (`Alt+3`):** Inspect RBAC permission matrix.
- **Audit Logs (`Alt+4`):** Searchable, filterable immutable log of security and payroll actions.
- **Backup & Restore (`Alt+5`):** Manual backups, automatic daily backup policy, integrity checks, and validated restores.
- **Change Password (`Alt+6`):** Change your own password securely.

### Master & Employee Management (Phase 2)
- **Masters (`Alt+7`):** Departments, Employee Categories (`ESI`, `PF`, `ESI + PF`, `Non`), Payment Modes (`Cash`, `Bank`).
- **Employees (`Alt+8`):** Register/edit/search/filter/paginate employees (`RPP-XXXX`), deactivate/reactivate with reason, view immutable history.
- **Employee Reports (`Alt+9`):** 5 reports exportable to Excel, PDF, and Print.

### Compensation & Advances (Phase 3)
- **Salary Structure (`SAL-XXXX`):** Earnings/deductions components, versioned assignments, configurable statutory rules (separate from manual deductions).
- **Salary Revision (`REV-XXXX`):** Revised vs current comparison, increment amount/percentage, approval creates a new version automatically.
- **Employee Advances (`ADV-XXXX`):** `Pending → Approved → Paid → Partially/Fully Recovered` (or `Rejected`). Only `Approved` advances can be marked `Paid`.
- **Advance Recovery (`RCV-XXXX`):** Partial/full FIFO or targeted recovery, immutable history, duplicate reference protection.
- **Employee Financial Ledger:** Complete chronological statement with running advance balance.
- **Salary & Advance Reports:** 9 reports (Excel, PDF, Print).

### Attendance, Shifts & Overtime (Phase 4)
- **Attendance Settings:** Configurable working days, weekly offs, full/half-day hours, grace period, and Normal/Weekly Off/Holiday OT rates.
- **Shift Master (`SHF-XXXX`):** Regular and overnight shifts with employee/department assignment.
- **Daily Attendance:** Individual, bulk, and department-wise entry with immutable correction history and approval.
- **Biometric Import (`IMP-XXXX`):** CSV/Excel import with mapping, duplicate/missing-punch detection, preview, and error export (direct eSSL LAN integration is intentionally deferred until verified device spec is available).
- **Overtime Management (`OT-XXXX`):** Normal Day, Weekly Off, and Holiday OT. Only **Approved** OT is eligible for payroll.
- **Holidays & Leaves (`LV-XXXX`):** Holiday master and basic leave register with approval.
- **Attendance & OT Reports:** 12 reports (Excel, PDF, Print).

### Monthly Payroll Processing (Phase 5)
- **Payroll Settings & Statutory:** Period defaults, calculation method (`CALENDAR_DAYS`, `FIXED_DAYS`, `WORKING_DAYS`), rounding mode, effective-dated Employee/Employer PF, ESI, and PT rules (disabled at `0.00%` by default).
- **Advance Recovery Schedules (`SCH-XXXX`):** Recurring monthly deductions posted atomically to the Employee Financial Ledger when payroll is marked `Paid`.
- **Payroll Processing (`PR-YYYYMM-XXXX`):** Generate, validate (10 critical/warning checks), submit, approve, finalize, and mark paid. Finalized runs are locked; reopening requires `payroll.reopen` permission and a mandatory reason.
- **Payroll Register:** 18-column register with department totals and separate employer contributions.
- **Payroll Reports:** 11 reports (Excel, PDF, Print).

### Payslips, Payments & Management Reports (Phase 6)
- **Payslip Settings:** Company branding, logo, signatory, footer, paper size (`A4`/`LETTER`), and local archive folder.
- **Payslip Generation (`PS-XXXX`):** Individual HTML preview/print and PDF export strictly from `Finalized` or `Paid` runs.
- **Bulk Payslip:** Progress bar, retry failed, individual archived PDFs, and optional combined multi-page PDF.
- **Payslip History & Archive:** Organized under `<archive>/<FY>/<YYYY-MM>/<EMP_CODE>/` with version tracking (`v1`, `v2`, ...) and SHA-256 verification.
- **Salary Payment Register:** Tracks `Pending`, `Paid`, `Failed`, `Cancelled` manually and independently of payslips.
- **Bank Transfer Export:** Masked account numbers/IFSC (`****1234`) in UI, never logged raw; admin-configurable Excel/CSV column templates.
- **Management Reports:** 12 reports (Excel, PDF, Print).

---

## 4. Menu Bar & Utilities (Phase 7)
- **File:** Refresh current page, Backup & Restore, Sign Out, Exit.
- **Tools:** Quick DB Integrity Check, Create Pre-Update Safety Backup, Check Update Compatibility (Local JSON Manifest).
- **Help:** Keyboard Shortcuts, Release Notes, About Payroll Pro (shows version, schema, and live storage paths).

---

## 5. Keyboard Shortcuts
`Alt+1` Dashboard • `Alt+2` Users • `Alt+3` Roles • `Alt+4` Audit Logs • `Alt+5` Backup • `Alt+6` Password • `Alt+7` Masters • `Alt+8` Employees • `Alt+9` Employee Reports • `F5` Refresh • `Ctrl+L` Sign Out • `Enter` Submit/Search.
