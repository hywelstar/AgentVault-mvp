from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from agentvault.models import Message, Session


def _text_content(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict):
                for key in ("text", "input_text", "output_text"):
                    if isinstance(item.get(key), str):
                        parts.append(item[key])
                        break
        return "\n".join(part for part in parts if part)
    if content is None:
        return ""
    return json.dumps(content, ensure_ascii=False, sort_keys=True)


def parse_codex_bytes(data: bytes, source_key: str) -> Session:
    records: list[dict] = []
    for raw_line in data.splitlines():
        if not raw_line.strip():
            continue
        try:
            value = json.loads(raw_line)
        except (UnicodeDecodeError, json.JSONDecodeError):
            continue
        if isinstance(value, dict):
            records.append(value)

    fallback_id = hashlib.sha256(source_key.encode()).hexdigest()[:24]
    session = Session(id=fallback_id, agent="codex", source_key=source_key)
    has_response_messages = False
    for record in records:
        if record.get("type") != "session_meta":
            continue
        payload = record.get("payload") or {}
        session.id = str(payload.get("id") or session.id)
        session.started_at = payload.get("timestamp") or record.get("timestamp")
        session.cwd = payload.get("cwd")
        session.cli_version = payload.get("cli_version")
        session.metadata = {
            key: payload[key] for key in ("originator", "source", "model_provider")
            if key in payload
        }

    seq = 0
    for record in records:
        timestamp = record.get("timestamp")
        record_type = record.get("type")
        payload = record.get("payload") or {}
        if record_type != "response_item" or not isinstance(payload, dict):
            continue
        kind = payload.get("type")
        if kind == "message":
            role = str(payload.get("role") or "unknown")
            text = _text_content(payload.get("content"))
            if text:
                session.messages.append(Message(seq, role, "message", text, timestamp, kind))
                seq += 1
                has_response_messages = True
        elif kind in {"function_call", "custom_tool_call"}:
            name = payload.get("name") or "tool"
            args = payload.get("arguments") or payload.get("input") or ""
            text = f"{name}: {_text_content(args)}"
            session.messages.append(Message(seq, "tool", "tool_call", text, timestamp, kind))
            seq += 1
        elif kind in {"function_call_output", "custom_tool_call_output"}:
            text = _text_content(payload.get("output") or payload.get("content"))
            if text:
                session.messages.append(Message(seq, "tool", "tool_output", text, timestamp, kind))
                seq += 1

    # Older/variant Codex streams may expose only event_msg user/agent messages.
    if not has_response_messages:
        for record in records:
            if record.get("type") != "event_msg":
                continue
            payload = record.get("payload") or {}
            kind = payload.get("type")
            if kind not in {"user_message", "agent_message"}:
                continue
            role = "user" if kind == "user_message" else "assistant"
            text = _text_content(payload.get("message") or payload.get("text"))
            if text:
                session.messages.append(
                    Message(seq, role, "message", text, record.get("timestamp"), kind)
                )
                seq += 1
    return session


def discover_codex_sessions(path: Path) -> list[Path]:
    path = path.expanduser()
    if path.is_file():
        return [path]
    if not path.exists():
        return []
    return sorted(p for p in path.rglob("*.jsonl") if p.is_file())

