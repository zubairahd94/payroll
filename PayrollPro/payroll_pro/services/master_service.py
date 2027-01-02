"""Business service for Departments, Employee Categories, and Payment Modes."""

from __future__ import annotations

import sqlite3

from payroll_pro.database.connection import DatabaseManager
from payroll_pro.database.repositories_phase2 import (
    CategoryRepository,
    DepartmentRepository,
    PaymentModeRepository,
    _BaseMasterRepository,
)
from payroll_pro.exceptions import (
    AuthorizationError,
    ConflictError,
    NotFoundError,
    ValidationError,
)
from payroll_pro.models import MasterItem, SessionContext
from payroll_pro.security.permissions import Permission, require_permission
from payroll_pro.services.audit_service import AuditService
from payroll_pro.time_utils import utc_now_iso


class MasterKind:
    DEPARTMENT = "department"
    CATEGORY = "category"
    PAYMENT_MODE = "payment_mode"


_KIND_META: dict[str, tuple[str, str]] = {
    MasterKind.DEPARTMENT: ("Department", "DEPARTMENT"),
    MasterKind.CATEGORY: ("Employee Category", "CATEGORY"),
    MasterKind.PAYMENT_MODE: ("Payment Mode", "PAYMENT_MODE"),
}


def _validate_master_name(label: str, name: str) -> str:
    cleaned = " ".join(name.strip().split())
    if len(cleaned) < 2 or len(cleaned) > 80:
        raise ValidationError(f"{label} name must be between 2 and 80 characters.")
    return cleaned


def _validate_description(description: str) -> str:
    cleaned = description.strip()
    if len(cleaned) > 250:
        raise ValidationError("Description must be 250 characters or fewer.")
    return cleaned


def _require_master_read(session: SessionContext | None) -> SessionContext:
    if session is None:
        raise AuthorizationError("Authentication is required to perform this action.")
    if not (
        session.has_permission(Permission.MASTERS_MANAGE)
        or session.has_permission(Permission.EMPLOYEES_VIEW)
    ):
        require_permission(session, Permission.MASTERS_MANAGE)
    return session


