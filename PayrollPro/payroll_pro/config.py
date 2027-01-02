"""Application configuration and constants for Payroll Pro."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

APP_NAME = "Payroll Pro"
APP_SUBTITLE = "Desktop Payroll Management"
APP_VERSION = "6.0.0 (Phase 6)"
CURRENT_PHASE = 6

COMPANY_NAME = "Reliance Poly Pack"
DEPLOYMENT_MODE = "Single Computer"
SALARY_PERIOD_TYPE = "Calendar Month"
MAX_EMPLOYEES = 500
EMPLOYEE_ID_PREFIX = "RPP-"
SALARY_CODE_PREFIX = "SAL-"
REVISION_CODE_PREFIX = "REV-"
ADVANCE_CODE_PREFIX = "ADV-"
RECOVERY_CODE_PREFIX = "RCV-"
SHIFT_CODE_PREFIX = "SHF-"
OT_CODE_PREFIX = "OT-"
LEAVE_CODE_PREFIX = "LV-"
IMPORT_CODE_PREFIX = "IMP-"
PAYROLL_RUN_PREFIX = "PR-"
ADV_SCHEDULE_PREFIX = "SCH-"
PAYSLIP_CODE_PREFIX = "PS-"

DB_FILENAME = "payroll_pro.db"

# Security & authentication policy
PASSWORD_MIN_LENGTH = 8
MAX_FAILED_LOGIN_ATTEMPTS = 5
LOCKOUT_MINUTES = 15

SCRYPT_N = 16384
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_DKLEN = 32
SCRYPT_SALT_BYTES = 16

PROJECT_ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class AppPaths:
    """Filesystem paths used by Payroll Pro at runtime."""

    base_dir: Path
    data_dir: Path
    db_path: Path
    backup_dir: Path
    archive_dir: Path | None = None

    @property
    def resolved_archive_dir(self) -> Path:
        return self.archive_dir if self.archive_dir is not None else (self.base_dir / "archive")

    @classmethod
    def default(cls, base_dir: Path | None = None) -> "AppPaths":
        root = base_dir if base_dir is not None else PROJECT_ROOT
        data_dir = root / "data"
        backup_dir = root / "backups"
        archive_dir = root / "archive"
        return cls(
            base_dir=root,
            data_dir=data_dir,
            db_path=data_dir / DB_FILENAME,
            backup_dir=backup_dir,
            archive_dir=archive_dir,
        )

    def ensure_directories(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.backup_dir.mkdir(parents=True, exist_ok=True)
        self.resolved_archive_dir.mkdir(parents=True, exist_ok=True)
