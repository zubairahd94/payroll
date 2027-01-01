"""Tests for SQLite online backup, validation, and safe restore."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from payroll_pro.exceptions import BackupRestoreError
from payroll_pro.security.permissions import RoleCode
from payroll_pro.services.container import AppContext
from tests.conftest import USER_PWD


def test_backup_and_restore_round_trip(ctx: AppContext, admin_session, role_ids) -> None:
    # Create a backup before adding user 'temp_user'
    backup = ctx.backups.create_backup(admin_session, notes="Before adding temp_user")
    assert Path(backup.file_path).exists()
    assert backup.integrity_status == "ok"
    assert len(backup.sha256) == 64

    # Add a user AFTER backup
    ctx.users.create_user(
        admin_session,
        username="temp_user",
        full_name="Temporary User",
        password=USER_PWD,
        confirm_password=USER_PWD,
        role_id=role_ids[RoleCode.VIEWER],
    )
    usernames_before = {u.username for u in ctx.users.list_users(admin_session)}
    assert "temp_user" in usernames_before

    # Restore from earlier backup; expect automatic pre-restore safety backup
    safety = ctx.backups.restore_backup(admin_session, backup.file_path)
    assert Path(safety.file_path).exists()
    assert "pre_restore" in safety.file_name

    # Verify restored DB no longer contains temp_user
    usernames_after = {u.username for u in ctx.users.list_users(admin_session)}
    assert "temp_user" not in usernames_after
    assert "admin" in usernames_after


def test_restore_rejects_invalid_and_non_payroll_files(ctx: AppContext, admin_session, tmp_path: Path) -> None:
    # 1. Corrupt non-SQLite file
    junk = tmp_path / "junk.db"
    junk.write_text("not a sqlite database", encoding="utf-8")
    with pytest.raises(BackupRestoreError, match="not a valid SQLite"):
        ctx.backups.restore_backup(admin_session, junk)

    # 2. Valid SQLite DB missing Payroll Pro tables
    foreign = tmp_path / "foreign.db"
    conn = sqlite3.connect(str(foreign))
    conn.execute("CREATE TABLE unrelated (id INTEGER PRIMARY KEY)")
    conn.commit()
    conn.close()
    with pytest.raises(BackupRestoreError, match="not a compatible Payroll Pro"):
        ctx.backups.restore_backup(admin_session, foreign)

    # Active DB remains healthy and intact
    ok, msg = ctx.db.check_integrity()
    assert ok is True and msg == "ok"
    assert len(ctx.users.list_users(admin_session)) == 1
