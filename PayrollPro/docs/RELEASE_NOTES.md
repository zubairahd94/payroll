# Payroll Pro — Release Notes

## Version 7.0.0 (Phase 7 Release) — 2027-01-02
### New & Improved
- **First-Time 2-Step Setup Wizard:** Guides new installations through Company Name, Address, Phone, Email, Financial Year (`FY2026-27`+), Auto-Backup toggle, and initial Administrator account creation — strictly refusing to overwrite or reset existing databases/admins.
- **Automatic Daily Backups & Retention:** Configurable daily backup on sign-in with retention pruning limited strictly to `AUTO` snapshots (never deletes `MANUAL`, `PRE_RESTORE`, or `PRE_UPDATE` backups).
- **Safe Update Preparation:** Added `UpdateService` (offline version info, bundled Release Notes, local JSON manifest compatibility checker that blocks downgrades/incompatible schemas, and `PRE_UPDATE` safety backups). No insecure background downloads.
- **External Config & Windows App-Data Isolation:** Added `config.json` and `PAYROLL_PRO_*` env overrides. Frozen builds store `payroll_pro.db`, backups, and payslip archives in `%LOCALAPPDATA%\PayrollPro`, completely outside `Program Files`.
- **Windows Packaging Suite:** Added `assets/payroll_pro.ico` (multi-size 16–256px), `assets/payroll_pro.png`, `PayrollPro.spec`, `installer/version_info.txt`, `installer/PayrollPro.iss` (Inno Setup 6), `build_windows.bat`, and `packaging/external_config.example.json`.
- **Menu Bar & Dialogs:** Added `File`, `Tools`, and `Help` menus, `About Payroll Pro`, `Release Notes`, and `Keyboard Shortcuts` dialogs.
- **File Security Hardening:** Owner-only (`0600`) file permissions applied to SQLite DB and backup files on POSIX systems.
- **Documentation:** Added User Manual, Installation & Packaging Guide, Backup & Restore Guide, Release Notes, and Testing Report.

---

## Version 6.0.0 (Phase 6)
- Company Payslip Settings, Individual/Bulk/Combined ReportLab PDF Payslips (strictly from `Finalized`/`Paid` runs), Indian Rupees amount-in-words, Payslip History & Document Archive (`<FY>/<YYYY-MM>/<EMP_CODE>/`), versioning preserved across reopened/recalculated runs.
- Salary Payment Register (`Pending`, `Paid`, `Failed`, `Cancelled`), independent of payslip generation.
- Masked Employee Bank Details (`****1234`, zero raw account/IFSC audit leaks) and admin-configurable Excel/CSV bank transfer export templates.
- 12 Management Reports (49 total reports across Phases 2–6).

---

## Version 5.0.0 (Phase 5)
- Payroll Settings, effective-dated Employee/Employer PF, ESI & PT rules (disabled at `0.00%` by default), Advance Recovery Schedules (`SCH-XXXX`), Monthly Payroll Processing (`PR-YYYYMM-XXXX`), non-double-deducted LOP, OT uniqueness, ledger-synced advance recoveries, 10 validations, controlled approval/finalisation/reopening workflow, 18-column Payroll Register, and 11 Payroll Reports.

---

## Version 4.0.0 (Phase 4)
- Attendance Settings (no hardcoded hours/OT rates), Shift Master (`SHF-XXXX`, overnight support), Daily/Bulk Attendance with history, Biometric CSV/Excel Import (`IMP-XXXX`), Overtime (`OT-XXXX`), Holiday Master & Leave Register (`LV-XXXX`), 12 Attendance Reports, and Dashboard attendance summary.

---

## Version 3.0.0 (Phase 3)
- Integer paise monetary engine, Salary Structures (`SAL-XXXX`), Salary Revisions (`REV-XXXX`), Employee Advances (`ADV-XXXX`), immutable Recoveries (`RCV-XXXX`), Employee Financial Ledger, and 9 Salary & Advance Reports.

---

## Version 2.0.0 (Phase 2)
- Departments, Categories (`ESI`, `PF`, `ESI + PF`, `Non`), Payment Modes (`Cash`, `Bank`), Employee Master (`RPP-XXXX`) with history and pagination, and 5 Employee Reports.

---

## Version 1.0.0 (Phase 1)
- Foundation, salted `scrypt` authentication, lockout protection, RBAC matrix, user management, last-admin protection, immutable audit logs, manual backup/restore, and dashboard.
