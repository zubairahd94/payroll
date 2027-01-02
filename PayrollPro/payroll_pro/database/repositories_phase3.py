"""Pure SQLite repositories for Phase 3 salary structures, revisions, advances, and recoveries."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from payroll_pro.models import (
    AdvanceRecovery,
    AdvanceRecoveryAllocation,
    EmployeeAdvance,
    SalaryComponent,
    SalaryRevision,
    SalaryStructure,
    SalaryStructureItem,
    StatutoryRule,
)


def _next_sequence_code(
    conn: sqlite3.Connection,
    seq_name: str,
    prefix: str,
    table: str,
    code_col: str,
) -> str:
    conn.execute(
        "INSERT OR IGNORE INTO id_sequences (name, last_value) VALUES (?, 0)",
        (seq_name,),
    )
    while True:
        conn.execute(
            "UPDATE id_sequences SET last_value = last_value + 1 WHERE name = ?",
            (seq_name,),
        )
        val = int(
            conn.execute(
                "SELECT last_value FROM id_sequences WHERE name = ?", (seq_name,)
            ).fetchone()["last_value"]
        )
        code = f"{prefix}{val:04d}"
        exists = conn.execute(
            f"SELECT 1 FROM {table} WHERE {code_col} = ? COLLATE NOCASE", (code,)
        ).fetchone()
        if not exists:
            return code


def _row_to_component(r: sqlite3.Row) -> SalaryComponent:
    return SalaryComponent(
        id=int(r["id"]),
        code=str(r["code"]),
        name=str(r["name"]),
        component_type=str(r["component_type"]),
        is_statutory=bool(r["is_statutory"]),
        is_system=bool(r["is_system"]),
        is_active=bool(r["is_active"]),
        display_order=int(r["display_order"]),
        created_at=str(r["created_at"]),
        updated_at=str(r["updated_at"]),
    )


def _row_to_rule(r: sqlite3.Row) -> StatutoryRule:
    return StatutoryRule(
        id=int(r["id"]),
        code=str(r["code"]),
        name=str(r["name"]),
        description=str(r["description"] or ""),
        calculation_basis=str(r["calculation_basis"]),
        rate_percent=str(r["rate_percent"]),
        wage_ceiling_paise=int(r["wage_ceiling_paise"]),
        fixed_amount_paise=int(r["fixed_amount_paise"]),
        is_enabled=bool(r["is_enabled"]),
        updated_by=int(r["updated_by"]) if r["updated_by"] is not None else None,
        updated_at=str(r["updated_at"]),
    )


def _parse_items_json(raw: str | None) -> tuple[SalaryStructureItem, ...]:
    if not raw:
        return ()
    try:
        arr = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return ()
    items: list[SalaryStructureItem] = []
    for obj in arr:
        items.append(
            SalaryStructureItem(
                component_id=int(obj["component_id"]),
                component_code=str(obj["component_code"]),
                component_name=str(obj["component_name"]),
                component_type=str(obj["component_type"]),
                is_statutory=bool(obj.get("is_statutory", False)),
                entry_mode=str(obj.get("entry_mode", "MANUAL")),
                amount_paise=int(obj["amount_paise"]),
            )
        )
    return tuple(items)


def serialize_items(items: list[SalaryStructureItem] | tuple[SalaryStructureItem, ...]) -> str:
    return json.dumps(
        [
            {
                "component_id": i.component_id,
                "component_code": i.component_code,
                "component_name": i.component_name,
                "component_type": i.component_type,
                "is_statutory": i.is_statutory,
                "entry_mode": i.entry_mode,
                "amount_paise": i.amount_paise,
            }
            for i in items
        ],
        ensure_ascii=False,
    )


class SalaryComponentRepository:
    def list_all(
        self,
        conn: sqlite3.Connection,
        *,
        component_type: str | None = None,
        active_only: bool | None = None,
    ) -> list[SalaryComponent]:
        clauses: list[str] = []
        params: list[Any] = []
        if component_type:
            clauses.append("component_type = ?")
            params.append(component_type)
        if active_only is True:
            clauses.append("is_active = 1")
        elif active_only is False:
            clauses.append("is_active = 0")
        where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        rows = conn.execute(
            f"""
            SELECT id, code, name, component_type, is_statutory, is_system,
                   is_active, display_order, created_at, updated_at
            FROM salary_components
            {where_sql}
            ORDER BY component_type DESC, display_order ASC, name COLLATE NOCASE ASC
            """,
            params,
        ).fetchall()
        return [_row_to_component(r) for r in rows]

    def get_by_id(self, conn: sqlite3.Connection, comp_id: int) -> SalaryComponent | None:
        row = conn.execute(
            """
            SELECT id, code, name, component_type, is_statutory, is_system,
                   is_active, display_order, created_at, updated_at
            FROM salary_components WHERE id = ?
            """,
            (comp_id,),
        ).fetchone()
        return _row_to_component(row) if row else None

    def get_by_code_or_name(
        self, conn: sqlite3.Connection, code: str, name: str
    ) -> SalaryComponent | None:
        row = conn.execute(
            """
            SELECT id, code, name, component_type, is_statutory, is_system,
                   is_active, display_order, created_at, updated_at
            FROM salary_components
            WHERE code = ? COLLATE NOCASE OR name = ? COLLATE NOCASE
            """,
            (code, name),
        ).fetchone()
        return _row_to_component(row) if row else None

    def create(
        self,
        conn: sqlite3.Connection,
        *,
        code: str,
        name: str,
        component_type: str,
        is_statutory: bool,
        is_active: bool,
        display_order: int,
        now: str,
    ) -> int:
        cur = conn.execute(
            """
            INSERT INTO salary_components (
                code, name, component_type, is_statutory, is_system,
                is_active, display_order, created_at, updated_at
            ) VALUES (?, ?, ?, ?, 0, ?, ?, ?, ?)
            """,
            (
                code,
                name,
                component_type,
                1 if is_statutory else 0,
                1 if is_active else 0,
                display_order,
                now,
                now,
            ),
        )
        return int(cur.lastrowid)

    def update(
        self,
        conn: sqlite3.Connection,
        *,
        comp_id: int,
        name: str,
        is_statutory: bool,
        is_active: bool,
        display_order: int,
        updated_at: str,
    ) -> None:
        conn.execute(
            """
            UPDATE salary_components
            SET name = ?, is_statutory = ?, is_active = ?, display_order = ?, updated_at = ?
            WHERE id = ?
            """,
            (name, 1 if is_statutory else 0, 1 if is_active else 0, display_order, updated_at, comp_id),
        )


class StatutoryRuleRepository:
    def list_all(self, conn: sqlite3.Connection) -> list[StatutoryRule]:
        rows = conn.execute(
            """
            SELECT id, code, name, description, calculation_basis,
                   rate_percent, wage_ceiling_paise, fixed_amount_paise,
                   is_enabled, updated_by, updated_at
            FROM statutory_rules
            ORDER BY id ASC
            """
        ).fetchall()
        return [_row_to_rule(r) for r in rows]

    def get_by_id(self, conn: sqlite3.Connection, rule_id: int) -> StatutoryRule | None:
        row = conn.execute(
            """
            SELECT id, code, name, description, calculation_basis,
                   rate_percent, wage_ceiling_paise, fixed_amount_paise,
                   is_enabled, updated_by, updated_at
            FROM statutory_rules WHERE id = ?
            """,
            (rule_id,),
        ).fetchone()
        return _row_to_rule(row) if row else None

    def update(
        self,
        conn: sqlite3.Connection,
        *,
        rule_id: int,
        calculation_basis: str,
        rate_percent: str,
        wage_ceiling_paise: int,
        fixed_amount_paise: int,
        is_enabled: bool,
        updated_by: int | None,
        updated_at: str,
    ) -> None:
        conn.execute(
            """
            UPDATE statutory_rules
            SET calculation_basis = ?, rate_percent = ?, wage_ceiling_paise = ?,
                fixed_amount_paise = ?, is_enabled = ?, updated_by = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                calculation_basis,
                rate_percent,
                wage_ceiling_paise,
                fixed_amount_paise,
                1 if is_enabled else 0,
                updated_by,
                updated_at,
                rule_id,
            ),
        )


