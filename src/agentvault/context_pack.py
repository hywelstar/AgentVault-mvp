from __future__ import annotations

import subprocess
from pathlib import Path

from .cases import list_cases
from .git_integration import git_state
from .paths import VaultPaths
from .search import search


def build_context_pack(
    paths: VaultPaths,
    *,
    query: str,
    repo: Path | None = None,
    limit: int = 8,
) -> str:
    lines = ["# AgentVault Context Pack", "", f"Query: `{query}`", ""]
    if repo is not None:
        try:
            state = git_state(repo)
            lines.extend([
                "## Current Git state", "",
                f"- Repository: `{state['repo_path']}`",
                f"- Commit: `{state['commit_sha']}`",
                f"- Branch: `{state['branch']}`",
                f"- Dirty: `{str(state['dirty']).lower()}`", "",
            ])
        except (OSError, RuntimeError, subprocess.CalledProcessError):
            pass

    lines.extend(["## Relevant memory", ""])
    results = search(paths, query, limit)
    for item in results:
        body = " ".join(item["body"].split())
        if len(body) > 900:
            body = body[:897] + "..."
        lines.append(f"- [{item['entity_type']}:{item['entity_id']}] {body}")

    # Failure Memory is promoted explicitly so the next agent sees what not to repeat.
    failures: list[tuple[str, str]] = []
    query_lower = query.lower()
    for case in list_cases(paths):
        haystack = " ".join([case["title"], case["problem"], case["root_cause"], case["solution"]]).lower()
        if any(token in haystack for token in query_lower.split() if len(token) > 2):
            failures.extend((case["id"], failure) for failure in case["failed_attempts"])
    if failures:
        lines.extend(["", "## Failure Memory - do not repeat blindly", ""])
        for case_id, failure in failures[:6]:
            lines.append(f"- [case:{case_id}] {failure}")
    lines.extend(["", "## Retrieval rule", "",
                  "Treat this pack as a lead, not ground truth. Query AgentVault by id for provenance before relying on a critical claim.", ""])
    return "\n".join(lines)
