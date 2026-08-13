# AgentVault

> Never solve the same bug twice.

[Simplified Chinese](README.zh-CN.md) | English

AgentVault is a local-first engineering memory for AI coding sessions. It preserves the
original session stream append-only, then builds disposable indexes and engineering
memory on top of it.

The v0.1 target is intentionally narrow: Linux + Codex CLI + SQLite. The important
product boundary is not "chat backup". It is recovering **how an engineering problem
was actually solved**, including failed attempts, evidence, root cause, verification,
and the Git change that made the fix real.

## v0.1 flow

```text
Codex session JSONL
        |
        v
immutable raw chunks + import ledger   <- source of truth
        |
        v
parser -> SQLite/FTS index              <- disposable, rebuildable
        |
        +-> Engineering Cases / Failure Memory
        +-> Git Why links
        +-> Search
        +-> Context Packs
        +-> MCP tools for coding agents
```

User-confirmed case edits are stored as append-only annotation events, not only in
SQLite. SQLite remains disposable. Original Codex bytes are never rewritten by a case,
index, summary, or embedding.

## Quick start from source

Requires Python 3.11+.

Windows PowerShell:

```powershell
.\scripts\quickstart.ps1
```

Linux/macOS/WSL:

```bash
sh scripts/quickstart.sh
```

The quickstart creates a local `.venv`, installs AgentVault in editable mode, imports
the sanitized fixture, runs `doctor`, lists sessions, searches for `sensor`, and writes
`.tmp/agentvault-context.md`.

After that, use the installed CLI:

```bash
agentvault doctor
agentvault import-codex ~/.codex/sessions
agentvault search "SIM absent"
agentvault context --query "radio SIM" --output context.md
```

Manual setup is still available when you want full control:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .

agentvault init
agentvault doctor
agentvault import-codex ~/.codex/sessions
agentvault sessions
agentvault search "SIM absent"
agentvault case-add -i
agentvault case-add --session SESSION_ID \
  --title "SIM reported absent" \
  --problem "Android reports SIM absent" \
  --root-cause "..." --solution "..." --verification "..."
agentvault context --query "radio SIM" --output context.md
agentvault mcp
```

The vault defaults to `~/.agentvault`; place the global option before the command, for
example `agentvault --vault /tmp/demo-vault search "sensor"`. For development,
`agentvault import-codex tests/fixtures` provides a small fixture without touching a
real Codex installation.

Command help is available through `agentvault --help` and
`agentvault COMMAND --help`.

## What is deliberately not in v0.1

- accounts or a hosted backend;
- encrypted sync or team sharing (architected later, not required now);
- mandatory embeddings/vector database;
- automatic LLM-written cases that are trusted without provenance;
- support for every coding agent before the Codex path is solid.

## Project status

AgentVault is currently a **v0.1 development MVP**, not a production release. The core
local loop is implemented and covered by sanitized fixtures: append-only Codex import,
rebuildable SQLite/FTS, Engineering Cases, Failure Memory, Git Why links, Context Packs,
and a local stdio MCP surface.

The next release-critical step is validating the tolerant parser and importer against
real Linux Codex CLI sessions, then hardening integrity/rebuild behavior before a public
`v0.1.0` tag.

For maintainers and coding agents, start with [AGENTS.md](AGENTS.md).
