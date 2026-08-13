from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class VaultPaths:
    root: Path

    @property
    def raw(self) -> Path:
        return self.root / "raw"

    @property
    def ledger(self) -> Path:
        return self.raw / "ledger.jsonl"

    @property
    def annotations(self) -> Path:
        return self.root / "annotations" / "events.jsonl"

    @property
    def database(self) -> Path:
        return self.root / "index" / "agentvault.sqlite3"

    def ensure(self) -> None:
        (self.raw / "codex" / "chunks").mkdir(parents=True, exist_ok=True)
        self.annotations.parent.mkdir(parents=True, exist_ok=True)
        self.database.parent.mkdir(parents=True, exist_ok=True)


def default_vault() -> Path:
    return Path.home() / ".agentvault"

