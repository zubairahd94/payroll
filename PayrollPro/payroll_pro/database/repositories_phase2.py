"""Pure SQLite data-access repositories for Phase 2 masters, employees, and history."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from payroll_pro.config import EMPLOYEE_ID_PREFIX
from payroll_pro.models import Employee, EmployeeFilter, EmployeeHistoryEntry, MasterItem


def _row_to_master(row: sqlite3.Row, has_system: bool) -> MasterItem:
    return MasterItem(
        id=int(row["id"]),
        name=str(row["name"]),
        description=str(row["description"] or ""),
        is_active=bool(row["is_active"]),
        created_by=int(row["created_by"]) if row["created_by"] is not None else None,
        created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]),
        is_system=bool(row["is_system"]) if has_system else False,
        usage_count=int(row["usage_count"]) if "usage_count" in row.keys() else 0,
    )


def _row_to_employee(row: sqlite3.Row) -> Employee:
    return Employee(
        id=int(row["id"]),
        emp_code=str(row["emp_code"]),
        full_name=str(row["full_name"]),
        gender=str(row["gender"]),
        date_of_birth=str(row["date_of_birth"]),
        date_of_joining=str(row["date_of_joining"]),
        department_id=int(row["department_id"]),
        department_name=str(row["department_name"]),
        designation=str(row["designation"]),
        category_id=int(row["category_id"]),
        category_name=str(row["category_name"]),
        mobile_number=str(row["mobile_number"] or ""),
        address=str(row["address"] or ""),
        is_active=bool(row["is_active"]),
        deactivated_at=row["deactivated_at"],
        created_by=int(row["created_by"]) if row["created_by"] is not None else None,
        created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]),
    )


def _row_to_history(row: sqlite3.Row) -> EmployeeHistoryEntry:
    raw = row["changes_json"]
    changes: dict[str, Any] = {}
    if raw:
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                changes = parsed
        except (json.JSONDecodeError, TypeError):
            changes = {"raw": str(raw)}
    return EmployeeHistoryEntry(
        id=int(row["id"]),
        employee_id=int(row["employee_id"]),
        event_type=str(row["event_type"]),
        summary=str(row["summary"]),
        changes=changes,
        actor_user_id=int(row["actor_user_id"]) if row["actor_user_id"] is not None else None,
        actor_username=str(row["actor_username"]),
        created_at=str(row["created_at"]),
    )


class _BaseMasterRepository:
    """Shared SQL operations for simple name/description/active master tables."""

    table: str = ""
    has_system: bool = False
    usage_fk_column: str | None = None

    def _select_sql(self) -> str:
        sys_col = "m.is_system," if self.has_system else ""
        if self.usage_fk_column:
            usage_sql = (
                f"(SELECT COUNT(*) FROM employees e WHERE e.{self.usage_fk_column} = m.id) AS usage_count"
            )
        else:
            usage_sql = "0 AS usage_count"
        return f"""
        SELECT m.id, m.name, m.description, {sys_col} m.is_active,
               m.created_by, m.created_at, m.updated_at, {usage_sql}
        FROM {self.table} m
        """

    def list_all(
        self,
        conn: sqlite3.Connection,
        *,
        search: str = "",
        active_only: bool | None = None,
    ) -> list[MasterItem]:
        clauses: list[str] = []
        params: list[Any] = []
        if search:
            like = f"%{search}%"
            clauses.append("(m.name LIKE ? OR m.description LIKE ?)")
            params.extend([like, like])
        if active_only is True:
            clauses.append("m.is_active = 1")
        elif active_only is False:
            clauses.append("m.is_active = 0")
        where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        rows = conn.execute(
            f"{self._select_sql()} {where_sql} ORDER BY m.name COLLATE NOCASE",
            params,
        ).fetchall()
        return [_row_to_master(r, self.has_system) for r in rows]

    def get_by_id(self, conn: sqlite3.Connection, item_id: int) -> MasterItem | None:
        row = conn.execute(
            f"{self._select_sql()} WHERE m.id = ?",
            (item_id,),
        ).fetchone()
        return _row_to_master(row, self.has_system) if row else None

    def get_by_name(self, conn: sqlite3.Connection, name: str) -> MasterItem | None:
        row = conn.execute(
            f"{self._select_sql()} WHERE m.name = ? COLLATE NOCASE",
            (name,),
        ).fetchone()
        return _row_to_master(row, self.has_system) if row else None

    def create(
        self,
        conn: sqlite3.Connection,
        *,
        name: str,
        description: str,
        is_active: bool,
        created_by: int | None,
        now: str,
    ) -> int:
        if self.has_system:
            cur = conn.execute(
                f"""
                INSERT INTO {self.table} (
                    name, description, is_system, is_active, created_by, created_at, updated_at
                ) VALUES (?, ?, 0, ?, ?, ?, ?)
                """,
                (name, description, 1 if is_active else 0, created_by, now, now),
            )
        else:
            cur = conn.execute(
                f"""
                INSERT INTO {self.table} (
                    name, description, is_active, created_by, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (name, description, 1 if is_active else 0, created_by, now, now),
            )
        return int(cur.lastrowid)

    def update(
        self,
        conn: sqlite3.Connection,
        *,
        item_id: int,
        name: str,
        description: str,
        is_active: bool,
        updated_at: str,
    ) -> None:
        conn.execute(
            f"""
            UPDATE {self.table}
            SET name = ?, description = ?, is_active = ?, updated_at = ?
            WHERE id = ?
            """,
            (name, description, 1 if is_active else 0, updated_at, item_id),
        )

    def count(self, conn: sqlite3.Connection, *, active_only: bool = False) -> int:
        sql = f"SELECT COUNT(*) AS cnt FROM {self.table}"
        if active_only:
            sql += " WHERE is_active = 1"
        row = conn.execute(sql).fetchone()
        return int(row["cnt"]) if row else 0


