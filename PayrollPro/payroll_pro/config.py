"""Application configuration, external config support, and runtime paths for Payroll Pro."""

from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path
import sys
from typing import Any

APP_NAME = "Payroll Pro"
APP_SUBTITLE = "Desktop Payroll Management"
APP_VERSION = "7.0.0"
APP_VERSION_DISPLAY = "7.0.0 (Phase 7 Release)"
CURRENT_PHASE = 7
MIN_COMPATIBLE_SCHEMA = 1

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
EXTERNAL_CONFIG_FILENAME = "config.json"

# Security & authentication policy
PASSWORD_MIN_LENGTH = 8
MAX_FAILED_LOGIN_ATTEMPTS = 5
LOCKOUT_MINUTES = 15

# Default automatic backup retention policy
DEFAULT_AUTO_BACKUP_ENABLED = True
DEFAULT_AUTO_BACKUP_KEEP_COUNT = 14

SCRYPT_N = 16384
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_DKLEN = 32
SCRYPT_SALT_BYTES = 16

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def is_frozen() -> bool:
    """Return True when running from a PyInstaller-packaged executable."""
    return bool(getattr(sys, "frozen", False))


def resource_root() -> Path:
    """Return base directory containing bundled static resources (assets, docs)."""
    if is_frozen() and hasattr(sys, "_MEIPASS"):
        return Path(getattr(sys, "_MEIPASS"))
    return PROJECT_ROOT


def default_user_data_root() -> Path:
    """Return OS-appropriate persistent data directory outside installation directory.

    - Override anytime via PAYROLL_PRO_HOME environment variable.
    - When packaged (frozen):
        * Windows: %LOCALAPPDATA%\\PayrollPro (fallback: ~\\AppData\\Local\\PayrollPro)
        * Linux/macOS: $XDG_DATA_HOME/PayrollPro or ~/.local/share/PayrollPro
    - When running from source (development): PROJECT_ROOT so local dev workflows stay self-contained.
    """
    env_home = os.environ.get("PAYROLL_PRO_HOME", "").strip()
    if env_home:
        return Path(env_home).expanduser()

    if is_frozen():
        if os.name == "nt":
            local_app = os.environ.get("LOCALAPPDATA", "").strip()
            if local_app:
                return Path(local_app) / "PayrollPro"
            return Path.home() / "AppData" / "Local" / "PayrollPro"
        xdg = os.environ.get("XDG_DATA_HOME", "").strip()
        if xdg:
            return Path(xdg) / "PayrollPro"
        return Path.home() / ".local" / "share" / "PayrollPro"

    return PROJECT_ROOT


def load_external_config(config_path: Path | None = None) -> dict[str, Any]:
    """Safely load optional external JSON configuration (never raises on missing file)."""
    path = config_path if config_path is not None else (default_user_data_root() / EXTERNAL_CONFIG_FILENAME)
    if not path.is_file():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


@dataclass(frozen=True)
class AppPaths:
    """Filesystem paths used by Payroll Pro at runtime (supports external config & env overrides)."""

    base_dir: Path
    data_dir: Path
    db_path: Path
    backup_dir: Path
    archive_dir: Path | None = None
    config_file: Path | None = None

    @property
    def resolved_archive_dir(self) -> Path:
        return self.archive_dir if self.archive_dir is not None else (self.base_dir / "archive")

    @property
    def resolved_config_file(self) -> Path:
        return self.config_file if self.config_file is not None else (self.base_dir / EXTERNAL_CONFIG_FILENAME)

    @classmethod
    def default(cls, base_dir: Path | None = None) -> "AppPaths":
        root = base_dir if base_dir is not None else default_user_data_root()
        cfg_file = root / EXTERNAL_CONFIG_FILENAME
        cfg = load_external_config(cfg_file)

        def _pick_dir(env_key: str, cfg_key: str, fallback: Path) -> Path:
            env_val = os.environ.get(env_key, "").strip()
            if env_val:
                return Path(env_val).expanduser()
            cfg_val = cfg.get(cfg_key)
            if isinstance(cfg_val, str) and cfg_val.strip():
                return Path(cfg_val.strip()).expanduser()
            return fallback

        data_dir = _pick_dir("PAYROLL_PRO_DATA_DIR", "data_dir", root / "data")
        backup_dir = _pick_dir("PAYROLL_PRO_BACKUP_DIR", "backup_dir", root / "backups")
        archive_dir = _pick_dir("PAYROLL_PRO_ARCHIVE_DIR", "archive_dir", root / "archive")
        return cls(
            base_dir=root,
            data_dir=data_dir,
            db_path=data_dir / DB_FILENAME,
            backup_dir=backup_dir,
            archive_dir=archive_dir,
            config_file=cfg_file,
        )

    def ensure_directories(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.backup_dir.mkdir(parents=True, exist_ok=True)
        self.resolved_archive_dir.mkdir(parents=True, exist_ok=True)