class MasterService:
    """Manages Phase 2 lookup masters with duplicate protection, RBAC, and audit logs."""

    def __init__(
        self,
        db: DatabaseManager,
        audit_service: AuditService,
        department_repo: DepartmentRepository | None = None,
        category_repo: CategoryRepository | None = None,
        payment_mode_repo: PaymentModeRepository | None = None,
    ) -> None:
        self._db = db
        self._audit = audit_service
        self._repos: dict[str, _BaseMasterRepository] = {
            MasterKind.DEPARTMENT: department_repo or DepartmentRepository(),
            MasterKind.CATEGORY: category_repo or CategoryRepository(),
            MasterKind.PAYMENT_MODE: payment_mode_repo or PaymentModeRepository(),
        }

    def _repo(self, kind: str) -> tuple[_BaseMasterRepository, str, str]:
        if kind not in self._repos:
            raise ValidationError(f"Unknown master type: '{kind}'.")
        label, audit_prefix = _KIND_META[kind]
        return self._repos[kind], label, audit_prefix

    def list_items(
        self,
        session: SessionContext | None,
        kind: str,
        *,
        search: str = "",
        active_only: bool | None = None,
    ) -> list[MasterItem]:
        _require_master_read(session)
        repo, _label, _prefix = self._repo(kind)
        with self._db.connection() as conn:
            return repo.list_all(conn, search=search.strip(), active_only=active_only)

    def create_item(
        self,
        session: SessionContext | None,
        kind: str,
        *,
        name: str,
        description: str = "",
        is_active: bool = True,
    ) -> MasterItem:
        actor = require_permission(session, Permission.MASTERS_MANAGE)
        repo, label, prefix = self._repo(kind)
        clean_name = _validate_master_name(label, name)
        clean_desc = _validate_description(description)
        now = utc_now_iso()

        try:
            with self._db.transaction() as conn:
                if repo.get_by_name(conn, clean_name) is not None:
                    raise ConflictError(f"{label} '{clean_name}' already exists.")
                item_id = repo.create(
                    conn,
                    name=clean_name,
                    description=clean_desc,
                    is_active=is_active,
                    created_by=actor.user.id,
                    now=now,
                )
                created = repo.get_by_id(conn, item_id)
                assert created is not None
                self._audit.log(
                    conn,
                    action=f"{prefix}_CREATED",
                    actor_user_id=actor.user.id,
                    actor_username=actor.user.username,
                    entity_type=kind,
                    entity_id=created.id,
                    status="SUCCESS",
                    details={
                        "name": created.name,
                        "description": created.description,
                        "is_active": created.is_active,
                    },
                )
                return created
        except sqlite3.IntegrityError as exc:
            raise ConflictError(f"{label} '{clean_name}' already exists.") from exc

    def update_item(
        self,
        session: SessionContext | None,
        kind: str,
        *,
        item_id: int,
        name: str,
        description: str = "",
        is_active: bool = True,
    ) -> MasterItem:
        actor = require_permission(session, Permission.MASTERS_MANAGE)
        repo, label, prefix = self._repo(kind)
        clean_name = _validate_master_name(label, name)
        clean_desc = _validate_description(description)
        now = utc_now_iso()

        try:
            with self._db.transaction() as conn:
                existing = repo.get_by_id(conn, item_id)
                if existing is None:
                    raise NotFoundError(f"{label} was not found.")
                dup = repo.get_by_name(conn, clean_name)
                if dup is not None and dup.id != existing.id:
                    raise ConflictError(f"{label} '{clean_name}' already exists.")

                changes: dict[str, object] = {}
                if existing.name != clean_name:
                    changes["name"] = {"from": existing.name, "to": clean_name}
                if existing.description != clean_desc:
                    changes["description"] = {"from": existing.description, "to": clean_desc}
                if existing.is_active != is_active:
                    changes["is_active"] = {"from": existing.is_active, "to": is_active}

                repo.update(
                    conn,
                    item_id=existing.id,
                    name=clean_name,
                    description=clean_desc,
                    is_active=is_active,
                    updated_at=now,
                )
                updated = repo.get_by_id(conn, existing.id)
                assert updated is not None
                self._audit.log(
                    conn,
                    action=f"{prefix}_UPDATED",
                    actor_user_id=actor.user.id,
                    actor_username=actor.user.username,
                    entity_type=kind,
                    entity_id=updated.id,
                    status="SUCCESS",
                    details={"name": updated.name, "changes": changes},
                )
                return updated
        except sqlite3.IntegrityError as exc:
            raise ConflictError(f"{label} '{clean_name}' already exists.") from exc

    def set_item_active(
        self,
        session: SessionContext | None,
        kind: str,
        item_id: int,
        is_active: bool,
    ) -> MasterItem:
        actor = require_permission(session, Permission.MASTERS_MANAGE)
        repo, label, prefix = self._repo(kind)
        now = utc_now_iso()

        with self._db.transaction() as conn:
            existing = repo.get_by_id(conn, item_id)
            if existing is None:
                raise NotFoundError(f"{label} was not found.")
            if existing.is_active == is_active:
                return existing
            repo.update(
                conn,
                item_id=existing.id,
                name=existing.name,
                description=existing.description,
                is_active=is_active,
                updated_at=now,
            )
            updated = repo.get_by_id(conn, existing.id)
            assert updated is not None
            action = f"{prefix}_ACTIVATED" if is_active else f"{prefix}_DEACTIVATED"
            self._audit.log(
                conn,
                action=action,
                actor_user_id=actor.user.id,
                actor_username=actor.user.username,
                entity_type=kind,
                entity_id=updated.id,
                status="SUCCESS",
                details={"name": updated.name, "is_active": is_active},
            )
            return updated

    # Convenience typed helpers
    def list_departments(
        self, session: SessionContext | None, *, search: str = "", active_only: bool | None = None
    ) -> list[MasterItem]:
        return self.list_items(session, MasterKind.DEPARTMENT, search=search, active_only=active_only)

    def list_categories(
        self, session: SessionContext | None, *, search: str = "", active_only: bool | None = None
    ) -> list[MasterItem]:
        return self.list_items(session, MasterKind.CATEGORY, search=search, active_only=active_only)

    def list_payment_modes(
        self, session: SessionContext | None, *, search: str = "", active_only: bool | None = None
    ) -> list[MasterItem]:
        return self.list_items(session, MasterKind.PAYMENT_MODE, search=search, active_only=active_only)
