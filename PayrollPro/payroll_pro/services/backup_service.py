"""Manual SQLite database backup, verification, and safe restore service."""

from __future__ import annotations

import hashlib
import os
import sqlite3
from datetime import datetime
from pathlib import Path

from payroll_pro.config import DEFAULT_AUTO_BACKUP_ENABLED, DEFAULT_AUTO_BACKUP_KEEP_COUNT
from payroll_pro.database.connection import DatabaseManager
from payroll_pro.database.repositories import BackupRepository, SettingsRepository
from payroll_pro.database.schema import REQUIRED_TABLES, initialize_database
from payroll_pro.exceptions import BackupRestoreError, ValidationError
from payroll_pro.models import BackupInfo, SessionContext
from payroll_pro.security.permissions import Permission, require_permission
from payroll_pro.services.audit_service import AuditService
from payroll_pro.time_utils import utc_now_iso


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _secure_file_mode(path: Path) -> None:
    """Restrict backup file permissions to owner-only on POSIX systems (safe no-op on Windows)."""
    if os.name != "nt":
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass


class BackupService:
    """Provides consistent online SQLite backups (manual, auto, pre-update) and validated restores."""

    def __init__(
        self,
        db: DatabaseManager,
        backup_dir: Path,
        audit_service: AuditService,
        backup_repo: BackupRepository | None = None,
        settings_repo: SettingsRepository | None = None,
    ) -> None:
        self._db = db
        self._backup_dir = Path(backup_dir)
        self._audit = audit_service
        self._backups = backup_repo or BackupRepository()
        self._settings = settings_repo or SettingsRepository()

    @property
    def backup_dir(self) -> Path:
        return self._backup_dir

    def verify_sqlite_file(self, file_path: Path | str) -> tuple[bool, str]:
        """Validate that a file is a healthy SQLite Payroll Pro database."""
        target = Path(file_path)
        if not target.exists() or not target.is_file():
            return False, "Backup file does not exist."
        if target.stat().st_size == 0:
            return False, "Backup file is empty."

        try:
            with target.open("rb") as fh:
                header = fh.read(16)
            if header != b"SQLite format 3\x00":
                return False, "Selected file is not a valid SQLite 3 database."
        except OSError as exc:
            return False, f"Cannot read file: {exc}"

        try:
            uri = f"file:{target.resolve().as_posix()}?mode=ro"
            conn = sqlite3.connect(uri, uri=True, timeout=5.0)
            try:
                rows = conn.execute("PRAGMA integrity_check;").fetchall()
                messages = [str(r[0]) for r in rows]
                if messages != ["ok"]:
                    return False, f"Integrity check failed: {'; '.join(messages)}"

                table_rows = conn.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                ).fetchall()
                tables = {str(r[0]) for r in table_rows}
                missing = sorted(REQUIRED_TABLES - tables)
                if missing:
                    return (
                        False,
                        "File is not a compatible Payroll Pro database (missing tables: "
                        + ", ".join(missing)
                        + ").",
                    )
                return True, "ok"
            finally:
                conn.close()
        except sqlite3.Error as exc:
            return False, f"SQLite validation failed: {exc}"

    def _perform_online_backup(
        self,
        dest_path: Path,
        *,
        backup_type: str,
        actor: SessionContext | None,
        notes: str = "",
    ) -> BackupInfo:
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        if not self._db.db_path.exists():
            raise BackupRestoreError("Active database file does not exist.")

        if dest_path.resolve() == self._db.db_path.resolve():
            raise BackupRestoreError("Backup destination cannot overwrite the active database.")

        tmp_path = dest_path.with_suffix(dest_path.suffix + ".tmp")
        if tmp_path.exists():
            tmp_path.unlink()

        try:
            src_conn = self._db.connect()
            try:
                dst_conn = sqlite3.connect(str(tmp_path), timeout=10.0)
                try:
                    src_conn.backup(dst_conn)
                    dst_conn.commit()
                finally:
                    dst_conn.close()
            finally:
                src_conn.close()

            ok, status_msg = self.verify_sqlite_file(tmp_path)
            if not ok:
                tmp_path.unlink(missing_ok=True)
                raise BackupRestoreError(f"Backup verification failed: {status_msg}")

            tmp_path.replace(dest_path)
            _secure_file_mode(dest_path)
        except sqlite3.Error as exc:
            tmp_path.unlink(missing_ok=True)
            raise BackupRestoreError(f"Failed to create backup: {exc}") from exc
        except OSError as exc:
            tmp_path.unlink(missing_ok=True)
            raise BackupRestoreError(f"Failed to save backup file: {exc}") from exc

        now = utc_now_iso()
        size_bytes = dest_path.stat().st_size
        checksum = _sha256_file(dest_path)
        actor_id = actor.user.id if actor is not None else None
        actor_name = actor.user.username if actor is not None else "system"

        if backup_type in ("MANUAL", "AUTO", "PRE_UPDATE"):
            audit_action = {
                "MANUAL": "BACKUP_CREATED",
                "AUTO": "AUTO_BACKUP_CREATED",
                "PRE_UPDATE": "PRE_UPDATE_BACKUP_CREATED",
            }[backup_type]
            with self._db.transaction() as conn:
                self._backups.record(
                    conn,
                    file_name=dest_path.name,
                    file_path=str(dest_path.resolve()),
                    backup_type=backup_type,
                    size_bytes=size_bytes,
                    sha256=checksum,
                    integrity_status="ok",
                    created_by=actor_id,
                    created_at=now,
                    notes=notes,
                )
                self._settings.set(conn, "last_backup_at", now, now, actor_id)
                self._settings.set(conn, "last_backup_file", dest_path.name, now, actor_id)
                if backup_type == "AUTO":
                    self._settings.set(conn, "last_auto_backup_date", datetime.now().strftime("%Y-%m-%d"), now, actor_id)
                self._audit.log(
                    conn,
                    action=audit_action,
                    actor_user_id=actor_id,
                    actor_username=actor_name,
                    entity_type="database",
                    entity_id=dest_path.name,
                    status="SUCCESS",
                    details={
                        "backup_type": backup_type,
                        "file_path": str(dest_path.resolve()),
                        "size_bytes": size_bytes,
                        "sha256": checksum,
                        "notes": notes,
                    },
                )

        return BackupInfo(
            file_name=dest_path.name,
            file_path=str(dest_path.resolve()),
            backup_type=backup_type,
            size_bytes=size_bytes,
            sha256=checksum,
            integrity_status="ok",
            created_at=now,
            created_by_name=actor_name,
            notes=notes,
        )

    def create_backup(
        self,
        session: SessionContext | None,
        *,
        destination_path: Path | str | None = None,
        notes: str = "",
    ) -> BackupInfo:
        """Create a verified manual backup of payroll_pro.db."""
        actor = require_permission(session, Permission.BACKUP_CREATE)
        if destination_path is None:
            self._backup_dir.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            dest = self._backup_dir / f"payroll_pro_backup_{stamp}.db"
            counter = 1
            while dest.exists():
                dest = self._backup_dir / f"payroll_pro_backup_{stamp}_{counter}.db"
                counter += 1
        else:
            dest = Path(destination_path)
            if dest.suffix.lower() != ".db":
                dest = dest.with_suffix(".db")
        return self._perform_online_backup(dest, backup_type="MANUAL", actor=actor, notes=notes.strip())

    def restore_backup(
        self,
        session: SessionContext | None,
        source_path: Path | str,
    ) -> BackupInfo:
        """Safely validate and restore payroll_pro.db from a backup file.

        Creates an automatic pre-restore safety backup before modifying the live database.
        Callers should force re-authentication after restore because user accounts may change.
        """
        actor = require_permission(session, Permission.BACKUP_RESTORE)
        src = Path(source_path)

        if src.resolve() == self._db.db_path.resolve():
            raise BackupRestoreError("Cannot restore the active database onto itself.")

        ok, msg = self.verify_sqlite_file(src)
        if not ok:
            self._audit.log_standalone(
                action="BACKUP_RESTORE_FAILED",
                actor_user_id=actor.user.id,
                actor_username=actor.user.username,
                entity_type="database",
                entity_id=src.name,
                status="FAILED",
                details={"source_path": str(src), "reason": msg},
            )
            raise BackupRestoreError(msg)

        # Step 1: automatic pre-restore safety snapshot
        self._backup_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        safety_path = self._backup_dir / f"payroll_pro_pre_restore_{stamp}.db"
        counter = 1
        while safety_path.exists():
            safety_path = self._backup_dir / f"payroll_pro_pre_restore_{stamp}_{counter}.db"
            counter += 1
        safety_info = self._perform_online_backup(
            safety_path,
            backup_type="PRE_RESTORE",
            actor=actor,
            notes=f"Automatic safety backup before restoring {src.name}",
        )

        # Step 2: restore via SQLite online backup API into live database
        try:
            src_conn = sqlite3.connect(f"file:{src.resolve().as_posix()}?mode=ro", uri=True, timeout=10.0)
            try:
                dst_conn = self._db.connect()
                try:
                    src_conn.backup(dst_conn)
                    dst_conn.commit()
                    dst_conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")
                finally:
                    dst_conn.close()
            finally:
                src_conn.close()
        except sqlite3.Error as exc:
            raise BackupRestoreError(
                f"Restore failed: {exc}. A safety backup is available at '{safety_path}'."
            ) from exc

        # Ensure schema baseline metadata is present and healthy
        initialize_database(self._db)
        post_ok, post_msg = self.verify_sqlite_file(self._db.db_path)
        if not post_ok:
            raise BackupRestoreError(
                f"Restored database failed integrity verification ({post_msg}). "
                f"Safety backup preserved at '{safety_path}'."
            )

        checksum = _sha256_file(src)
        now = utc_now_iso()
        # Note: actor_user_id may not exist in the restored snapshot; set NULL safely if missing.
        with self._db.transaction() as conn:
            row = conn.execute("SELECT id FROM users WHERE id = ?", (actor.user.id,)).fetchone()
            valid_actor_id = int(row["id"]) if row else None
            self._backups.record(
                conn,
                file_name=safety_info.file_name,
                file_path=safety_info.file_path,
                backup_type="PRE_RESTORE",
                size_bytes=safety_info.size_bytes,
                sha256=safety_info.sha256,
                integrity_status="ok",
                created_by=valid_actor_id,
                created_at=now,
                notes=safety_info.notes,
            )
            self._audit.log(
                conn,
                action="BACKUP_RESTORED",
                actor_user_id=valid_actor_id,
                actor_username=actor.user.username,
                entity_type="database",
                entity_id=src.name,
                status="SUCCESS",
                details={
                    "source_path": str(src.resolve()),
                    "source_sha256": checksum,
                    "safety_backup": str(safety_path.resolve()),
                },
            )

        return safety_info

    def list_backups(self, session: SessionContext | None) -> list[BackupInfo]:
        """List recorded backups and any .db backup files in the default backup folder."""
        if session is None:
            require_permission(session, Permission.BACKUP_CREATE)
        if not (
            session.has_permission(Permission.BACKUP_CREATE)
            or session.has_permission(Permission.BACKUP_RESTORE)
        ):
            require_permission(session, Permission.BACKUP_CREATE)

        by_path: dict[str, BackupInfo] = {}
        with self._db.connection() as conn:
            for item in self._backups.list_all(conn):
                if Path(item.file_path).exists():
                    by_path[str(Path(item.file_path).resolve())] = item

        if self._backup_dir.exists():
            for path in sorted(self._backup_dir.glob("*.db"), key=lambda p: p.stat().st_mtime, reverse=True):
                resolved = str(path.resolve())
                if resolved not in by_path:
                    stat = path.stat()
                    btype = (
                        "PRE_RESTORE" if "pre_restore" in path.name
                        else ("PRE_UPDATE" if "pre_update" in path.name
                              else ("AUTO" if "auto_backup" in path.name else "MANUAL"))
                    )
                    mtime_iso = datetime.fromtimestamp(stat.st_mtime).astimezone().replace(microsecond=0).isoformat()
                    by_path[resolved] = BackupInfo(
                        file_name=path.name,
                        file_path=resolved,
                        backup_type=btype,
                        size_bytes=stat.st_size,
                        sha256=_sha256_file(path),
                        integrity_status="unverified",
                        created_at=mtime_iso,
                        created_by_name="disk",
                        notes="Found in backup folder",
                    )

        items = list(by_path.values())
        items.sort(key=lambda b: b.created_at, reverse=True)
        return items

    def get_auto_backup_settings(self, session: SessionContext | None = None) -> tuple[bool, int, str]:
        """Return (enabled, keep_count, last_auto_backup_date)."""
        if session is not None and not (
            session.has_permission(Permission.BACKUP_CREATE)
            or session.has_permission(Permission.DASHBOARD_VIEW)
        ):
            require_permission(session, Permission.BACKUP_CREATE)
        with self._db.connection() as conn:
            raw = self._settings.get_all(conn)
        enabled_str = raw.get("auto_backup_enabled", "1" if DEFAULT_AUTO_BACKUP_ENABLED else "0")
        enabled = str(enabled_str).strip() in ("1", "true", "True", "yes")
        try:
            keep = int(raw.get("auto_backup_keep_count", str(DEFAULT_AUTO_BACKUP_KEEP_COUNT)))
        except ValueError:
            keep = DEFAULT_AUTO_BACKUP_KEEP_COUNT
        keep = max(1, min(365, keep))
        last_date = str(raw.get("last_auto_backup_date", "") or "")
        return enabled, keep, last_date

    def update_auto_backup_settings(
        self,
        session: SessionContext | None,
        *,
        enabled: bool,
        keep_count: int,
    ) -> tuple[bool, int]:
        actor = require_permission(session, Permission.BACKUP_CREATE)
        keep = int(keep_count)
        if not (1 <= keep <= 365):
            raise ValidationError("Auto-backup retention count must be between 1 and 365.")
        now = utc_now_iso()
        with self._db.transaction() as conn:
            self._settings.set(conn, "auto_backup_enabled", "1" if enabled else "0", now, actor.user.id)
            self._settings.set(conn, "auto_backup_keep_count", str(keep), now, actor.user.id)
            self._audit.log(
                conn,
                action="AUTO_BACKUP_POLICY_UPDATED",
                actor_user_id=actor.user.id,
                actor_username=actor.user.username,
                entity_type="database",
                entity_id="auto_backup_policy",
                status="SUCCESS",
                details={"enabled": bool(enabled), "keep_count": keep},
            )
        return bool(enabled), keep

    def _prune_auto_backups(self, keep_count: int) -> None:
        """Delete oldest AUTO backup files exceeding keep_count (NEVER touches MANUAL/PRE_RESTORE/PRE_UPDATE)."""
        if not self._backup_dir.exists():
            return
        auto_files = sorted(
            self._backup_dir.glob("payroll_pro_auto_backup_*.db"),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        for old in auto_files[keep_count:]:
            try:
                old.unlink(missing_ok=True)
            except OSError:
                pass

    def run_auto_backup_if_due(
        self,
        session: SessionContext | None = None,
        *,
        force: bool = False,
    ) -> BackupInfo | None:
        """Create a daily automatic backup if enabled and not yet created today."""
        if not self._db.db_path.exists():
            return None
        enabled, keep_count, last_date = self.get_auto_backup_settings(None)
        if not enabled and not force:
            return None
        today = datetime.now().strftime("%Y-%m-%d")
        if last_date == today and not force:
            return None

        self._backup_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        dest = self._backup_dir / f"payroll_pro_auto_backup_{stamp}.db"
        counter = 1
        while dest.exists():
            dest = self._backup_dir / f"payroll_pro_auto_backup_{stamp}_{counter}.db"
            counter += 1
        info = self._perform_online_backup(
            dest,
            backup_type="AUTO",
            actor=session,
            notes=f"Automatic daily backup ({today})",
        )
        self._prune_auto_backups(keep_count)
        return info

    def create_pre_update_backup(
        self,
        session: SessionContext | None,
        *,
        target_version: str = "",
    ) -> BackupInfo:
        """Create a verified PRE_UPDATE safety backup before installing a future release."""
        actor = require_permission(session, Permission.BACKUP_CREATE)
        self._backup_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        ver_tag = f"_v{target_version.strip().replace('.', '_')}" if target_version.strip() else ""
        dest = self._backup_dir / f"payroll_pro_pre_update{ver_tag}_{stamp}.db"
        counter = 1
        while dest.exists():
            dest = self._backup_dir / f"payroll_pro_pre_update{ver_tag}_{stamp}_{counter}.db"
            counter += 1
        note = (
            f"Safety backup before updating to v{target_version.strip()}"
            if target_version.strip()
            else "Safety backup before application update"
        )
        return self._perform_online_backup(dest, backup_type="PRE_UPDATE", actor=actor, notes=note)

    def run_health_check(self, session: SessionContext | None) -> tuple[bool, str]:
        if session is None:
            require_permission(session, Permission.DASHBOARD_VIEW)
        return self._db.check_integrity()
