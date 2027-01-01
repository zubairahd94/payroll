"""Pure SQLite data-access repositories (no business rules or UI)."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from payroll_pro.models import AuditFilter, AuditLogEntry, BackupInfo, Role, User


def _row_to_user(row: sqlite3.Row) -> User:
    return User(
        id=int(row["id"]),
        username=str(row["username"]),
        full_name=str(row["full_name"]),
        role_id=int(row["role_id"]),
        role_code=str(row["role_code"]),
        role_name=str(row["role_name"]),
        is_active=bool(row["is_active"]),
        must_change_password=bool(row["must_change_password"]),
        failed_login_attempts=int(row["failed_login_attempts"]),
        locked_until=row["locked_until"],
        last_login_at=row["last_login_at"],
        password_changed_at=row["password_changed_at"],
        created_by=int(row["created_by"]) if row["created_by"] is not None else None,
        created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]),
    )


def _row_to_audit(row: sqlite3.Row) -> AuditLogEntry:
    raw = row["details_json"]
    details: dict[str, Any] = {}
    if raw:
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                details = parsed
        except (json.JSONDecodeError, TypeError):
            details = {"raw": str(raw)}
    return AuditLogEntry(
        id=int(row["id"]),
        timestamp=str(row["timestamp"]),
        actor_user_id=int(row["actor_user_id"]) if row["actor_user_id"] is not None else None,
        actor_username=str(row["actor_username"]),
        action=str(row["action"]),
        entity_type=row["entity_type"],
        entity_id=row["entity_id"],
        status=str(row["status"]),
        details=details,
    )


_USER_SELECT = """
SELECT
    u.id,
    u.username,
    u.full_name,
    u.role_id,
    r.code AS role_code,
    r.name AS role_name,
    u.is_active,
    u.must_change_password,
    u.failed_login_attempts,
    u.locked_until,
    u.last_login_at,
    u.password_changed_at,
    u.created_by,
    u.created_at,
    u.updated_at
