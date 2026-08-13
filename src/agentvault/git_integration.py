from __future__ import annotations

import subprocess
from pathlib import Path

from .annotations import append_annotation
from .index import connect, ensure_index, rebuild
from .paths import VaultPaths


def _git(repo: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", "-C", str(repo), *args],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    return proc.stdout.strip()


def git_state(repo: Path) -> dict[str, str | bool]:
    root = Path(_git(repo, "rev-parse", "--show-toplevel"))
    return {
        "repo_path": str(root),
        "commit_sha": _git(root, "rev-parse", "HEAD"),
        "branch": _git(root, "branch", "--show-current"),
        "dirty": bool(_git(root, "status", "--porcelain")),
    }


def link_git(
    paths: VaultPaths,
    *,
    repo: Path,
    reason: str,
    case_id: str | None = None,
    session_id: str | None = None,
    commit: str = "HEAD",
) -> str:
    ensure_index(paths)
    db = connect(paths)
    try:
        if case_id is not None and db.execute(
            "SELECT 1 FROM engineering_cases WHERE id=?", (case_id,)
        ).fetchone() is None:
            raise ValueError(f"unknown case id: {case_id}")
        if session_id is not None and db.execute(
            "SELECT 1 FROM sessions WHERE id=?", (session_id,)
        ).fetchone() is None:
            raise ValueError(f"unknown session id: {session_id}")
    finally:
        db.close()
    root = Path(_git(repo, "rev-parse", "--show-toplevel"))
    sha = _git(root, "rev-parse", commit)
    summary = _git(root, "show", "--stat", "--oneline", "--no-renames", sha)
    event_id = append_annotation(paths, "git_link_created", {
        "case_id": case_id,
        "session_id": session_id,
        "repo_path": str(root),
        "commit_sha": sha,
        "diff_summary": summary[:8000],
        "reason": reason,
    })
    rebuild(paths)
    return event_id
