# Payroll Pro — Installation & Windows Packaging Guide
**Version:** 7.0.0  
**Target OS:** Windows 10 / Windows 11 (64-bit)

---

## Option A: Install Using the Windows Installer (End Users)
1. Double-click **`PayrollPro_Setup_v7.0.0.exe`**.
2. Choose an installation directory (default: `C:\Program Files\PayrollPro`).
3. Select optional **Desktop shortcut** and **Start Menu shortcut**.
4. Click **Install** and then **Launch Payroll Pro**.
5. **No Python or VS Code installation is required.**

### Where Your Data Is Stored (Safe Outside Program Files)
When running the packaged executable on Windows, all persistent payroll data is stored **outside** the installation directory:
- Database: `%LOCALAPPDATA%\PayrollPro\data\payroll_pro.db`
- Backups: `%LOCALAPPDATA%\PayrollPro\backups\`
- Payslip Archive: `%LOCALAPPDATA%\PayrollPro\archive\`
- Optional External Config: `%LOCALAPPDATA%\PayrollPro\config.json`

Upgrading or uninstalling Payroll Pro **never deletes `%LOCALAPPDATA%\PayrollPro`**.

---

## Option B: Build `PayrollPro.exe` & Installer on Windows
Because this repository was developed and verified in a Linux build environment, the final Windows PE binary (`PayrollPro.exe`) and Inno Setup installer (`PayrollPro_Setup_v7.0.0.exe`) must be compiled on a Windows 10/11 PC:

1. Install **Python 3.12 (64-bit)** from `python.org` (enable *"Add python.exe to PATH"*).
2. *(Optional, for Installer `.exe`)* Install **Inno Setup 6** from `jrsoftware.org` to the default path `C:\Program Files (x86)\Inno Setup 6\ISCC.exe`.
3. Extract the project or pull `main` from GitHub:
   ```cmd
   git clone https://github.com/zubairahd94/payroll.git
   cd payroll\PayrollPro
   ```
4. Run the one-click build script:
   ```cmd
   build_windows.bat
   ```
   The script automatically:
   - Creates `.venv` and installs `requirements.txt` + `requirements-build.txt` (`pyinstaller>=6.10`)
   - Runs `pytest -v` (aborts if any test fails)
   - Packages `dist\PayrollPro\PayrollPro.exe` using `PayrollPro.spec`
   - Compiles `installer\output\PayrollPro_Setup_v7.0.0.exe` via Inno Setup (if installed)

---

## Option C: Run Directly From Source (Developers)

### Windows (PowerShell)
```powershell
cd PayrollPro
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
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

## External Configuration (`config.json`)
To store the database, backups, or payslip archive on another local drive (e.g., `D:\ReliancePayroll\`):
1. Copy `packaging\external_config.example.json` to `%LOCALAPPDATA%\PayrollPro\config.json` (or `$PAYROLL_PRO_HOME/config.json`).
2. Fill in absolute paths:
   ```json
   {
     "data_dir": "D:\\ReliancePayroll\\data",
     "backup_dir": "D:\\ReliancePayroll\\backups",
     "archive_dir": "D:\\ReliancePayroll\\archive"
   }
   ```
3. You can also override any path using environment variables: `PAYROLL_PRO_HOME`, `PAYROLL_PRO_DATA_DIR`, `PAYROLL_PRO_BACKUP_DIR`, and `PAYROLL_PRO_ARCHIVE_DIR`.

---

## Upgrading Safely (Future Releases)
1. Open Payroll Pro → **Tools → Create Pre-Update Safety Backup**.
2. Optionally run **Tools → Check Update Compatibility (Local Manifest)...** against the release JSON manifest. Downgrades and incompatible schemas are automatically blocked.
3. Close Payroll Pro and install the newer verified installer.
4. On first launch, Payroll Pro automatically runs idempotent SQLite schema migrations while preserving all existing records.