FROM users u
JOIN roles r ON r.id = u.role_id
"""


class RoleRepository:
    """Data access for roles and role-permission mappings."""

    def list_roles(self, conn: sqlite3.Connection) -> list[Role]:
        rows = conn.execute(
            "SELECT id, code, name, description, is_system, created_at FROM roles ORDER BY id"
        ).fetchall()
        roles: list[Role] = []
        for row in rows:
            perm_rows = conn.execute(
                """
                SELECT p.code
                FROM role_permissions rp
                JOIN permissions p ON p.id = rp.permission_id
                WHERE rp.role_id = ?
                ORDER BY p.id
                """,
                (row["id"],),
            ).fetchall()
            perms = frozenset(str(pr["code"]) for pr in perm_rows)
            roles.append(
                Role(
                    id=int(row["id"]),
                    code=str(row["code"]),
                    name=str(row["name"]),
                    description=str(row["description"]),
                    is_system=bool(row["is_system"]),
                    created_at=str(row["created_at"]),
                    permissions=perms,
                )
            )
        return roles

    def get_by_id(self, conn: sqlite3.Connection, role_id: int) -> Role | None:
        row = conn.execute(
            "SELECT id, code, name, description, is_system, created_at FROM roles WHERE id = ?",
            (role_id,),
        ).fetchone()
        if not row:
            return None
        perms = self.get_permission_codes(conn, int(row["id"]))
        return Role(
            id=int(row["id"]),
            code=str(row["code"]),
            name=str(row["name"]),
            description=str(row["description"]),
            is_system=bool(row["is_system"]),
            created_at=str(row["created_at"]),
            permissions=perms,
        )

    def get_by_code(self, conn: sqlite3.Connection, code: str) -> Role | None:
        row = conn.execute(
            "SELECT id, code, name, description, is_system, created_at FROM roles WHERE code = ?",
            (code,),
        ).fetchone()
        if not row:
            return None
        perms = self.get_permission_codes(conn, int(row["id"]))
        return Role(
            id=int(row["id"]),
            code=str(row["code"]),
            name=str(row["name"]),
            description=str(row["description"]),
            is_system=bool(row["is_system"]),
            created_at=str(row["created_at"]),
            permissions=perms,
        )

    def get_permission_codes(self, conn: sqlite3.Connection, role_id: int) -> frozenset[str]:
        rows = conn.execute(
            """
            SELECT p.code
            FROM role_permissions rp
            JOIN permissions p ON p.id = rp.permission_id
            WHERE rp.role_id = ?
            """,
            (role_id,),
        ).fetchall()
        return frozenset(str(r["code"]) for r in rows)


class UserRepository:
    """Data access for user accounts."""

    def count_all(self, conn: sqlite3.Connection) -> int:
        row = conn.execute("SELECT COUNT(*) AS cnt FROM users").fetchone()
        return int(row["cnt"]) if row else 0

    def count_active_by_role_code(self, conn: sqlite3.Connection, role_code: str) -> int:
        row = conn.execute(
            """
            SELECT COUNT(*) AS cnt
            FROM users u
            JOIN roles r ON r.id = u.role_id
            WHERE r.code = ? AND u.is_active = 1
            """,
            (role_code,),
        ).fetchone()
        return int(row["cnt"]) if row else 0

    def list_users(self, conn: sqlite3.Connection) -> list[User]:
        rows = conn.execute(_USER_SELECT + " ORDER BY u.username COLLATE NOCASE").fetchall()
        return [_row_to_user(r) for r in rows]

    def get_by_id(self, conn: sqlite3.Connection, user_id: int) -> User | None:
        row = conn.execute(_USER_SELECT + " WHERE u.id = ?", (user_id,)).fetchone()
        return _row_to_user(row) if row else None

    def get_by_username(self, conn: sqlite3.Connection, username: str) -> User | None:
        row = conn.execute(
            _USER_SELECT + " WHERE u.username = ? COLLATE NOCASE", (username,)
        ).fetchone()
        return _row_to_user(row) if row else None

    def get_auth_record(self, conn: sqlite3.Connection, username: str) -> tuple[User, str] | None:
        row = conn.execute(
            """
            SELECT
                u.id, u.username, u.full_name, u.password_hash,
                u.role_id, r.code AS role_code, r.name AS role_name,
                u.is_active, u.must_change_password, u.failed_login_attempts,
                u.locked_until, u.last_login_at, u.password_changed_at,
                u.created_by, u.created_at, u.updated_at
            FROM users u
            JOIN roles r ON r.id = u.role_id
            WHERE u.username = ? COLLATE NOCASE
            """,
            (username,),
        ).fetchone()
        if not row:
            return None
        return _row_to_user(row), str(row["password_hash"])

    def get_password_hash(self, conn: sqlite3.Connection, user_id: int) -> str | None:
        row = conn.execute("SELECT password_hash FROM users WHERE id = ?", (user_id,)).fetchone()
        return str(row["password_hash"]) if row else None

    def create(
        self,
        conn: sqlite3.Connection,
        *,
        username: str,
        full_name: str,
        password_hash: str,
        role_id: int,
        is_active: bool,
        must_change_password: bool,
        created_by: int | None,
        now: str,
    ) -> int:
        cursor = conn.execute(
            """
            INSERT INTO users (
                username, full_name, password_hash, role_id,
                is_active, must_change_password, failed_login_attempts,
                locked_until, last_login_at, password_changed_at,
                created_by, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, 0, NULL, NULL, ?, ?, ?, ?)
            """,
            (
                username,
                full_name,
                password_hash,
                role_id,
                1 if is_active else 0,
                1 if must_change_password else 0,
                now,
                created_by,
                now,
                now,
            ),
        )
        return int(cursor.lastrowid)

    def update(
        self,
        conn: sqlite3.Connection,
        *,
        user_id: int,
        full_name: str,
        role_id: int,
        is_active: bool,
        updated_at: str,
    ) -> None:
        conn.execute(
            """
            UPDATE users
            SET full_name = ?, role_id = ?, is_active = ?, updated_at = ?
            WHERE id = ?
            """,
            (full_name, role_id, 1 if is_active else 0, updated_at, user_id),
        )

    def update_password(
        self,
        conn: sqlite3.Connection,
        *,
        user_id: int,
        password_hash: str,
        must_change_password: bool,
        updated_at: str,
    ) -> None:
        conn.execute(
            """
            UPDATE users
            SET password_hash = ?,
                must_change_password = ?,
                failed_login_attempts = 0,
                locked_until = NULL,
                password_changed_at = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (password_hash, 1 if must_change_password else 0, updated_at, updated_at, user_id),
        )

    def record_login_success(self, conn: sqlite3.Connection, user_id: int, now: str) -> None:
        conn.execute(
            """
            UPDATE users
            SET failed_login_attempts = 0,
                locked_until = NULL,
                last_login_at = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (now, now, user_id),
        )

    def record_login_failure(
        self,
        conn: sqlite3.Connection,
        user_id: int,
        attempts: int,
        locked_until: str | None,
        now: str,
    ) -> None:
        conn.execute(
            """
            UPDATE users
            SET failed_login_attempts = ?,
                locked_until = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (attempts, locked_until, now, user_id),
        )

    def unlock_user(self, conn: sqlite3.Connection, user_id: int, now: str) -> None:
        conn.execute(
            """
            UPDATE users
            SET failed_login_attempts = 0,
                locked_until = NULL,
                updated_at = ?
            WHERE id = ?
            """,
            (now, user_id),
        )


