from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from .annotations import read_annotations
from .parsers.codex import parse_codex_bytes
from .paths import VaultPaths
from .raw_store import RawStore


SCHEMA = """
PRAGMA foreign_keys=ON;
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE sessions (
    id TEXT PRIMARY KEY,
    agent TEXT NOT NULL,
    source_key TEXT NOT NULL,
    started_at TEXT,
    cwd TEXT,
    cli_version TEXT,
    metadata_json TEXT NOT NULL DEFAULT '{}'
);
CREATE TABLE messages (
    id INTEGER PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    seq INTEGER NOT NULL,
    role TEXT NOT NULL,
    kind TEXT NOT NULL,
    timestamp TEXT,
    text TEXT NOT NULL,
    raw_type TEXT,
    UNIQUE(session_id, seq)
);
CREATE TABLE engineering_cases (
    id TEXT PRIMARY KEY,
    session_id TEXT REFERENCES sessions(id) ON DELETE SET NULL,
    title TEXT NOT NULL,
    problem TEXT NOT NULL,
    evidence_json TEXT NOT NULL DEFAULT '[]',
    failed_attempts_json TEXT NOT NULL DEFAULT '[]',
    root_cause TEXT NOT NULL DEFAULT '',
    solution TEXT NOT NULL DEFAULT '',
    verification_json TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL DEFAULT 'active',
    valid_from_commit TEXT,
    valid_to_commit TEXT,
    superseded_by TEXT,
    created_at TEXT NOT NULL,
    source_event_id TEXT NOT NULL
);
CREATE TABLE git_links (
    id INTEGER PRIMARY KEY,
    case_id TEXT REFERENCES engineering_cases(id) ON DELETE CASCADE,
    session_id TEXT REFERENCES sessions(id) ON DELETE CASCADE,
    repo_path TEXT NOT NULL,
    commit_sha TEXT NOT NULL,
    diff_summary TEXT NOT NULL DEFAULT '',
    reason TEXT NOT NULL,
    created_at TEXT NOT NULL,
    source_event_id TEXT NOT NULL
);
"""

FTS_SCHEMA = """
CREATE VIRTUAL TABLE search_fts USING fts5(
    entity_type UNINDEXED,
    entity_id UNINDEXED,
    title,
    body,
    tokenize='unicode61'
);
"""


def connect(paths: VaultPaths) -> sqlite3.Connection:
    paths.ensure()
    db = sqlite3.connect(paths.database)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    return db


def _case_payload(event: dict) -> tuple[str, dict]:
    return event["event_id"], event.get("payload") or {}


def rebuild(paths: VaultPaths) -> dict[str, int]:
    paths.ensure()
    tmp = paths.database.with_suffix(".sqlite3.rebuild")
    if tmp.exists():
        tmp.unlink()
    db = sqlite3.connect(tmp)
    success = False
    try:
        db.row_factory = sqlite3.Row
        db.executescript(SCHEMA)
        fts_enabled = True
        try:
            db.executescript(FTS_SCHEMA)
        except sqlite3.OperationalError:
            fts_enabled = False
        db.execute("INSERT INTO meta(key,value) VALUES('schema_version','1')")
        db.execute("INSERT INTO meta(key,value) VALUES('fts5',?)", ("1" if fts_enabled else "0",))

        session_count = message_count = case_count = 0
        for agent, source, data in RawStore(paths).latest_streams():
            if agent != "codex":
                continue
            session = parse_codex_bytes(data, source)
            db.execute(
                """INSERT OR REPLACE INTO sessions
                (id,agent,source_key,started_at,cwd,cli_version,metadata_json)
                VALUES(?,?,?,?,?,?,?)""",
                (session.id, session.agent, session.source_key, session.started_at, session.cwd,
                 session.cli_version, json.dumps(session.metadata, ensure_ascii=False)),
            )
            session_count += 1
            for message in session.messages:
                db.execute(
                    """INSERT OR REPLACE INTO messages
                    (session_id,seq,role,kind,timestamp,text,raw_type) VALUES(?,?,?,?,?,?,?)""",
                    (session.id, message.seq, message.role, message.kind, message.timestamp,
                     message.text, message.raw_type),
                )
                message_count += 1
                if fts_enabled:
                    db.execute(
                        "INSERT INTO search_fts(entity_type,entity_id,title,body) VALUES('message',?,?,?)",
                        (f"{session.id}:{message.seq}", session.id, message.text),
                    )

        # Annotation log is replayed deterministically; later case_update events can be added
        # without ever editing the earlier assertion.
        pending_git: list[tuple[dict, dict]] = []
        for event in read_annotations(paths):
            payload = event.get("payload") or {}
            if event.get("type") == "case_created":
                case_id = payload["id"]
                db.execute(
                    """INSERT OR REPLACE INTO engineering_cases
                    (id,session_id,title,problem,evidence_json,failed_attempts_json,root_cause,
                     solution,verification_json,status,valid_from_commit,valid_to_commit,
                     superseded_by,created_at,source_event_id)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (case_id, payload.get("session_id"), payload["title"], payload["problem"],
                     json.dumps(payload.get("evidence", []), ensure_ascii=False),
                     json.dumps(payload.get("failed_attempts", []), ensure_ascii=False),
                     payload.get("root_cause", ""), payload.get("solution", ""),
                     json.dumps(payload.get("verification", []), ensure_ascii=False),
                     payload.get("status", "active"), payload.get("valid_from_commit"),
                     payload.get("valid_to_commit"), payload.get("superseded_by"),
                     event["timestamp"], event["event_id"]),
                )
                case_count += 1
                if fts_enabled:
                    failure_text = "\n".join(payload.get("failed_attempts", []))
                    evidence_text = "\n".join(payload.get("evidence", []))
                    verify_text = "\n".join(payload.get("verification", []))
                    body = "\n".join(filter(None, [payload["problem"], evidence_text, failure_text,
                                                    payload.get("root_cause", ""),
                                                    payload.get("solution", ""), verify_text]))
                    db.execute(
                        "INSERT INTO search_fts(entity_type,entity_id,title,body) VALUES('case',?,?,?)",
                        (case_id, payload["title"], body),
                    )
            elif event.get("type") == "git_link_created":
                pending_git.append((event, payload))
            elif event.get("type") == "case_status_changed":
                case_id = payload["id"]
                updates: list[str] = []
                values: list[str | None] = []
                for field in ("status", "valid_to_commit", "superseded_by"):
                    if field in payload:
                        updates.append(f"{field}=?")
                        values.append(payload[field])
                if updates:
                    values.append(case_id)
                    db.execute(
                        f"UPDATE engineering_cases SET {', '.join(updates)} WHERE id=?",
                        values,
                    )

        for event, payload in pending_git:
            db.execute(
                """INSERT INTO git_links
                (case_id,session_id,repo_path,commit_sha,diff_summary,reason,created_at,source_event_id)
                VALUES(?,?,?,?,?,?,?,?)""",
                (payload.get("case_id"), payload.get("session_id"), payload["repo_path"],
                 payload["commit_sha"], payload.get("diff_summary", ""), payload["reason"],
                 event["timestamp"], event["event_id"]),
            )

        db.commit()
        success = True
    finally:
        db.close()
        if not success and tmp.exists():
            tmp.unlink()

    tmp.replace(paths.database)
    return {"sessions": session_count, "messages": message_count, "cases": case_count}


def ensure_index(paths: VaultPaths) -> None:
    if not paths.database.exists():
        rebuild(paths)
