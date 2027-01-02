"""Authentication service: initial setup, login/logout, lockout, and password changes."""

from __future__ import annotations

import re
from datetime import timedelta

from payroll_pro.config import LOCKOUT_MINUTES, MAX_FAILED_LOGIN_ATTEMPTS
from payroll_pro.database.connection import DatabaseManager
from payroll_pro.database.repositories import RoleRepository, UserRepository
from payroll_pro.exceptions import (
    AccountLockedError,
    AuthenticationError,
    ConflictError,
    ValidationError,
)
from payroll_pro.models import SessionContext
from payroll_pro.security.passwords import (
    hash_password,
    validate_password_strength,
    verify_password,
)
from payroll_pro.security.permissions import Permission, RoleCode, require_permission
from payroll_pro.services.audit_service import AuditService
from payroll_pro.time_utils import format_display_timestamp, utc_now, utc_now_iso

_USERNAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{2,31}$")


def validate_username(username: str) -> str:
    cleaned = username.strip()
    if not _USERNAME_RE.match(cleaned):
        raise ValidationError(
            "Username must be 3–32 characters and start with a letter or number "
            "(allowed: letters, numbers, '.', '_', '-')."
        )
    return cleaned


def validate_full_name(full_name: str) -> str:
    cleaned = " ".join(full_name.strip().split())
    if len(cleaned) < 2 or len(cleaned) > 100:
        raise ValidationError("Full name must be between 2 and 100 characters.")
    return cleaned