class DepartmentRepository(_BaseMasterRepository):
    table = "departments"
    has_system = False
    usage_fk_column = "department_id"


class CategoryRepository(_BaseMasterRepository):
    table = "employee_categories"
    has_system = True
    usage_fk_column = "category_id"


class PaymentModeRepository(_BaseMasterRepository):
    table = "payment_modes"
    has_system = True
    usage_fk_column = None


_EMPLOYEE_SELECT = """
SELECT
    e.id,
    e.emp_code,
    e.full_name,
    e.gender,
    e.date_of_birth,
    e.date_of_joining,
    e.department_id,
    d.name AS department_name,
    e.designation,
    e.category_id,
    c.name AS category_name,
    e.mobile_number,
    e.address,
    e.is_active,
    e.deactivated_at,
    e.created_by,
    e.created_at,
    e.updated_at
FROM employees e
JOIN departments d ON d.id = e.department_id
JOIN employee_categories c ON c.id = e.category_id
"""


class EmployeeRepository:
    """Data access for employee master records and sequence IDs."""

    def peek_next_emp_code(self, conn: sqlite3.Connection) -> str:
        row = conn.execute(
            "SELECT last_value FROM id_sequences WHERE name = 'employee'"
        ).fetchone()
        next_val = (int(row["last_value"]) if row else 0) + 1
        return f"{EMPLOYEE_ID_PREFIX}{next_val:04d}"

    def allocate_emp_code(self, conn: sqlite3.Connection) -> str:
        conn.execute(
            "INSERT OR IGNORE INTO id_sequences (name, last_value) VALUES ('employee', 0)"
        )
        conn.execute(
            "UPDATE id_sequences SET last_value = last_value + 1 WHERE name = 'employee'"
        )
        row = conn.execute(
            "SELECT last_value FROM id_sequences WHERE name = 'employee'"
        ).fetchone()
        val = int(row["last_value"]) if row else 1
        code = f"{EMPLOYEE_ID_PREFIX}{val:04d}"
        # Safety check in case a restored/imported DB already used this code
        while conn.execute(
            "SELECT 1 FROM employees WHERE emp_code = ? COLLATE NOCASE", (code,)
        ).fetchone():
            conn.execute(
                "UPDATE id_sequences SET last_value = last_value + 1 WHERE name = 'employee'"
            )
            val = int(
                conn.execute(
                    "SELECT last_value FROM id_sequences WHERE name = 'employee'"
                ).fetchone()["last_value"]
            )
            code = f"{EMPLOYEE_ID_PREFIX}{val:04d}"
        return code

    def get_by_id(self, conn: sqlite3.Connection, employee_id: int) -> Employee | None:
        row = conn.execute(f"{_EMPLOYEE_SELECT} WHERE e.id = ?", (employee_id,)).fetchone()
        return _row_to_employee(row) if row else None

    def get_by_code(self, conn: sqlite3.Connection, emp_code: str) -> Employee | None:
        row = conn.execute(
            f"{_EMPLOYEE_SELECT} WHERE e.emp_code = ? COLLATE NOCASE", (emp_code,)
        ).fetchone()
        return _row_to_employee(row) if row else None

    def _build_where(self, flt: EmployeeFilter) -> tuple[str, list[Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if flt.search:
            like = f"%{flt.search}%"
            clauses.append("(e.emp_code LIKE ? OR e.full_name LIKE ?)")
            params.extend([like, like])
        if flt.department_id is not None:
            clauses.append("e.department_id = ?")
            params.append(flt.department_id)
        if flt.category_id is not None:
            clauses.append("e.category_id = ?")
            params.append(flt.category_id)
        if flt.status == "Active":
            clauses.append("e.is_active = 1")
        elif flt.status == "Inactive":
            clauses.append("e.is_active = 0")
        where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        return where_sql, params

    def query(
        self, conn: sqlite3.Connection, flt: EmployeeFilter
    ) -> tuple[list[Employee], int]:
        where_sql, params = self._build_where(flt)
        total_row = conn.execute(
            f"SELECT COUNT(*) AS cnt FROM employees e {where_sql}",
            params,
        ).fetchone()
        total = int(total_row["cnt"]) if total_row else 0
        rows = conn.execute(
            f"""
            {_EMPLOYEE_SELECT}
            {where_sql}
            ORDER BY e.emp_code COLLATE NOCASE ASC
            LIMIT ? OFFSET ?
            """,
            [*params, flt.limit, flt.offset],
        ).fetchall()
        return [_row_to_employee(r) for r in rows], total

    def list_for_report(
        self,
        conn: sqlite3.Connection,
        *,
        department_id: int | None = None,
        category_id: int | None = None,
        is_active: bool | None = None,
        order_by: str = "code",
    ) -> list[Employee]:
        clauses: list[str] = []
        params: list[Any] = []
        if department_id is not None:
            clauses.append("e.department_id = ?")
            params.append(department_id)
        if category_id is not None:
            clauses.append("e.category_id = ?")
            params.append(category_id)
        if is_active is True:
            clauses.append("e.is_active = 1")
        elif is_active is False:
            clauses.append("e.is_active = 0")
        where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        if order_by == "department":
            order_sql = "ORDER BY d.name COLLATE NOCASE ASC, e.emp_code COLLATE NOCASE ASC"
        elif order_by == "category":
            order_sql = "ORDER BY c.name COLLATE NOCASE ASC, e.emp_code COLLATE NOCASE ASC"
        else:
            order_sql = "ORDER BY e.emp_code COLLATE NOCASE ASC"
        rows = conn.execute(
            f"{_EMPLOYEE_SELECT} {where_sql} {order_sql}",
            params,
        ).fetchall()
        return [_row_to_employee(r) for r in rows]

    def create(
        self,
        conn: sqlite3.Connection,
        *,
        emp_code: str,
        full_name: str,
        gender: str,
        date_of_birth: str,
        date_of_joining: str,
        department_id: int,
        designation: str,
        category_id: int,
        mobile_number: str,
        address: str,
        is_active: bool,
        created_by: int | None,
        now: str,
    ) -> int:
        cur = conn.execute(
            """
            INSERT INTO employees (
                emp_code, full_name, gender, date_of_birth, date_of_joining,
                department_id, designation, category_id, mobile_number, address,
                is_active, deactivated_at, created_by, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                emp_code,
                full_name,
                gender,
                date_of_birth,
                date_of_joining,
                department_id,
                designation,
                category_id,
                mobile_number,
                address,
                1 if is_active else 0,
                None if is_active else now,
                created_by,
                now,
                now,
            ),
        )
        return int(cur.lastrowid)

    def update(
        self,
        conn: sqlite3.Connection,
        *,
        employee_id: int,
        full_name: str,
        gender: str,
        date_of_birth: str,
        date_of_joining: str,
        department_id: int,
        designation: str,
        category_id: int,
        mobile_number: str,
        address: str,
        updated_at: str,
    ) -> None:
        conn.execute(
            """
            UPDATE employees
            SET full_name = ?, gender = ?, date_of_birth = ?, date_of_joining = ?,
                department_id = ?, designation = ?, category_id = ?,
                mobile_number = ?, address = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                full_name,
                gender,
                date_of_birth,
                date_of_joining,
                department_id,
                designation,
                category_id,
                mobile_number,
                address,
                updated_at,
                employee_id,
            ),
        )

    def set_active(
        self,
        conn: sqlite3.Connection,
        *,
        employee_id: int,
        is_active: bool,
        now: str,
    ) -> None:
        conn.execute(
            """
            UPDATE employees
            SET is_active = ?,
                deactivated_at = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (1 if is_active else 0, None if is_active else now, now, employee_id),
        )

    def counts(self, conn: sqlite3.Connection) -> tuple[int, int, int]:
        row = conn.execute(
            """
            SELECT
                COUNT(*) AS total,
                SUM(CASE WHEN is_active = 1 THEN 1 ELSE 0 END) AS active,
                SUM(CASE WHEN is_active = 0 THEN 1 ELSE 0 END) AS inactive
            FROM employees
            """
        ).fetchone()
        if not row:
            return 0, 0, 0
        return int(row["total"] or 0), int(row["active"] or 0), int(row["inactive"] or 0)


class EmployeeHistoryRepository:
    """Data access for immutable employee change history."""

    def insert(
        self,
        conn: sqlite3.Connection,
        *,
        employee_id: int,
        event_type: str,
        summary: str,
        changes: dict[str, Any] | None,
        actor_user_id: int | None,
        actor_username: str,
        created_at: str,
    ) -> int:
        cur = conn.execute(
            """
            INSERT INTO employee_history (
                employee_id, event_type, summary, changes_json,
                actor_user_id, actor_username, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                employee_id,
                event_type,
                summary,
                json.dumps(changes or {}, ensure_ascii=False, sort_keys=True),
                actor_user_id,
                actor_username,
                created_at,
            ),
        )
        return int(cur.lastrowid)

    def list_for_employee(
        self, conn: sqlite3.Connection, employee_id: int
    ) -> list[EmployeeHistoryEntry]:
        rows = conn.execute(
            """
            SELECT id, employee_id, event_type, summary, changes_json,
                   actor_user_id, actor_username, created_at
            FROM employee_history
            WHERE employee_id = ?
            ORDER BY id DESC
            """,
            (employee_id,),
        ).fetchall()
        return [_row_to_history(r) for r in rows]
