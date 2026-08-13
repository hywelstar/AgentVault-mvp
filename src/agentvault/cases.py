from __future__ import annotations

import json
import uuid

from .annotations import append_annotation
from .index import connect, ensure_index, rebuild
from .paths import VaultPaths


def create_case(
    paths: VaultPaths,
    *,
    session_id: str | None,
    title: str,
    problem: str,
    evidence: list[str] | None = None,
    failed_attempts: list[str] | None = None,
    root_cause: str = "",
    solution: str = "",
    verification: list[str] | None = None,
    valid_from_commit: str | None = None,
) -> str:
    if session_id is not None:
        ensure_index(paths)
        db = connect(paths)
        exists = db.execute("SELECT 1 FROM sessions WHERE id=?", (session_id,)).fetchone()
        db.close()
        if exists is None:
            raise ValueError(f"unknown session id: {session_id}")
    case_id = uuid.uuid4().hex[:16]
    append_annotation(paths, "case_created", {
        "id": case_id,
        "session_id": session_id,
        "title": title,
        "problem": problem,
        "evidence": evidence or [],
        "failed_attempts": failed_attempts or [],
        "root_cause": root_cause,
        "solution": solution,
        "verification": verification or [],
        "status": "active",
        "valid_from_commit": valid_from_commit,
        "valid_to_commit": None,
        "superseded_by": None,
    })
    rebuild(paths)
    return case_id


def _case_exists(paths: VaultPaths, case_id: str) -> bool:
    ensure_index(paths)
    db = connect(paths)
    try:
        return db.execute("SELECT 1 FROM engineering_cases WHERE id=?", (case_id,)).fetchone() is not None
    finally:
        db.close()


def get_case(paths: VaultPaths, case_id: str, include_inactive: bool = True) -> dict:
    for case in list_cases(paths, include_inactive):
        if case["id"] == case_id:
            return case
    raise ValueError(f"unknown case id: {case_id}")


def archive_case(paths: VaultPaths, case_id: str) -> str:
    if not _case_exists(paths, case_id):
        raise ValueError(f"unknown case id: {case_id}")
    event_id = append_annotation(paths, "case_status_changed", {
        "id": case_id,
        "status": "archived",
    })
    rebuild(paths)
    return event_id


def supersede_case(
    paths: VaultPaths,
    case_id: str,
    *,
    superseded_by: str,
    valid_to_commit: str | None = None,
) -> str:
    if case_id == superseded_by:
        raise ValueError("a case cannot supersede itself")
    if not _case_exists(paths, case_id):
        raise ValueError(f"unknown case id: {case_id}")
    if not _case_exists(paths, superseded_by):
        raise ValueError(f"unknown superseding case id: {superseded_by}")
    event_id = append_annotation(paths, "case_status_changed", {
        "id": case_id,
        "status": "superseded",
        "superseded_by": superseded_by,
        "valid_to_commit": valid_to_commit,
    })
    rebuild(paths)
    return event_id


def list_cases(paths: VaultPaths, include_inactive: bool = False) -> list[dict]:
    ensure_index(paths)
    db = connect(paths)
    sql = "SELECT * FROM engineering_cases"
    params: tuple[str, ...] = ()
    if not include_inactive:
        sql += " WHERE status='active'"
    sql += " ORDER BY created_at DESC"
    rows = [dict(row) for row in db.execute(sql, params)]
    db.close()
    for row in rows:
        row["evidence"] = json.loads(row.pop("evidence_json"))
        row["failed_attempts"] = json.loads(row.pop("failed_attempts_json"))
        row["verification"] = json.loads(row.pop("verification_json"))
    return rows
