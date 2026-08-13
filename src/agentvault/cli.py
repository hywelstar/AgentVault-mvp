from __future__ import annotations

import argparse
import json
import shutil
import sqlite3
import sys
from pathlib import Path

from .cases import archive_case, create_case, get_case, list_cases, supersede_case
from .context_pack import build_context_pack
from .git_integration import link_git
from .index import connect, ensure_index, rebuild
from .mcp_server import serve
from .parsers.codex import discover_codex_sessions
from .paths import VaultPaths, default_vault
from .raw_store import RawStore
from .search import search


def _paths(args: argparse.Namespace) -> VaultPaths:
    return VaultPaths(Path(args.vault).expanduser())


def _print(value: object) -> None:
    print(json.dumps(value, ensure_ascii=False, indent=2))


def _read_lines_file(path: str | None) -> list[str]:
    if path is None:
        return []
    text = Path(path).expanduser().read_text(encoding="utf-8")
    return [line.strip() for line in text.splitlines() if line.strip()]


def _prompt_text(label: str, default: str | None = None, required: bool = False) -> str:
    suffix = f" [{default}]" if default else ""
    while True:
        value = input(f"{label}{suffix}: ").strip()
        if value:
            return value
        if default is not None:
            return default
        if not required:
            return ""
        print(f"{label} is required.", file=sys.stderr)


def _prompt_lines(label: str, initial: list[str] | None = None) -> list[str]:
    values = list(initial or [])
    print(f"{label}: enter one item per line; submit an empty line when done.")
    while True:
        value = input("> ").strip()
        if not value:
            return values
        values.append(value)


def cmd_init(args: argparse.Namespace) -> int:
    paths = _paths(args)
    paths.ensure()
    if not paths.database.exists():
        rebuild(paths)
    print(paths.root)
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    paths = _paths(args)
    paths.ensure()
    checks = []
    checks.append({
        "name": "python",
        "ok": sys.version_info >= (3, 11),
        "detail": sys.version.split()[0],
    })
    checks.append({
        "name": "sqlite",
        "ok": True,
        "detail": sqlite3.sqlite_version,
    })
    db = sqlite3.connect(":memory:")
    try:
        try:
            db.execute("CREATE VIRTUAL TABLE fts_probe USING fts5(body)")
            fts_ok = True
        except sqlite3.OperationalError:
            fts_ok = False
    finally:
        db.close()
    checks.append({"name": "sqlite_fts5", "ok": fts_ok, "detail": "available" if fts_ok else "missing"})
    checks.append({"name": "git", "ok": shutil.which("git") is not None, "detail": shutil.which("git") or "not found"})
    checks.append({"name": "vault", "ok": paths.root.exists(), "detail": str(paths.root)})
    ensure_index(paths)
    db = connect(paths)
    try:
        counts = {
            "sessions": db.execute("SELECT COUNT(*) FROM sessions").fetchone()[0],
            "cases": db.execute("SELECT COUNT(*) FROM engineering_cases").fetchone()[0],
        }
    finally:
        db.close()
    _print({"checks": checks, "counts": counts})
    return 0


def cmd_import_codex(args: argparse.Namespace) -> int:
    paths = _paths(args)
    source = Path(args.path).expanduser() if args.path else Path.home() / ".codex" / "sessions"
    files = discover_codex_sessions(source)
    if not files:
        print(f"No Codex JSONL sessions found: {source}", file=sys.stderr)
        return 2
    store = RawStore(paths)
    total = 0
    changed = 0
    for file in files:
        result = store.import_file(file, "codex")
        total += result.bytes_added
        changed += int(result.bytes_added > 0)
    counts = rebuild(paths)
    _print({"files_seen": len(files), "files_changed": changed, "bytes_added": total, **counts})
    return 0


def cmd_rebuild(args: argparse.Namespace) -> int:
    _print(rebuild(_paths(args)))
    return 0


def cmd_sessions(args: argparse.Namespace) -> int:
    paths = _paths(args)
    ensure_index(paths)
    db = connect(paths)
    rows = [dict(row) for row in db.execute(
        "SELECT id,agent,started_at,cwd,cli_version FROM sessions ORDER BY started_at DESC LIMIT ?",
        (args.limit,),
    )]
    db.close()
    _print(rows)
    return 0


def cmd_search(args: argparse.Namespace) -> int:
    _print(search(_paths(args), args.query, args.limit))
    return 0


def cmd_case_add(args: argparse.Namespace) -> int:
    paths = _paths(args)
    evidence = list(args.evidence) + _read_lines_file(args.evidence_file)
    failed_attempts = list(args.failed_attempt) + _read_lines_file(args.failed_attempt_file)
    verification = list(args.verification) + _read_lines_file(args.verification_file)
    title = args.title
    problem = args.problem
    root_cause = args.root_cause or ""
    solution = args.solution or ""
    session_id = args.session
    if args.interactive:
        if session_id is None:
            ensure_index(paths)
            db = connect(paths)
            try:
                rows = db.execute(
                    "SELECT id,started_at,cwd FROM sessions ORDER BY started_at DESC LIMIT 5"
                ).fetchall()
            finally:
                db.close()
            if rows:
                print("Recent sessions:")
                for row in rows:
                    print(f"- {row['id']}  {row['started_at'] or ''}  {row['cwd'] or ''}")
            session_id = _prompt_text("Session id (optional)") or None
        title = _prompt_text("Title", title, required=True)
        problem = _prompt_text("Problem", problem, required=True)
        evidence = _prompt_lines("Evidence", evidence)
        failed_attempts = _prompt_lines("Failed attempts", failed_attempts)
        root_cause = _prompt_text("Root cause", root_cause)
        solution = _prompt_text("Solution", solution)
        verification = _prompt_lines("Verification", verification)
    if not title:
        raise ValueError("--title is required unless --interactive provides one")
    if not problem:
        raise ValueError("--problem is required unless --interactive provides one")
    case_id = create_case(
        paths, session_id=session_id, title=title, problem=problem,
        evidence=evidence, failed_attempts=failed_attempts,
        root_cause=root_cause, solution=solution,
        verification=verification, valid_from_commit=args.valid_from_commit,
    )
    print(case_id)
    return 0


