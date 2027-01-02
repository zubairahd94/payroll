"""Offline-safe version metadata, release notes, and update compatibility service."""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any

from packaging.version import InvalidVersion, Version

from payroll_pro.config import (
    APP_NAME,
    APP_VERSION,
    APP_VERSION_DISPLAY,
    MIN_COMPATIBLE_SCHEMA,
    resource_root,
)
from payroll_pro.database.connection import DatabaseManager
from payroll_pro.database.schema import get_schema_version
from payroll_pro.exceptions import ValidationError
from payroll_pro.models import BackupInfo, SessionContext
from payroll_pro.services.backup_service import BackupService


@dataclass(frozen=True)
class UpdateCompatibilityResult:
    """Result of comparing an update manifest against the installed app and DB schema."""

    status: str  # UP_TO_DATE | UPDATE_AVAILABLE | DOWNGRADE_BLOCKED | INCOMPATIBLE_SCHEMA
    is_compatible: bool
    current_version: str
    target_version: str
    current_schema: int
    required_min_schema: int
    message: str
    release_notes: str = ""


class UpdateService:
    """Provides safe offline update compatibility checks and pre-update backups.

    NOTE: Does NOT perform automatic network downloads or silent executable replacement.
    """

    def __init__(self, db: DatabaseManager, backup_service: BackupService) -> None:
        self._db = db
        self._backups = backup_service

    def get_version_info(self) -> dict[str, Any]:
        return {
            "app_name": APP_NAME,
            "version": APP_VERSION,
            "version_display": APP_VERSION_DISPLAY,
            "schema_version": get_schema_version(self._db),
            "min_compatible_schema": MIN_COMPATIBLE_SCHEMA,
            "auto_download_enabled": False,
        }

    def load_release_notes(self) -> str:
        candidates = [
            resource_root() / "docs" / "RELEASE_NOTES.md",
            Path(__file__).resolve().parent.parent.parent / "docs" / "RELEASE_NOTES.md",
        ]
        for p in candidates:
            if p.is_file():
                try:
                    return p.read_text(encoding="utf-8")
                except OSError:
                    continue
        return f"# {APP_NAME} {APP_VERSION_DISPLAY}\n\nNo release notes file bundled."

    def check_compatibility(self, manifest: Path | str | dict[str, Any]) -> UpdateCompatibilityResult:
        """Validate a local JSON release manifest against current version and DB schema."""
        if isinstance(manifest, dict):
            data = manifest
        else:
            p = Path(manifest)
            if not p.is_file():
                raise ValidationError(f"Update manifest file not found: {p}")
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise ValidationError(f"Invalid update manifest JSON: {exc}") from exc
            if not isinstance(data, dict):
                raise ValidationError("Update manifest must be a JSON object.")

        target_ver_str = str(data.get("version", "")).strip()
        if not target_ver_str:
            raise ValidationError("Update manifest is missing 'version'.")
        try:
            cur_v = Version(APP_VERSION)
            tgt_v = Version(target_ver_str)
        except InvalidVersion as exc:
            raise ValidationError(f"Invalid semantic version in manifest: '{target_ver_str}'.") from exc

        cur_schema = get_schema_version(self._db)
        req_min = int(data.get("min_schema_version", MIN_COMPATIBLE_SCHEMA))
        max_auto_migrate = data.get("max_supported_schema")
        notes = str(data.get("notes", "")).strip()

        if tgt_v < cur_v:
            return UpdateCompatibilityResult(
                status="DOWNGRADE_BLOCKED",
                is_compatible=False,
                current_version=APP_VERSION,
                target_version=target_ver_str,
                current_schema=cur_schema,
                required_min_schema=req_min,
                message=(
                    f"Target version {target_ver_str} is older than installed {APP_VERSION}. "
                    "Downgrades are blocked to protect payroll data."
                ),
                release_notes=notes,
            )

        if cur_schema < req_min or (max_auto_migrate is not None and cur_schema > int(max_auto_migrate)):
            return UpdateCompatibilityResult(
                status="INCOMPATIBLE_SCHEMA",
                is_compatible=False,
                current_version=APP_VERSION,
                target_version=target_ver_str,
                current_schema=cur_schema,
                required_min_schema=req_min,
                message=(
                    f"Current database schema v{cur_schema} is not directly compatible with "
                    f"release {target_ver_str} (requires min v{req_min})."
                ),
                release_notes=notes,
            )

        if tgt_v == cur_v:
            return UpdateCompatibilityResult(
                status="UP_TO_DATE",
                is_compatible=True,
                current_version=APP_VERSION,
                target_version=target_ver_str,
                current_schema=cur_schema,
                required_min_schema=req_min,
                message=f"{APP_NAME} {APP_VERSION} is already up to date.",
                release_notes=notes,
            )

        return UpdateCompatibilityResult(
            status="UPDATE_AVAILABLE",
            is_compatible=True,
            current_version=APP_VERSION,
            target_version=target_ver_str,
            current_schema=cur_schema,
            required_min_schema=req_min,
            message=(
                f"Update {target_ver_str} is compatible with database schema v{cur_schema}. "
                "Create a pre-update backup before installing the signed installer manually."
            ),
            release_notes=notes,
        )

    def prepare_for_update(self, session: SessionContext | None, target_version: str = "") -> BackupInfo:
        """Create and verify a PRE_UPDATE safety backup before installing a future release."""
        return self._backups.create_pre_update_backup(session, target_version=target_version)
