from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(slots=True)
class Message:
    seq: int
    role: str
    kind: str
    text: str
    timestamp: str | None = None
    raw_type: str | None = None


@dataclass(slots=True)
class Session:
    id: str
    agent: str
    source_key: str
    started_at: str | None = None
    cwd: str | None = None
    cli_version: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    messages: list[Message] = field(default_factory=list)