def cmd_cases(args: argparse.Namespace) -> int:
    _print(list_cases(_paths(args), args.all))
    return 0


def cmd_case_show(args: argparse.Namespace) -> int:
    _print(get_case(_paths(args), args.case_id, True))
    return 0


def cmd_case_archive(args: argparse.Namespace) -> int:
    print(archive_case(_paths(args), args.case_id))
    return 0


def cmd_case_supersede(args: argparse.Namespace) -> int:
    print(supersede_case(
        _paths(args),
        args.case_id,
        superseded_by=args.by,
        valid_to_commit=args.valid_to_commit,
    ))
    return 0


def cmd_git_link(args: argparse.Namespace) -> int:
    if not args.case and not args.session:
        print("git-link requires --case or --session", file=sys.stderr)
        return 2
    event_id = link_git(
        _paths(args), repo=Path(args.repo), reason=args.reason, case_id=args.case,
        session_id=args.session, commit=args.commit,
    )
    print(event_id)
    return 0


def cmd_context(args: argparse.Namespace) -> int:
    pack = build_context_pack(
        _paths(args), query=args.query, repo=Path(args.repo) if args.repo else None, limit=args.limit
    )
    if args.output:
        output = Path(args.output)
        output.write_text(pack, encoding="utf-8")
        print(output)
    else:
        print(pack)
    return 0


def cmd_mcp(args: argparse.Namespace) -> int:
    serve(_paths(args))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="agentvault", description="Local-first engineering memory")
    parser.add_argument("--vault", default=str(default_vault()), help="Vault root (default: ~/.agentvault)")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("init", help="Initialize the local vault")
    p.set_defaults(func=cmd_init)
    p = sub.add_parser("doctor", help="Check local AgentVault prerequisites and vault state")
    p.set_defaults(func=cmd_doctor)
    p = sub.add_parser("import-codex", help="Incrementally preserve Codex CLI JSONL sessions")
    p.add_argument("path", nargs="?", help="File/directory (default: ~/.codex/sessions)")
    p.set_defaults(func=cmd_import_codex)
    p = sub.add_parser("rebuild", help="Rebuild disposable SQLite/FTS from canonical streams")
    p.set_defaults(func=cmd_rebuild)
    p = sub.add_parser("sessions", help="List imported sessions")
    p.add_argument("--limit", type=int, default=20)
    p.set_defaults(func=cmd_sessions)
    p = sub.add_parser("search", help="Search session and Engineering Memory text")
    p.add_argument("query")
    p.add_argument("--limit", type=int, default=20)
    p.set_defaults(func=cmd_search)

    p = sub.add_parser("case-add", help="Record a verified Engineering Case assertion")
    p.add_argument("--session")
    p.add_argument("--title")
    p.add_argument("--problem")
    p.add_argument("--evidence", action="append", default=[])
    p.add_argument("--evidence-file")
    p.add_argument("--failed-attempt", action="append", default=[])
    p.add_argument("--failed-attempt-file")
    p.add_argument("--root-cause")
    p.add_argument("--solution")
    p.add_argument("--verification", action="append", default=[])
    p.add_argument("--verification-file")
    p.add_argument("--interactive", "-i", action="store_true")
    p.add_argument("--valid-from-commit")
    p.set_defaults(func=cmd_case_add)
    p = sub.add_parser("cases", help="List Engineering Cases")
    p.add_argument("--all", action="store_true")
    p.set_defaults(func=cmd_cases)
    p = sub.add_parser("case-show", help="Show one Engineering Case")
    p.add_argument("case_id")
    p.set_defaults(func=cmd_case_show)
    p = sub.add_parser("case-archive", help="Archive an Engineering Case")
    p.add_argument("case_id")
    p.set_defaults(func=cmd_case_archive)
    p = sub.add_parser("case-supersede", help="Mark an Engineering Case as superseded")
    p.add_argument("case_id")
    p.add_argument("--by", required=True, help="Newer Case id that supersedes this Case")
    p.add_argument("--valid-to-commit")
    p.set_defaults(func=cmd_case_supersede)

    p = sub.add_parser("git-link", help="Attach a Git commit and why-layer reason")
    p.add_argument("--repo", default=".")
    p.add_argument("--commit", default="HEAD")
    p.add_argument("--case")
    p.add_argument("--session")
    p.add_argument("--reason", required=True)
    p.set_defaults(func=cmd_git_link)
    p = sub.add_parser("context", help="Build a compact Context Pack")
    p.add_argument("--query", required=True)
    p.add_argument("--repo")
    p.add_argument("--limit", type=int, default=8)
    p.add_argument("--output")
    p.set_defaults(func=cmd_context)
    p = sub.add_parser("mcp", help="Run the local stdio MCP server")
    p.set_defaults(func=cmd_mcp)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return int(args.func(args))
    except (OSError, ValueError) as exc:
        print(f"agentvault: error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