class AuthService:
    """Manages desktop user authentication and active session state."""

    def __init__(
        self,
        db: DatabaseManager,
        audit_service: AuditService,
        user_repo: UserRepository | None = None,
        role_repo: RoleRepository | None = None,
    ) -> None:
        self._db = db
        self._audit = audit_service
        self._users = user_repo or UserRepository()
        self._roles = role_repo or RoleRepository()
        self._session: SessionContext | None = None

    @property
    def current_session(self) -> SessionContext | None:
        return self._session

    def set_session(self, session: SessionContext | None) -> None:
        self._session = session

    def is_first_run(self) -> bool:
        """Return True when no user accounts exist yet."""
        with self._db.connection() as conn:
            return self._users.count_all(conn) == 0

    def setup_initial_admin(
        self,
        *,
        username: str,
        full_name: str,
        password: str,
        confirm_password: str,
        company_setup: dict[str, str | bool] | None = None,
    ) -> SessionContext:
        """Create the very first Administrator account atomically (never resets existing accounts)."""
        clean_username = validate_username(username)
        clean_name = validate_full_name(full_name)
        if password != confirm_password:
            raise ValidationError("Password and confirmation password do not match.")
        validate_password_strength(password)
        pwd_hash = hash_password(password)
        now = utc_now_iso()

        with self._db.transaction() as conn:
            if self._users.count_all(conn) > 0:
                raise ConflictError("Initial administrator setup has already been completed.")
            admin_role = self._roles.get_by_code(conn, RoleCode.ADMIN)
            if admin_role is None:
                raise ConflictError("Administrator role is missing from the database.")
            user_id = self._users.create(
                conn,
                username=clean_username,
                full_name=clean_name,
                password_hash=pwd_hash,
                role_id=admin_role.id,
                is_active=True,
                must_change_password=False,
                created_by=None,
                now=now,
            )
            self._users.record_login_success(conn, user_id, now)
            user = self._users.get_by_id(conn, user_id)
            assert user is not None

            if company_setup:
                co_name = str(company_setup.get("company_name", "")).strip()
                co_addr = str(company_setup.get("company_address", "")).strip()
                co_phone = str(company_setup.get("company_phone", "")).strip()
                co_email = str(company_setup.get("company_email", "")).strip()
                fy_label = str(company_setup.get("financial_year", "")).strip()
                auto_bak = "1" if company_setup.get("auto_backup_enabled", True) else "0"

                if co_name:
                    conn.execute(
                        "INSERT INTO app_settings (key, value, updated_at, updated_by) VALUES ('company_name', ?, ?, ?) "
                        "ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at, updated_by = excluded.updated_by",
                        (co_name, now, user.id),
                    )
                    conn.execute(
                        "UPDATE payslip_settings SET company_name = ?, company_address = ?, company_phone = ?, company_email = ?, updated_by = ?, updated_at = ? WHERE id = 1",
                        (co_name, co_addr, co_phone, co_email, user.id, now),
                    )
                if fy_label:
                    conn.execute(
                        "INSERT INTO app_settings (key, value, updated_at, updated_by) VALUES ('financial_year', ?, ?, ?) "
                        "ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at, updated_by = excluded.updated_by",
                        (fy_label, now, user.id),
                    )
                conn.execute(
                    "INSERT INTO app_settings (key, value, updated_at, updated_by) VALUES ('auto_backup_enabled', ?, ?, ?) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at, updated_by = excluded.updated_by",
                    (auto_bak, now, user.id),
                )

            self._audit.log(
                conn,
                action="INITIAL_ADMIN_CREATED",
                actor_user_id=user.id,
                actor_username=user.username,
                entity_type="user",
                entity_id=user.id,
                status="SUCCESS",
                details={"role": admin_role.code, "full_name": clean_name},
            )
            session = SessionContext(user=user, permissions=admin_role.permissions, login_at=now)
        self._session = session
        return session

    def login(self, username: str, password: str) -> SessionContext:
        """Authenticate a user by username and password with lockout protection."""
        clean_username = username.strip()
        if not clean_username or not password:
            raise ValidationError("Please enter both username and password.")

        now_dt = utc_now()
        now_iso = now_dt.replace(microsecond=0).isoformat()
        error_to_raise: Exception | None = None
        session: SessionContext | None = None

        with self._db.transaction() as conn:
            record = self._users.get_auth_record(conn, clean_username)
            if record is None:
                self._audit.log(
                    conn,
                    action="LOGIN_FAILED",
                    actor_user_id=None,
                    actor_username=clean_username,
                    entity_type="auth",
                    entity_id=clean_username,
                    status="FAILED",
                    details={"reason": "unknown_username"},
                )
                error_to_raise = AuthenticationError("Invalid username or password.")
            else:
                user, stored_hash = record
                if not user.is_active:
                    self._audit.log(
                        conn,
                        action="LOGIN_FAILED",
                        actor_user_id=user.id,
                        actor_username=user.username,
                        entity_type="user",
                        entity_id=user.id,
                        status="DENIED",
                        details={"reason": "inactive_account"},
                    )
                    error_to_raise = AuthenticationError(
                        "This user account is inactive. Please contact your Administrator."
                    )
                elif user.is_locked(now_dt):
                    unlock_str = format_display_timestamp(user.locked_until)
                    self._audit.log(
                        conn,
                        action="LOGIN_BLOCKED_LOCKED",
                        actor_user_id=user.id,
                        actor_username=user.username,
                        entity_type="user",
                        entity_id=user.id,
                        status="DENIED",
                        details={"locked_until": user.locked_until},
                    )
                    error_to_raise = AccountLockedError(
                        f"Account is temporarily locked due to repeated failed attempts. "
                        f"Try again after {unlock_str} or ask an Administrator to reset the password."
                    )
                elif not verify_password(password, stored_hash):
                    attempts = user.failed_login_attempts + 1
                    locked_until: str | None = None
                    if attempts >= MAX_FAILED_LOGIN_ATTEMPTS:
                        lock_dt = (now_dt + timedelta(minutes=LOCKOUT_MINUTES)).replace(microsecond=0)
                        locked_until = lock_dt.isoformat()
                    self._users.record_login_failure(conn, user.id, attempts, locked_until, now_iso)
                    if locked_until:
                        self._audit.log(
                            conn,
                            action="ACCOUNT_LOCKED",
                            actor_user_id=user.id,
                            actor_username=user.username,
                            entity_type="user",
                            entity_id=user.id,
                            status="WARNING",
                            details={
                                "failed_attempts": attempts,
                                "locked_until": locked_until,
                            },
                        )
                        error_to_raise = AccountLockedError(
                            f"Too many failed login attempts ({attempts}). "
                            f"This account is locked for {LOCKOUT_MINUTES} minutes."
                        )
                    else:
                        remaining = MAX_FAILED_LOGIN_ATTEMPTS - attempts
                        self._audit.log(
                            conn,
                            action="LOGIN_FAILED",
                            actor_user_id=user.id,
                            actor_username=user.username,
                            entity_type="user",
                            entity_id=user.id,
                            status="FAILED",
                            details={"reason": "bad_password", "failed_attempts": attempts},
                        )
                        error_to_raise = AuthenticationError(
                            f"Invalid username or password. ({remaining} attempt(s) remaining before lockout.)"
                        )
                else:
                    self._users.record_login_success(conn, user.id, now_iso)
                    updated_user = self._users.get_by_id(conn, user.id)
                    assert updated_user is not None
                    perms = self._roles.get_permission_codes(conn, updated_user.role_id)
                    self._audit.log(
                        conn,
                        action="LOGIN_SUCCESS",
                        actor_user_id=updated_user.id,
                        actor_username=updated_user.username,
                        entity_type="user",
                        entity_id=updated_user.id,
                        status="SUCCESS",
                        details={"role": updated_user.role_code},
                    )
                    session = SessionContext(user=updated_user, permissions=perms, login_at=now_iso)

        if error_to_raise is not None:
            raise error_to_raise
        assert session is not None
        self._session = session
        return session

    def logout(self, session: SessionContext | None = None) -> None:
        """Clear the active session and record the logout event."""
        active = session or self._session
        if active is not None:
            self._audit.log_standalone(
                action="LOGOUT",
                actor_user_id=active.user.id,
                actor_username=active.user.username,
                entity_type="user",
                entity_id=active.user.id,
                status="SUCCESS",
            )
        self._session = None

    def change_own_password(
        self,
        session: SessionContext | None,
        *,
        current_password: str,
        new_password: str,
        confirm_password: str,
    ) -> SessionContext:
        """Allow the authenticated user to change their own password."""
        active = require_permission(session, Permission.PASSWORD_CHANGE_OWN)
        if not current_password:
            raise ValidationError("Please enter your current password.")
        if new_password != confirm_password:
            raise ValidationError("New password and confirmation do not match.")
        if current_password == new_password:
            raise ValidationError("New password must be different from your current password.")
        validate_password_strength(new_password)

        now = utc_now_iso()
        new_hash = hash_password(new_password)

        with self._db.transaction() as conn:
            stored = self._users.get_password_hash(conn, active.user.id)
            if stored is None or not verify_password(current_password, stored):
                self._audit.log(
                    conn,
                    action="PASSWORD_CHANGE_FAILED",
                    actor_user_id=active.user.id,
                    actor_username=active.user.username,
                    entity_type="user",
                    entity_id=active.user.id,
                    status="FAILED",
                    details={"reason": "wrong_current_password"},
                )
                raise AuthenticationError("Current password is incorrect.")

            self._users.update_password(
                conn,
                user_id=active.user.id,
                password_hash=new_hash,
                must_change_password=False,
                updated_at=now,
            )
            updated_user = self._users.get_by_id(conn, active.user.id)
            assert updated_user is not None
            perms = self._roles.get_permission_codes(conn, updated_user.role_id)
            self._audit.log(
                conn,
                action="PASSWORD_CHANGED",
                actor_user_id=updated_user.id,
                actor_username=updated_user.username,
                entity_type="user",
                entity_id=updated_user.id,
                status="SUCCESS",
                details={"self_service": True},
            )
            new_session = SessionContext(
                user=updated_user, permissions=perms, login_at=active.login_at
            )

        if self._session and self._session.user.id == active.user.id:
            self._session = new_session
        return new_session
