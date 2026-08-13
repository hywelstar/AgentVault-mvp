# AgentVault maintainer context

Read this file before changing the project.

## Product north star

AgentVault is engineering memory for AI-assisted software development.

**Never solve the same bug twice.**

The differentiator is not chat backup. The durable value is a verified Engineering Case:
Problem -> Evidence -> Failed Attempts -> Root Cause -> Solution -> Verification, connected
to the Git change and the reason that change exists.

## Non-negotiable invariants

1. Raw imported session bytes are immutable and append-only.
2. A growing source appends only its new tail when the previous prefix still matches.
3. A rewritten/truncated source starts a new generation; old bytes remain addressable.
4. SQLite, FTS, embeddings, summaries and extracted memory are derived and rebuildable.
5. Human corrections live in append-only annotation events; never rewrite the raw session.
6. Agent-specific formats stay behind parser adapters. Core storage is agent-neutral.
7. AgentVault Core is protocol-agnostic. MCP is an access adapter, not the architecture core.
8. v0.1 is local-first and must not require an account, hosted service, or network access.
9. Prefer a daily-usable MVP over speculative abstraction.

Any change that weakens these invariants needs an explicit architecture decision and tests.

## v0.1 scope

- Primary platform: Linux.
- Primary source: Codex CLI sessions.
- Runtime: Python 3.11+; standard library first.
- Derived index: SQLite + FTS5.
- CLI is the primary human interface.
- MCP stdio is an optional agent interface over the same core.
- No cloud backend, team sync, mandatory vector DB, or multi-agent parser expansion yet.

## Working rules for coding agents

- Preserve user changes and avoid unrelated rewrites.
- Add sanitized fixtures for parser format changes; never commit private real sessions.
- Changes to raw storage require idempotency, append-growth, generation and rebuild tests.
- Keep provenance for extracted/confirmed knowledge.
- Failure Memory belongs to its Engineering Case context; do not flatten it into generic tips.
- Temporal validity must distinguish active, superseded and archived conclusions.
- Use `PYTHONPATH=src python -m unittest discover -s tests -v` as the baseline verification
  command before editable installation.
- Do not claim real Codex compatibility solely from the sanitized fixture; record verified
  source versions/formats when real-session testing becomes available.

## Current handoff

The implemented MVP skeleton already includes raw import, Codex parsing, rebuildable index,
Engineering Cases/Failure Memory, Git Why links, search, Context Pack and MCP. The immediate
next task is real Linux Codex-session compatibility testing and hardening.