class AuditRepository:
    """Data access for immutable audit logs."""

    def insert(
        self,
        conn: sqlite3.Connection,
        *,
        timestamp: str,
        actor_user_id: int | None,
        actor_username: str,
        action: str,
        entity_type: str | None,
        entity_id: str | None,
        status: str,
        details: dict[str, Any] | None,
    ) -> int:
        details_json = json.dumps(details or {}, ensure_ascii=False, sort_keys=True)
        cursor = conn.execute(
            """
            INSERT INTO audit_logs (
                timestamp, actor_user_id, actor_username,
                action, entity_type, entity_id, status, details_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                timestamp,
                actor_user_id,
                actor_username,
                action,
                entity_type,
                entity_id,
                status,
                details_json,
            ),
        )
        return int(cursor.lastrowid)

    def _build_where(self, flt: AuditFilter) -> tuple[str, list[Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if flt.action:
            clauses.append("action = ?")
            params.append(flt.action)
        if flt.status:
            clauses.append("status = ?")
            params.append(flt.status)
        if flt.actor_username:
            clauses.append("actor_username LIKE ?")
            params.append(f"%{flt.actor_username}%")
        if flt.date_from:
            clauses.append("substr(timestamp, 1, 10) >= ?")
            params.append(flt.date_from)
        if flt.date_to:
            clauses.append("substr(timestamp, 1, 10) <= ?")
            params.append(flt.date_to)
        if flt.search:
            like = f"%{flt.search}%"
            clauses.append(
                "(actor_username LIKE ? OR action LIKE ? OR COALESCE(entity_type, '') LIKE ? "
                "OR COALESCE(entity_id, '') LIKE ? OR COALESCE(details_json, '') LIKE ?)"
            )
            params.extend([like, like, like, like, like])
        where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        return where_sql, params

    def query(self, conn: sqlite3.Connection, flt: AuditFilter) -> tuple[list[AuditLogEntry], int]:
        where_sql, params = self._build_where(flt)
        count_row = conn.execute(
            f"SELECT COUNT(*) AS cnt FROM audit_logs {where_sql}", params
        ).fetchone()
        total = int(count_row["cnt"]) if count_row else 0
        rows = conn.execute(
            f"""
            SELECT id, timestamp, actor_user_id, actor_username,
                   action, entity_type, entity_id, status, details_json
            FROM audit_logs
            {where_sql}
            ORDER BY id DESC
            LIMIT ? OFFSET ?
            """,
            [*params, flt.limit, flt.offset],
        ).fetchall()
        return [_row_to_audit(r) for r in rows], total

    def distinct_actions(self, conn: sqlite3.Connection) -> list[str]:
        rows = conn.execute(
            "SELECT DISTINCT action FROM audit_logs ORDER BY action"
        ).fetchall()
        return [str(r["action"]) for r in rows]

    def count_all(self, conn: sqlite3.Connection) -> int:
        row = conn.execute("SELECT COUNT(*) AS cnt FROM audit_logs").fetchone()
        return int(row["cnt"]) if row else 0

    def count_since_date(self, conn: sqlite3.Connection, iso_date_prefix: str) -> int:
        row = conn.execute(
            "SELECT COUNT(*) AS cnt FROM audit_logs WHERE substr(timestamp, 1, 10) >= ?",
            (iso_date_prefix,),
        ).fetchone()
        return int(row["cnt"]) if row else 0

    def recent(self, conn: sqlite3.Connection, limit: int = 8) -> list[AuditLogEntry]:
        rows = conn.execute(
            """
            SELECT id, timestamp, actor_user_id, actor_username,
                   action, entity_type, entity_id, status, details_json
            FROM audit_logs
            ORDER BY id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [_row_to_audit(r) for r in rows]


class SettingsRepository:
    """Data access for key-value application settings."""

    def get_all(self, conn: sqlite3.Connection) -> dict[str, str]:
        rows = conn.execute("SELECT key, value FROM app_settings").fetchall()
        return {str(r["key"]): str(r["value"]) for r in rows}

    def get(self, conn: sqlite3.Connection, key: str, default: str = "") -> str:
        row = conn.execute("SELECT value FROM app_settings WHERE key = ?", (key,)).fetchone()
        return str(row["value"]) if row else default

    def set(
        self,
        conn: sqlite3.Connection,
        key: str,
        value: str,
        now: str,
        updated_by: int | None = None,
    ) -> None:
        conn.execute(
            """
            INSERT INTO app_settings (key, value, updated_at, updated_by)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(key) DO UPDATE SET
                value = excluded.value,
                updated_at = excluded.updated_at,
                updated_by = excluded.updated_by
            """,
            (key, value, now, updated_by),
        )


class BackupRepository:
    """Data access for backup history metadata."""

    def record(
        self,
        conn: sqlite3.Connection,
        *,
        file_name: str,
        file_path: str,
        backup_type: str,
        size_bytes: int,
        sha256: str,
        integrity_status: str,
        created_by: int | None,
        created_at: str,
        notes: str = "",
    ) -> int:
        cursor = conn.execute(
            """
            INSERT INTO backup_history (
                file_name, file_path, backup_type, size_bytes,
                sha256, integrity_status, created_by, created_at, notes
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                file_name,
                file_path,
                backup_type,
                size_bytes,
                sha256,
                integrity_status,
                created_by,
                created_at,
                notes,
            ),
        )
        return int(cursor.lastrowid)

    def list_all(self, conn: sqlite3.Connection) -> list[BackupInfo]:
        rows = conn.execute(
            """
            SELECT b.file_name, b.file_path, b.backup_type, b.size_bytes,
                   b.sha256, b.integrity_status, b.created_at,
                   COALESCE(u.username, 'system') AS created_by_name,
                   COALESCE(b.notes, '') AS notes
            FROM backup_history b
            LEFT JOIN users u ON u.id = b.created_by
            ORDER BY b.id DESC
            """
        ).fetchall()
        return [
            BackupInfo(
                file_name=str(r["file_name"]),
                file_path=str(r["file_path"]),
                backup_type=str(r["backup_type"]),
                size_bytes=int(r["size_bytes"]),
                sha256=str(r["sha256"]),
                integrity_status=str(r["integrity_status"]),
                created_at=str(r["created_at"]),
                created_by_name=str(r["created_by_name"]),
                notes=str(r["notes"]),
            )
            for r in rows
        ]
