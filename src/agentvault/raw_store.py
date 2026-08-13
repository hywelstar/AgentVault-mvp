from __future__ import annotations

import hashlib
import json
import os
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

from .paths import VaultPaths


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@dataclass(frozen=True, slots=True)
class ImportResult:
    source_path: str
    generation: int
    start_offset: int
    end_offset: int
    bytes_added: int
    import_id: str | None


class RawStore:
    """Append-only byte preservation for agent session sources.

    The ledger is canonical metadata. Chunk files are created exclusively and are never
    reopened for writing. SQLite is intentionally not consulted for import checkpoints.
    """

    def __init__(self, paths: VaultPaths):
        self.paths = paths
        self.paths.ensure()

    def ledger_events(self) -> list[dict]:
        if not self.paths.ledger.exists():
            return []
        events: list[dict] = []
        with self.paths.ledger.open("r", encoding="utf-8") as fh:
            for line_no, line in enumerate(fh, start=1):
                if not line.strip():
                    continue
                try:
                    event = json.loads(line)
                except json.JSONDecodeError as exc:
                    raise ValueError(f"malformed raw ledger line {line_no}: {exc.msg}") from exc
                if not isinstance(event, dict):
                    raise ValueError(f"malformed raw ledger line {line_no}: expected object")
                events.append(event)
        return events

    def import_file(self, source: Path, agent: str = "codex") -> ImportResult:
        source = source.expanduser().resolve()
        data = source.read_bytes()
        key = str(source)
        previous = [
            event for event in self.ledger_events()
            if event["source_path"] == key and event["agent"] == agent
        ]
        generation = 0
        start = 0
        if previous:
            last = previous[-1]
            generation = int(last["generation"])
            previous_end = int(last["end_offset"])
            same_prefix = (
                len(data) >= previous_end
                and _sha256(data[:previous_end]) == last["prefix_sha256"]
            )
            if same_prefix:
                start = previous_end
            else:
                generation += 1

        if start == len(data):
            return ImportResult(key, generation, start, len(data), 0, None)

        tail = data[start:]
        import_id = uuid.uuid4().hex
        rel = Path(agent) / "chunks" / f"{import_id}.raw"
        chunk_path = self.paths.raw / rel
        chunk_path.parent.mkdir(parents=True, exist_ok=True)
        # Exclusive creation enforces the no-overwrite invariant at the filesystem edge.
        with chunk_path.open("xb") as fh:
            fh.write(tail)
            fh.flush()
            os.fsync(fh.fileno())

        event = {
            "import_id": import_id,
            "agent": agent,
            "source_path": key,
            "generation": generation,
            "start_offset": start,
            "end_offset": len(data),
            "chunk_path": rel.as_posix(),
            "chunk_sha256": _sha256(tail),
            "prefix_sha256": _sha256(data),
            "imported_at": _utc_now(),
        }
        with self.paths.ledger.open("a", encoding="utf-8") as ledger:
            ledger.write(json.dumps(event, ensure_ascii=False, separators=(",", ":")) + "\n")
            ledger.flush()
            os.fsync(ledger.fileno())
        return ImportResult(key, generation, start, len(data), len(tail), import_id)

    def latest_streams(self, agent: str | None = None) -> Iterable[tuple[str, str, bytes]]:
        events = self.ledger_events()
        latest_generation: dict[tuple[str, str], int] = {}
        for event in events:
            key = (event["agent"], event["source_path"])
            latest_generation[key] = max(latest_generation.get(key, -1), int(event["generation"]))

        grouped: dict[tuple[str, str, int], list[dict]] = {}
        for event in events:
            if agent is not None and event["agent"] != agent:
                continue
            key2 = (event["agent"], event["source_path"])
            if int(event["generation"]) != latest_generation[key2]:
                continue
            key = (event["agent"], event["source_path"], int(event["generation"]))
            grouped.setdefault(key, []).append(event)

        for (event_agent, source, _generation), chunks in grouped.items():
            chunks.sort(key=lambda e: int(e["start_offset"]))
            content = bytearray()
            expected = 0
            for event in chunks:
                if int(event["start_offset"]) != expected:
                    raise ValueError(f"raw chunk gap for {source} at {expected}")
                chunk_path = self.paths.raw / event["chunk_path"]
                if not chunk_path.is_file():
                    raise ValueError(f"raw chunk missing: {event['chunk_path']}")
                chunk = chunk_path.read_bytes()
                if _sha256(chunk) != event["chunk_sha256"]:
                    raise ValueError(f"raw chunk checksum mismatch: {event['chunk_path']}")
                content.extend(chunk)
                expected = int(event["end_offset"])
            if _sha256(bytes(content)) != chunks[-1]["prefix_sha256"]:
                raise ValueError(f"raw stream checksum mismatch: {source}")
            yield event_agent, source, bytes(content)