_STRUCTURE_SELECT = """
SELECT
    s.id, s.structure_code, s.employee_id, e.emp_code, e.full_name AS employee_name,
    d.name AS department_name, e.designation,
    s.effective_date, s.gross_paise, s.total_deductions_paise, s.net_paise,
    s.is_current, s.source_type, s.remarks, s.created_by,
    COALESCE(u.username, 'system') AS created_by_name,
    s.created_at, s.updated_at
FROM salary_structures s
JOIN employees e ON e.id = s.employee_id
JOIN departments d ON d.id = e.department_id
LEFT JOIN users u ON u.id = s.created_by
"""


class SalaryStructureRepository:
    def allocate_code(self, conn: sqlite3.Connection, prefix: str) -> str:
        return _next_sequence_code(conn, "salary_structure", prefix, "salary_structures", "structure_code")

    def _load_items(self, conn: sqlite3.Connection, structure_id: int) -> tuple[SalaryStructureItem, ...]:
        rows = conn.execute(
            """
            SELECT si.component_id, si.component_code, si.component_name,
                   si.component_type, si.is_statutory, si.entry_mode, si.amount_paise
            FROM salary_structure_items si
            LEFT JOIN salary_components sc ON sc.id = si.component_id
            WHERE si.structure_id = ?
            ORDER BY si.component_type DESC, COALESCE(sc.display_order, 100) ASC, si.component_name ASC
            """,
            (structure_id,),
        ).fetchall()
        return tuple(
            SalaryStructureItem(
                component_id=int(r["component_id"]),
                component_code=str(r["component_code"]),
                component_name=str(r["component_name"]),
                component_type=str(r["component_type"]),
                is_statutory=bool(r["is_statutory"]),
                entry_mode=str(r["entry_mode"]),
                amount_paise=int(r["amount_paise"]),
            )
            for r in rows
        )

    def _hydrate(self, conn: sqlite3.Connection, row: sqlite3.Row) -> SalaryStructure:
        items = self._load_items(conn, int(row["id"]))
        return SalaryStructure(
            id=int(row["id"]),
            structure_code=str(row["structure_code"]),
            employee_id=int(row["employee_id"]),
            emp_code=str(row["emp_code"]),
            employee_name=str(row["employee_name"]),
            department_name=str(row["department_name"]),
            designation=str(row["designation"]),
            effective_date=str(row["effective_date"]),
            gross_paise=int(row["gross_paise"]),
            total_deductions_paise=int(row["total_deductions_paise"]),
            net_paise=int(row["net_paise"]),
            is_current=bool(row["is_current"]),
            source_type=str(row["source_type"]),
            remarks=str(row["remarks"] or ""),
            created_by=int(row["created_by"]) if row["created_by"] is not None else None,
            created_by_name=str(row["created_by_name"]),
            created_at=str(row["created_at"]),
            updated_at=str(row["updated_at"]),
            items=items,
        )

    def create_version(
        self,
        conn: sqlite3.Connection,
        *,
        structure_code: str,
        employee_id: int,
        effective_date: str,
        gross_paise: int,
        total_deductions_paise: int,
        net_paise: int,
        source_type: str,
        remarks: str,
        created_by: int | None,
        now: str,
        items: list[SalaryStructureItem] | tuple[SalaryStructureItem, ...],
    ) -> int:
        # Mark all prior structures for this employee as historical (never delete/overwrite)
        conn.execute(
            "UPDATE salary_structures SET is_current = 0, updated_at = ? WHERE employee_id = ? AND is_current = 1",
            (now, employee_id),
        )
        cur = conn.execute(
            """
            INSERT INTO salary_structures (
                structure_code, employee_id, effective_date,
                gross_paise, total_deductions_paise, net_paise,
                is_current, source_type, remarks, created_by, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?, ?, ?, ?)
            """,
            (
                structure_code,
                employee_id,
                effective_date,
                gross_paise,
                total_deductions_paise,
                net_paise,
                source_type,
                remarks,
                created_by,
                now,
                now,
            ),
        )
        struct_id = int(cur.lastrowid)
        for item in items:
            conn.execute(
                """
                INSERT INTO salary_structure_items (
                    structure_id, component_id, component_code, component_name,
                    component_type, is_statutory, entry_mode, amount_paise
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    struct_id,
                    item.component_id,
                    item.component_code,
                    item.component_name,
                    item.component_type,
                    1 if item.is_statutory else 0,
                    item.entry_mode,
                    item.amount_paise,
                ),
            )
        return struct_id

    def get_by_id(self, conn: sqlite3.Connection, structure_id: int) -> SalaryStructure | None:
        row = conn.execute(f"{_STRUCTURE_SELECT} WHERE s.id = ?", (structure_id,)).fetchone()
        return self._hydrate(conn, row) if row else None

    def get_current_for_employee(
        self, conn: sqlite3.Connection, employee_id: int
    ) -> SalaryStructure | None:
        row = conn.execute(
            f"{_STRUCTURE_SELECT} WHERE s.employee_id = ? AND s.is_current = 1 ORDER BY s.id DESC LIMIT 1",
            (employee_id,),
        ).fetchone()
        return self._hydrate(conn, row) if row else None

    def list_history_for_employee(
        self, conn: sqlite3.Connection, employee_id: int
    ) -> list[SalaryStructure]:
        rows = conn.execute(
            f"{_STRUCTURE_SELECT} WHERE s.employee_id = ? ORDER BY s.id DESC",
            (employee_id,),
        ).fetchall()
        return [self._hydrate(conn, r) for r in rows]

    def list_current(
        self,
        conn: sqlite3.Connection,
        *,
        search: str = "",
        department_id: int | None = None,
    ) -> list[SalaryStructure]:
        clauses = ["s.is_current = 1"]
        params: list[Any] = []
        if search:
            like = f"%{search}%"
            clauses.append("(e.emp_code LIKE ? OR e.full_name LIKE ? OR s.structure_code LIKE ?)")
            params.extend([like, like, like])
        if department_id is not None:
            clauses.append("e.department_id = ?")
            params.append(department_id)
        where_sql = "WHERE " + " AND ".join(clauses)
        rows = conn.execute(
            f"{_STRUCTURE_SELECT} {where_sql} ORDER BY e.emp_code COLLATE NOCASE ASC",
            params,
        ).fetchall()
        return [self._hydrate(conn, r) for r in rows]

    def count_current(self, conn: sqlite3.Connection) -> int:
        row = conn.execute("SELECT COUNT(*) AS cnt FROM salary_structures WHERE is_current = 1").fetchone()
        return int(row["cnt"]) if row else 0


_REVISION_SELECT = """
SELECT
    r.id, r.revision_code, r.employee_id, e.emp_code, e.full_name AS employee_name,
    d.name AS department_name,
    r.previous_structure_id, r.revised_structure_id, r.effective_date,
    r.previous_gross_paise, r.revised_gross_paise,
    r.increment_amount_paise, r.increment_percent,
    r.previous_net_paise, r.revised_net_paise,
    r.reason, r.status, r.proposed_items_json,
    r.requested_by, COALESCE(req.username, 'system') AS requested_by_name,
    r.approved_by, COALESCE(app.username, '') AS approved_by_name,
    r.approved_at, r.decision_remarks, r.created_at, r.updated_at
FROM salary_revisions r
JOIN employees e ON e.id = r.employee_id
JOIN departments d ON d.id = e.department_id
LEFT JOIN users req ON req.id = r.requested_by
LEFT JOIN users app ON app.id = r.approved_by
"""


def _row_to_revision(r: sqlite3.Row) -> SalaryRevision:
    return SalaryRevision(
        id=int(r["id"]),
        revision_code=str(r["revision_code"]),
        employee_id=int(r["employee_id"]),
        emp_code=str(r["emp_code"]),
        employee_name=str(r["employee_name"]),
        department_name=str(r["department_name"]),
        previous_structure_id=int(r["previous_structure_id"]),
        revised_structure_id=int(r["revised_structure_id"]) if r["revised_structure_id"] is not None else None,
        effective_date=str(r["effective_date"]),
        previous_gross_paise=int(r["previous_gross_paise"]),
        revised_gross_paise=int(r["revised_gross_paise"]),
        increment_amount_paise=int(r["increment_amount_paise"]),
        increment_percent=str(r["increment_percent"]),
        previous_net_paise=int(r["previous_net_paise"]),
        revised_net_paise=int(r["revised_net_paise"]),
        reason=str(r["reason"]),
        status=str(r["status"]),
        proposed_items=_parse_items_json(r["proposed_items_json"]),
        requested_by=int(r["requested_by"]) if r["requested_by"] is not None else None,
        requested_by_name=str(r["requested_by_name"]),
        approved_by=int(r["approved_by"]) if r["approved_by"] is not None else None,
        approved_by_name=str(r["approved_by_name"]),
        approved_at=r["approved_at"],
        decision_remarks=str(r["decision_remarks"] or ""),
        created_at=str(r["created_at"]),
        updated_at=str(r["updated_at"]),
    )


class SalaryRevisionRepository:
    def allocate_code(self, conn: sqlite3.Connection, prefix: str) -> str:
        return _next_sequence_code(conn, "salary_revision", prefix, "salary_revisions", "revision_code")

    def create(
        self,
        conn: sqlite3.Connection,
        *,
        revision_code: str,
        employee_id: int,
        previous_structure_id: int,
        effective_date: str,
        previous_gross_paise: int,
        revised_gross_paise: int,
        increment_amount_paise: int,
        increment_percent: str,
        previous_net_paise: int,
        revised_net_paise: int,
        reason: str,
        proposed_items: list[SalaryStructureItem],
        requested_by: int | None,
        now: str,
    ) -> int:
        cur = conn.execute(
            """
            INSERT INTO salary_revisions (
                revision_code, employee_id, previous_structure_id, revised_structure_id,
                effective_date, previous_gross_paise, revised_gross_paise,
                increment_amount_paise, increment_percent,
                previous_net_paise, revised_net_paise,
                reason, status, proposed_items_json,
                requested_by, approved_by, approved_at, decision_remarks,
                created_at, updated_at
            ) VALUES (?, ?, ?, NULL, ?, ?, ?, ?, ?, ?, ?, ?, 'Pending', ?, ?, NULL, NULL, '', ?, ?)
            """,
            (
                revision_code,
                employee_id,
                previous_structure_id,
                effective_date,
                previous_gross_paise,
                revised_gross_paise,
                increment_amount_paise,
                increment_percent,
                previous_net_paise,
                revised_net_paise,
                reason,
                serialize_items(proposed_items),
                requested_by,
                now,
                now,
            ),
        )
        return int(cur.lastrowid)

    def get_by_id(self, conn: sqlite3.Connection, rev_id: int) -> SalaryRevision | None:
        row = conn.execute(f"{_REVISION_SELECT} WHERE r.id = ?", (rev_id,)).fetchone()
        return _row_to_revision(row) if row else None

    def list_revisions(
        self,
        conn: sqlite3.Connection,
        *,
        employee_id: int | None = None,
        department_id: int | None = None,
        status: str = "",
        search: str = "",
    ) -> list[SalaryRevision]:
        clauses: list[str] = []
        params: list[Any] = []
        if employee_id is not None:
            clauses.append("r.employee_id = ?")
            params.append(employee_id)
        if department_id is not None:
            clauses.append("e.department_id = ?")
            params.append(department_id)
        if status:
            clauses.append("r.status = ?")
            params.append(status)
        if search:
            like = f"%{search}%"
            clauses.append("(e.emp_code LIKE ? OR e.full_name LIKE ? OR r.revision_code LIKE ? OR r.reason LIKE ?)")
            params.extend([like, like, like, like])
        where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        rows = conn.execute(
            f"{_REVISION_SELECT} {where_sql} ORDER BY r.id DESC",
            params,
        ).fetchall()
        return [_row_to_revision(r) for r in rows]

    def set_decision(
        self,
        conn: sqlite3.Connection,
        *,
        rev_id: int,
        status: str,
        revised_structure_id: int | None,
        approved_by: int | None,
        decision_remarks: str,
        now: str,
    ) -> None:
        conn.execute(
            """
            UPDATE salary_revisions
            SET status = ?, revised_structure_id = ?, approved_by = ?,
                approved_at = ?, decision_remarks = ?, updated_at = ?
            WHERE id = ?
            """,
            (status, revised_structure_id, approved_by, now, decision_remarks, now, rev_id),
        )

    def count_pending(self, conn: sqlite3.Connection) -> int:
        row = conn.execute("SELECT COUNT(*) AS cnt FROM salary_revisions WHERE status = 'Pending'").fetchone()
        return int(row["cnt"]) if row else 0


_ADVANCE_SELECT = """
SELECT
    a.id, a.advance_number, a.employee_id, e.emp_code, e.full_name AS employee_name,
    d.name AS department_name, a.advance_date, a.amount_paise, a.recovered_paise,
    a.reason, a.payment_mode_id, pm.name AS payment_mode_name,
    a.reference_number, a.status, a.remarks,
    a.requested_by, COALESCE(req.username, 'system') AS requested_by_name,
    a.approved_by, COALESCE(app.username, '') AS approved_by_name,
    a.approved_at,
    a.paid_by, COALESCE(pay.username, '') AS paid_by_name,
    a.paid_at, a.paid_reference, a.decision_remarks, a.created_at, a.updated_at
FROM employee_advances a
JOIN employees e ON e.id = a.employee_id
JOIN departments d ON d.id = e.department_id
JOIN payment_modes pm ON pm.id = a.payment_mode_id
LEFT JOIN users req ON req.id = a.requested_by
LEFT JOIN users app ON app.id = a.approved_by
LEFT JOIN users pay ON pay.id = a.paid_by
"""


def _row_to_advance(r: sqlite3.Row) -> EmployeeAdvance:
    return EmployeeAdvance(
        id=int(r["id"]),
        advance_number=str(r["advance_number"]),
        employee_id=int(r["employee_id"]),
        emp_code=str(r["emp_code"]),
        employee_name=str(r["employee_name"]),
        department_name=str(r["department_name"]),
        advance_date=str(r["advance_date"]),
        amount_paise=int(r["amount_paise"]),
        recovered_paise=int(r["recovered_paise"]),
        reason=str(r["reason"]),
        payment_mode_id=int(r["payment_mode_id"]),
        payment_mode_name=str(r["payment_mode_name"]),
        reference_number=str(r["reference_number"] or ""),
        status=str(r["status"]),
        remarks=str(r["remarks"] or ""),
        requested_by=int(r["requested_by"]) if r["requested_by"] is not None else None,
        requested_by_name=str(r["requested_by_name"]),
        approved_by=int(r["approved_by"]) if r["approved_by"] is not None else None,
        approved_by_name=str(r["approved_by_name"]),
        approved_at=r["approved_at"],
        paid_by=int(r["paid_by"]) if r["paid_by"] is not None else None,
        paid_by_name=str(r["paid_by_name"]),
        paid_at=r["paid_at"],
        paid_reference=str(r["paid_reference"] or ""),
        decision_remarks=str(r["decision_remarks"] or ""),
        created_at=str(r["created_at"]),
        updated_at=str(r["updated_at"]),
    )


class AdvanceRepository:
    def allocate_code(self, conn: sqlite3.Connection, prefix: str) -> str:
        return _next_sequence_code(conn, "advance", prefix, "employee_advances", "advance_number")

    def create(
        self,
        conn: sqlite3.Connection,
        *,
        advance_number: str,
        employee_id: int,
        advance_date: str,
        amount_paise: int,
        reason: str,
        payment_mode_id: int,
        reference_number: str,
        remarks: str,
        requested_by: int | None,
        now: str,
    ) -> int:
        cur = conn.execute(
            """
            INSERT INTO employee_advances (
                advance_number, employee_id, advance_date, amount_paise, recovered_paise,
                reason, payment_mode_id, reference_number, status, remarks,
                requested_by, approved_by, approved_at, paid_by, paid_at, paid_reference,
                decision_remarks, created_at, updated_at
            ) VALUES (?, ?, ?, ?, 0, ?, ?, ?, 'Pending', ?, ?, NULL, NULL, NULL, NULL, '', '', ?, ?)
            """,
            (
                advance_number,
                employee_id,
                advance_date,
                amount_paise,
                reason,
                payment_mode_id,
                reference_number,
                remarks,
                requested_by,
                now,
                now,
            ),
        )
        return int(cur.lastrowid)

    def get_by_id(self, conn: sqlite3.Connection, adv_id: int) -> EmployeeAdvance | None:
        row = conn.execute(f"{_ADVANCE_SELECT} WHERE a.id = ?", (adv_id,)).fetchone()
        return _row_to_advance(row) if row else None

    def find_by_reference(self, conn: sqlite3.Connection, reference: str) -> EmployeeAdvance | None:
        if not reference:
            return None
        row = conn.execute(
            f"{_ADVANCE_SELECT} WHERE a.reference_number = ? COLLATE NOCASE OR a.paid_reference = ? COLLATE NOCASE",
            (reference, reference),
        ).fetchone()
        return _row_to_advance(row) if row else None

    def list_advances(
        self,
        conn: sqlite3.Connection,
        *,
        employee_id: int | None = None,
        department_id: int | None = None,
        status: str = "",
        statuses: tuple[str, ...] | None = None,
        search: str = "",
    ) -> list[EmployeeAdvance]:
        clauses: list[str] = []
        params: list[Any] = []
        if employee_id is not None:
            clauses.append("a.employee_id = ?")
            params.append(employee_id)
        if department_id is not None:
            clauses.append("e.department_id = ?")
            params.append(department_id)
        if status:
            clauses.append("a.status = ?")
            params.append(status)
        if statuses:
            placeholders = ",".join("?" for _ in statuses)
            clauses.append(f"a.status IN ({placeholders})")
            params.extend(statuses)
        if search:
            like = f"%{search}%"
            clauses.append(
                "(a.advance_number LIKE ? OR e.emp_code LIKE ? OR e.full_name LIKE ? OR a.reason LIKE ?)"
            )
            params.extend([like, like, like, like])
        where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        rows = conn.execute(
            f"{_ADVANCE_SELECT} {where_sql} ORDER BY a.id DESC",
            params,
        ).fetchall()
        return [_row_to_advance(r) for r in rows]

    def list_recoverable_for_employee(
        self, conn: sqlite3.Connection, employee_id: int
    ) -> list[EmployeeAdvance]:
        rows = conn.execute(
            f"""
            {_ADVANCE_SELECT}
            WHERE a.employee_id = ?
              AND a.status IN ('Paid', 'Partially Recovered')
              AND a.recovered_paise < a.amount_paise
            ORDER BY a.advance_date ASC, a.id ASC
            """,
            (employee_id,),
        ).fetchall()
        return [_row_to_advance(r) for r in rows]

    def set_approval(
        self,
        conn: sqlite3.Connection,
        *,
        adv_id: int,
        status: str,
        approved_by: int | None,
        decision_remarks: str,
        now: str,
    ) -> None:
        conn.execute(
            """
            UPDATE employee_advances
            SET status = ?, approved_by = ?, approved_at = ?, decision_remarks = ?, updated_at = ?
            WHERE id = ?
            """,
            (status, approved_by, now, decision_remarks, now, adv_id),
        )

    def mark_paid(
        self,
        conn: sqlite3.Connection,
        *,
        adv_id: int,
        paid_by: int | None,
        paid_reference: str,
        now: str,
    ) -> None:
        conn.execute(
            """
            UPDATE employee_advances
            SET status = 'Paid', paid_by = ?, paid_at = ?, paid_reference = ?, updated_at = ?
            WHERE id = ?
            """,
            (paid_by, now, paid_reference, now, adv_id),
        )

    def apply_recovery(
        self,
        conn: sqlite3.Connection,
        *,
        adv_id: int,
        new_recovered_paise: int,
        new_status: str,
        now: str,
    ) -> None:
        conn.execute(
            """
            UPDATE employee_advances
            SET recovered_paise = ?, status = ?, updated_at = ?
            WHERE id = ?
            """,
            (new_recovered_paise, new_status, now, adv_id),
        )

    def employee_totals(self, conn: sqlite3.Connection, employee_id: int) -> tuple[int, int, int]:
        row = conn.execute(
            """
            SELECT
                COALESCE(SUM(amount_paise), 0) AS total_paid,
                COALESCE(SUM(recovered_paise), 0) AS total_recovered
            FROM employee_advances
            WHERE employee_id = ?
              AND status IN ('Paid', 'Partially Recovered', 'Fully Recovered')
            """,
            (employee_id,),
        ).fetchone()
        total_paid = int(row["total_paid"] or 0) if row else 0
        total_rec = int(row["total_recovered"] or 0) if row else 0
        return total_paid, total_rec, max(0, total_paid - total_rec)

    def global_summary(self, conn: sqlite3.Connection) -> tuple[int, int]:
        pending_row = conn.execute(
            "SELECT COUNT(*) AS cnt FROM employee_advances WHERE status = 'Pending'"
        ).fetchone()
        out_row = conn.execute(
            """
            SELECT COALESCE(SUM(amount_paise - recovered_paise), 0) AS bal
            FROM employee_advances
            WHERE status IN ('Paid', 'Partially Recovered')
            """
        ).fetchone()
        return int(pending_row["cnt"] or 0), int(out_row["bal"] or 0)


_RECOVERY_SELECT = """
SELECT
    rc.id, rc.recovery_number, rc.employee_id, e.emp_code, e.full_name AS employee_name,
    d.name AS department_name, rc.recovery_date, rc.amount_paise,
    rc.recovery_reference, rc.remarks,
    rc.recorded_by, COALESCE(u.username, 'system') AS recorded_by_name,
    rc.created_at
FROM advance_recoveries rc
JOIN employees e ON e.id = rc.employee_id
JOIN departments d ON d.id = e.department_id
LEFT JOIN users u ON u.id = rc.recorded_by
"""


class AdvanceRecoveryRepository:
    def allocate_code(self, conn: sqlite3.Connection, prefix: str) -> str:
        return _next_sequence_code(conn, "recovery", prefix, "advance_recoveries", "recovery_number")

    def _load_allocations(
        self, conn: sqlite3.Connection, recovery_id: int
    ) -> tuple[AdvanceRecoveryAllocation, ...]:
        rows = conn.execute(
            """
            SELECT al.recovery_id, al.advance_id, a.advance_number, al.amount_paise
            FROM advance_recovery_allocations al
            JOIN employee_advances a ON a.id = al.advance_id
            WHERE al.recovery_id = ?
            ORDER BY a.id ASC
            """,
            (recovery_id,),
        ).fetchall()
        return tuple(
            AdvanceRecoveryAllocation(
                recovery_id=int(r["recovery_id"]),
                advance_id=int(r["advance_id"]),
                advance_number=str(r["advance_number"]),
                amount_paise=int(r["amount_paise"]),
            )
            for r in rows
        )

    def _hydrate(self, conn: sqlite3.Connection, r: sqlite3.Row) -> AdvanceRecovery:
        return AdvanceRecovery(
            id=int(r["id"]),
            recovery_number=str(r["recovery_number"]),
            employee_id=int(r["employee_id"]),
            emp_code=str(r["emp_code"]),
            employee_name=str(r["employee_name"]),
            department_name=str(r["department_name"]),
            recovery_date=str(r["recovery_date"]),
            amount_paise=int(r["amount_paise"]),
            recovery_reference=str(r["recovery_reference"] or ""),
            remarks=str(r["remarks"] or ""),
            recorded_by=int(r["recorded_by"]) if r["recorded_by"] is not None else None,
            recorded_by_name=str(r["recorded_by_name"]),
            created_at=str(r["created_at"]),
            allocations=self._load_allocations(conn, int(r["id"])),
        )

    def exists_duplicate(
        self,
        conn: sqlite3.Connection,
        *,
        employee_id: int,
        recovery_date: str,
        amount_paise: int,
        recovery_reference: str,
        remarks: str,
    ) -> bool:
        if recovery_reference:
            row = conn.execute(
                "SELECT 1 FROM advance_recoveries WHERE recovery_reference = ? COLLATE NOCASE",
                (recovery_reference,),
            ).fetchone()
            return row is not None
        row = conn.execute(
            """
            SELECT 1 FROM advance_recoveries
            WHERE employee_id = ? AND recovery_date = ? AND amount_paise = ? AND remarks = ?
            """,
            (employee_id, recovery_date, amount_paise, remarks),
        ).fetchone()
        return row is not None

    def create(
        self,
        conn: sqlite3.Connection,
        *,
        recovery_number: str,
        employee_id: int,
        recovery_date: str,
        amount_paise: int,
        recovery_reference: str,
        remarks: str,
        recorded_by: int | None,
        now: str,
        allocations: list[tuple[int, int]],  # (advance_id, amount_paise)
    ) -> int:
        cur = conn.execute(
            """
            INSERT INTO advance_recoveries (
                recovery_number, employee_id, recovery_date, amount_paise,
                recovery_reference, remarks, recorded_by, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                recovery_number,
                employee_id,
                recovery_date,
                amount_paise,
                recovery_reference,
                remarks,
                recorded_by,
                now,
            ),
        )
        rec_id = int(cur.lastrowid)
        for adv_id, amt in allocations:
            conn.execute(
                """
                INSERT INTO advance_recovery_allocations (recovery_id, advance_id, amount_paise)
                VALUES (?, ?, ?)
                """,
                (rec_id, adv_id, amt),
            )
        return rec_id

    def get_by_id(self, conn: sqlite3.Connection, rec_id: int) -> AdvanceRecovery | None:
        row = conn.execute(f"{_RECOVERY_SELECT} WHERE rc.id = ?", (rec_id,)).fetchone()
        return self._hydrate(conn, row) if row else None

    def list_recoveries(
        self,
        conn: sqlite3.Connection,
        *,
        employee_id: int | None = None,
        department_id: int | None = None,
        search: str = "",
    ) -> list[AdvanceRecovery]:
        clauses: list[str] = []
        params: list[Any] = []
        if employee_id is not None:
            clauses.append("rc.employee_id = ?")
            params.append(employee_id)
        if department_id is not None:
            clauses.append("e.department_id = ?")
            params.append(department_id)
        if search:
            like = f"%{search}%"
            clauses.append(
                "(rc.recovery_number LIKE ? OR e.emp_code LIKE ? OR e.full_name LIKE ? OR rc.recovery_reference LIKE ?)"
            )
            params.extend([like, like, like, like])
        where_sql = ("WHERE " + " AND ".join(clauses)) if clauses else ""
        rows = conn.execute(
            f"{_RECOVERY_SELECT} {where_sql} ORDER BY rc.id DESC",
            params,
        ).fetchall()
        return [self._hydrate(conn, r) for r in rows]
