# Payroll Pro — Backup & Restore Guide
**Version:** 7.0.0

---

## Backup Types
| Type | Filename Pattern | Purpose | Auto-Pruned? |
| :--- | :--- | :--- | :--- |
| **MANUAL** | `payroll_pro_backup_YYYYMMDD_HHMMSS.db` | User-initiated backup (default folder or *Save As...*) | **Never** |
| **AUTO** | `payroll_pro_auto_backup_YYYYMMDD_HHMMSS.db` | Automatic daily backup triggered safely on sign-in | Only oldest beyond retention limit (default `14`) |
| **PRE_RESTORE** | `payroll_pro_pre_restore_YYYYMMDD_HHMMSS.db` | Created automatically immediately before restoring another DB | **Never** |
| **PRE_UPDATE** | `payroll_pro_pre_update_vX_Y_Z_YYYYMMDD_HHMMSS.db` | Created via *Tools → Create Pre-Update Safety Backup* | **Never** |

All backups use **SQLite's Online Backup API** (safe even while the database is open in WAL mode), are verified immediately with `PRAGMA integrity_check`, and store a **SHA-256 checksum** in `backup_history` and `audit_logs`.

---

## Configuring Automatic Daily Backups
1. Open **Backup & Restore (`Alt+5`)**.
2. In the **Automatic Daily Backup Policy** bar:
   - Check/uncheck **Automatic daily backup on sign-in**.
   - Set **Keep latest** (`1`–`365` files; default `14`).
   - Click **Save Policy**.
3. Click **Run Auto-Backup Now** anytime to trigger an immediate verified `AUTO` snapshot.

---

## Taking a Manual Off-Computer Backup (Recommended Weekly)
1. Open **Backup & Restore (`Alt+5`)**.
2. Enter an optional note (e.g., `"Month-end January 2027"`).
3. Click **Save Backup As...** and choose a USB drive or separate backup drive.
4. Keep at least two copies in separate physical locations.

> **Security Tip:** Payroll Pro restricts DB and backup file permissions to owner-only (`0600`) on POSIX systems. On Windows, ensure your user account has a strong login password and restrict folder access to authorized personnel.

---

## Restoring a Backup Safely
1. Open **Backup & Restore (`Alt+5`)** (requires `backup.restore` permission — Administrator).
2. Select a backup from the history table and click **Verify Selected** to confirm integrity.
3. Click **Restore Selected** (or **Restore From File...** for an external `.db` file).
4. Confirm the warning dialog. Payroll Pro will:
   1. Validate the SQLite header, run `PRAGMA integrity_check`, and verify required tables.
   2. Automatically create a **`PRE_RESTORE` safety backup** of your current live database.
   3. Atomically copy the backup into `payroll_pro.db` and truncate WAL.
   4. Automatically apply any pending schema migrations if restoring an older v1–v5 backup.
   5. Sign you out cleanly so you re-authenticate against the restored user accounts.

---

## Disaster Recovery Checklist
If a PC fails:
1. Install Payroll Pro on the replacement Windows PC.
2. Launch once (or copy your latest `.db` backup into `%LOCALAPPDATA%\PayrollPro\data\payroll_pro.db`).
3. If you also backed up `%LOCALAPPDATA%\PayrollPro\archive\`, restore that folder to retain all previously generated PDF payslips (any missing PDF can always be regenerated from finalized payroll via **Payslip Generation**).
4. Run **Tools → Check Database Integrity** after signing in.
