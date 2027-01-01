"""Audit logging service for tracking security and administrative events."""

from __future__ import annotations

import sqlite3
from typing import Any

from payroll_pro.database.connection import DatabaseManager
from payroll_pro.database.repositories import AuditRepository
from payroll_pro.models import AuditFilter, AuditLogEntry, SessionContext
from payroll_pro.security.permissions import Permission, require_permission
from payroll_pro.time_utils import utc_now_iso


class AuditService:
    """Records and queries immutable audit trail entries."""

    def __init__(self, db: DatabaseManager, repo: AuditRepository | None = None) -> None:
        self._db = db
        self._repo = repo or AuditRepository()

    def log(
        self,
        conn: sqlite3.Connection,
        *,
        action: str,
        actor_user_id: int | None,
        actor_username: str,
        entity_type: str | None = None,
        entity_id: str | int | None = None,
        status: str = "SUCCESS",
        details: dict[str, Any] | None = None,
    ) -> int:
        """Write an audit entry inside an existing database transaction."""
        return self._repo.insert(
            conn,
            timestamp=utc_now_iso(),
            actor_user_id=actor_user_id,
            actor_username=actor_username or "system",
            action=action,
            entity_type=entity_type,
            entity_id=str(entity_id) if entity_id is not None else None,
            status=status,
            details=details,
        )

    def log_standalone(
        self,
        *,
        action: str,
        actor_user_id: int | None,
        actor_username: str,
        entity_type: str | None = None,
        entity_id: str | int | None = None,
        status: str = "SUCCESS",
        details: dict[str, Any] | None = None,
    ) -> int:
        """Write an audit entry in its own atomic transaction."""
        with self._db.transaction() as conn:
            return self.log(
                conn,
                action=action,
                actor_user_id=actor_user_id,
                actor_username=actor_username,
                entity_type=entity_type,
                entity_id=entity_id,
                status=status,
                details=details,
            )

    def query_logs(
        self,
        session: SessionContext | None,
        flt: AuditFilter | None = None,
    ) -> tuple[list[AuditLogEntry], int]:
        """Search and paginate audit logs (requires audit.view permission)."""
        require_permission(session, Permission.AUDIT_VIEW)
        criteria = flt or AuditFilter()
        with self._db.connection() as conn:
            return self._repo.query(conn, criteria)

    def list_actions(self, session: SessionContext | None) -> list[str]:
        """Return distinct action codes present in the audit log."""
        require_permission(session, Permission.AUDIT_VIEW)
        with self._db.connection() as conn:
            return self._repo.distinct_actions(conn)
