from __future__ import annotations

import json
import os
import uuid
from datetime import datetime, timezone

from .paths import VaultPaths


def append_annotation(paths: VaultPaths, event_type: str, payload: dict) -> str:
    paths.ensure()
    event_id = uuid.uuid4().hex
    event = {
        "event_id": event_id,
        "type": event_type,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "payload": payload,
    }
    with paths.annotations.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(event, ensure_ascii=False, separators=(",", ":")) + "\n")
        fh.flush()
        os.fsync(fh.fileno())
    return event_id


def read_annotations(paths: VaultPaths) -> list[dict]:
    if not paths.annotations.exists():
        return []
    with paths.annotations.open("r", encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]

