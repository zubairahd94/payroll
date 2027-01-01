"""User and role management service with strict RBAC and last-admin protection."""

from __future__ import annotations

import sqlite3

from payroll_pro.database.connection import DatabaseManager
from payroll_pro.database.repositories import RoleRepository, UserRepository
from payroll_pro.exceptions import (
    ConflictError,
    LastAdminProtectionError,
    NotFoundError,
    ValidationError,
)
from payroll_pro.models import Role, SessionContext, User
from payroll_pro.security.passwords import hash_password, validate_password_strength
from payroll_pro.security.permissions import Permission, RoleCode, require_permission
from payroll_pro.services.audit_service import AuditService
from payroll_pro.services.auth_service import validate_full_name, validate_username
from payroll_pro.time_utils import utc_now_iso


class UserService:
    """Business logic for managing users and viewing roles."""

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

    def list_roles(self, session: SessionContext | None) -> list[Role]:
        """List all system roles and their permissions."""
        if session is None:
            require_permission(session, Permission.ROLES_VIEW)
        # Users with users.manage or users.view also need role choices.
        if not (
            session.has_permission(Permission.ROLES_VIEW)
            or session.has_permission(Permission.USERS_VIEW)
            or session.has_permission(Permission.USERS_MANAGE)
        ):
            require_permission(session, Permission.ROLES_VIEW)
        with self._db.connection() as conn:
            return self._roles.list_roles(conn)

    def list_users(self, session: SessionContext | None) -> list[User]:
        require_permission(session, Permission.USERS_VIEW)
        with self._db.connection() as conn:
            return self._users.list_users(conn)

    def get_user(self, session: SessionContext | None, user_id: int) -> User:
        require_permission(session, Permission.USERS_VIEW)
        with self._db.connection() as conn:
            user = self._users.get_by_id(conn, user_id)
            if user is None:
                raise NotFoundError("User account was not found.")
            return user

    def create_user(
        self,
        session: SessionContext | None,
        *,
        username: str,
        full_name: str,
        password: str,
        confirm_password: str,
        role_id: int,
        is_active: bool = True,
        must_change_password: bool = True,
    ) -> User:
        actor = require_permission(session, Permission.USERS_MANAGE)
        clean_username = validate_username(username)
        clean_name = validate_full_name(full_name)
        if password != confirm_password:
            raise ValidationError("Password and confirmation password do not match.")
        validate_password_strength(password)
        pwd_hash = hash_password(password)
        now = utc_now_iso()

        try:
            with self._db.transaction() as conn:
                if self._users.get_by_username(conn, clean_username) is not None:
                    raise ConflictError(f"Username '{clean_username}' is already taken.")
                role = self._roles.get_by_id(conn, role_id)
                if role is None:
                    raise ValidationError("Selected role does not exist.")
                user_id = self._users.create(
                    conn,
                    username=clean_username,
                    full_name=clean_name,
                    password_hash=pwd_hash,
                    role_id=role.id,
                    is_active=is_active,
                    must_change_password=must_change_password,
                    created_by=actor.user.id,
                    now=now,
                )
                created = self._users.get_by_id(conn, user_id)
                assert created is not None
                self._audit.log(
                    conn,
                    action="USER_CREATED",
                    actor_user_id=actor.user.id,
                    actor_username=actor.user.username,
                    entity_type="user",
                    entity_id=created.id,
                    status="SUCCESS",
                    details={
                        "username": created.username,
                        "full_name": created.full_name,
                        "role": role.code,
                        "is_active": is_active,
                        "must_change_password": must_change_password,
                    },
                )
                return created
        except sqlite3.IntegrityError as exc:
            raise ConflictError(f"Could not create user '{clean_username}': {exc}") from exc

    def update_user(
        self,
        session: SessionContext | None,
        *,
        user_id: int,
        full_name: str,
        role_id: int,
        is_active: bool,
    ) -> User:
        actor = require_permission(session, Permission.USERS_MANAGE)
        clean_name = validate_full_name(full_name)
        now = utc_now_iso()

        with self._db.transaction() as conn:
            target = self._users.get_by_id(conn, user_id)
            if target is None:
                raise NotFoundError("User account was not found.")
            new_role = self._roles.get_by_id(conn, role_id)
            if new_role is None:
                raise ValidationError("Selected role does not exist.")

            # Prevent self-deactivation
            if target.id == actor.user.id and not is_active:
                raise ValidationError("You cannot deactivate your own active account.")

            # Protect the last active Administrator against deactivation or demotion
            was_active_admin = target.is_active and target.role_code == RoleCode.ADMIN
            will_be_active_admin = is_active and new_role.code == RoleCode.ADMIN
            if was_active_admin and not will_be_active_admin:
                active_admins = self._users.count_active_by_role_code(conn, RoleCode.ADMIN)
                if active_admins <= 1:
                    raise LastAdminProtectionError(
                        "Cannot deactivate or change the role of the last active Administrator account."
                    )

            changes: dict[str, object] = {}
            if target.full_name != clean_name:
                changes["full_name"] = {"from": target.full_name, "to": clean_name}
            if target.role_code != new_role.code:
                changes["role"] = {"from": target.role_code, "to": new_role.code}
            if target.is_active != is_active:
                changes["is_active"] = {"from": target.is_active, "to": is_active}

            self._users.update(
                conn,
                user_id=target.id,
                full_name=clean_name,
                role_id=new_role.id,
                is_active=is_active,
                updated_at=now,
            )
            updated = self._users.get_by_id(conn, target.id)
            assert updated is not None
            self._audit.log(
                conn,
                action="USER_UPDATED",
                actor_user_id=actor.user.id,
                actor_username=actor.user.username,
                entity_type="user",
                entity_id=updated.id,
                status="SUCCESS",
                details={"username": updated.username, "changes": changes},
            )
            return updated

    def set_user_active(
        self,
        session: SessionContext | None,
        user_id: int,
        is_active: bool,
    ) -> User:
        actor = require_permission(session, Permission.USERS_MANAGE)
        with self._db.connection() as conn:
            target = self._users.get_by_id(conn, user_id)
            if target is None:
                raise NotFoundError("User account was not found.")
        return self.update_user(
            actor,
            user_id=user_id,
            full_name=target.full_name,
            role_id=target.role_id,
            is_active=is_active,
        )

    def reset_user_password(
        self,
        session: SessionContext | None,
        *,
        user_id: int,
        new_password: str,
        confirm_password: str,
        must_change_password: bool = True,
    ) -> User:
        actor = require_permission(session, Permission.USERS_MANAGE)
        if new_password != confirm_password:
            raise ValidationError("New password and confirmation do not match.")
        validate_password_strength(new_password)
        pwd_hash = hash_password(new_password)
        now = utc_now_iso()

        with self._db.transaction() as conn:
            target = self._users.get_by_id(conn, user_id)
            if target is None:
                raise NotFoundError("User account was not found.")
            self._users.update_password(
                conn,
                user_id=target.id,
                password_hash=pwd_hash,
                must_change_password=must_change_password,
                updated_at=now,
            )
            updated = self._users.get_by_id(conn, target.id)
            assert updated is not None
            self._audit.log(
                conn,
                action="USER_PASSWORD_RESET",
                actor_user_id=actor.user.id,
                actor_username=actor.user.username,
                entity_type="user",
                entity_id=updated.id,
                status="SUCCESS",
                details={
                    "username": updated.username,
                    "must_change_password": must_change_password,
                },
            )
            return updated

    def unlock_user(self, session: SessionContext | None, user_id: int) -> User:
        actor = require_permission(session, Permission.USERS_MANAGE)
        now = utc_now_iso()
        with self._db.transaction() as conn:
            target = self._users.get_by_id(conn, user_id)
            if target is None:
                raise NotFoundError("User account was not found.")
            self._users.unlock_user(conn, target.id, now)
            updated = self._users.get_by_id(conn, target.id)
            assert updated is not None
            self._audit.log(
                conn,
                action="USER_UNLOCKED",
                actor_user_id=actor.user.id,
                actor_username=actor.user.username,
                entity_type="user",
                entity_id=updated.id,
                status="SUCCESS",
                details={"username": updated.username},
            )
            return updated
