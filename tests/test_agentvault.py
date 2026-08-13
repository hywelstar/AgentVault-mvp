from __future__ import annotations

import io
import json
import sqlite3
import subprocess
import tempfile
import unittest
from pathlib import Path

from agentvault.cases import archive_case, create_case, list_cases, supersede_case
from agentvault.cli import main
from agentvault.index import rebuild
from agentvault.git_integration import link_git
from agentvault.mcp_server import serve
from agentvault.parsers.codex import parse_codex_bytes
from agentvault.paths import VaultPaths
from agentvault.raw_store import RawStore
from agentvault.search import search


FIXTURE = Path(__file__).parent / "fixtures" / "codex-session.jsonl"


class AgentVaultTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.paths = VaultPaths(self.root / "vault")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_codex_parser_preserves_message_and_tool_evidence(self) -> None:
        session = parse_codex_bytes(FIXTURE.read_bytes(), str(FIXTURE))
        self.assertEqual(session.id, "demo-session-001")
        self.assertEqual(session.cwd, "/work/demo")
        self.assertEqual([m.kind for m in session.messages],
                         ["message", "tool_call", "tool_output", "message"])
        self.assertIn("Unknown symbol", session.messages[2].text)

    def test_raw_import_is_idempotent_and_incremental(self) -> None:
        source = self.root / "session.jsonl"
        source.write_bytes(FIXTURE.read_bytes())
        store = RawStore(self.paths)
        first = store.import_file(source)
        second = store.import_file(source)
        self.assertGreater(first.bytes_added, 0)
        self.assertEqual(second.bytes_added, 0)

        with source.open("ab") as fh:
            fh.write(b'{"type":"event_msg","payload":{"type":"agent_message","message":"tail"}}\n')
        third = store.import_file(source)
        self.assertGreater(third.bytes_added, 0)
        streams = list(store.latest_streams("codex"))
        self.assertEqual(streams[0][2], source.read_bytes())
        self.assertEqual(len(store.ledger_events()), 2)

    def test_rewrite_starts_new_generation_without_deleting_old_chunks(self) -> None:
        source = self.root / "session.jsonl"
        source.write_bytes(b'{"type":"event_msg","payload":{"type":"agent_message","message":"old"}}\n')
        store = RawStore(self.paths)
        store.import_file(source)
        source.write_bytes(b'{"type":"event_msg","payload":{"type":"agent_message","message":"new"}}\n')
        result = store.import_file(source)
        self.assertEqual(result.generation, 1)
        self.assertEqual(len(list((self.paths.raw / "codex" / "chunks").glob("*.raw"))), 2)

    def test_missing_raw_chunk_fails_rebuild_clearly(self) -> None:
        source = self.root / "session.jsonl"
        source.write_bytes(FIXTURE.read_bytes())
        result = RawStore(self.paths).import_file(source)
        event = RawStore(self.paths).ledger_events()[0]
        (self.paths.raw / event["chunk_path"]).unlink()
        with self.assertRaisesRegex(ValueError, "raw chunk missing"):
            rebuild(self.paths)
        self.assertIsNotNone(result.import_id)

    def test_corrupted_raw_chunk_fails_checksum_validation(self) -> None:
        source = self.root / "session.jsonl"
        source.write_bytes(FIXTURE.read_bytes())
        RawStore(self.paths).import_file(source)
        event = RawStore(self.paths).ledger_events()[0]
        (self.paths.raw / event["chunk_path"]).write_bytes(b"corrupted")
        with self.assertRaisesRegex(ValueError, "raw chunk checksum mismatch"):
            rebuild(self.paths)

    def test_malformed_ledger_line_fails_clearly(self) -> None:
        self.paths.ensure()
        self.paths.ledger.write_text("{not json}\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "malformed raw ledger line 1"):
            RawStore(self.paths).ledger_events()

    def test_rebuild_search_and_case_survive_database_deletion(self) -> None:
        source = self.root / "session.jsonl"
        source.write_bytes(FIXTURE.read_bytes())
        RawStore(self.paths).import_file(source)
        rebuild(self.paths)
        self.assertTrue(search(self.paths, "sensor"))
        case_id = create_case(
            self.paths,
            session_id="demo-session-001",
            title="IIO triggered buffer missing",
            problem="Sensor fails after reboot",
            evidence=["Unknown symbol"],
            failed_attempts=["Reloading the sensor module alone"],
            root_cause="Triggered buffer support was absent",
            solution="Enable the required IIO trigger support",
            verification=["Reboot and read sensor samples"],
        )
        self.assertEqual(list_cases(self.paths)[0]["id"], case_id)
        self.paths.database.unlink()
        rebuild(self.paths)
        rebuilt = list_cases(self.paths)
        self.assertEqual(rebuilt[0]["failed_attempts"], ["Reloading the sensor module alone"])
        self.assertTrue(search(self.paths, "Triggered"))

    def test_case_status_changes_are_append_only_and_rebuildable(self) -> None:
        first = create_case(
            self.paths, session_id=None, title="Old conclusion",
            problem="A stale fix", solution="Old fix",
        )
        second = create_case(
            self.paths, session_id=None, title="New conclusion",
            problem="A stale fix", solution="New fix",
        )
        supersede_case(self.paths, first, superseded_by=second, valid_to_commit="abc123")
        self.assertEqual([case["id"] for case in list_cases(self.paths)], [second])
        self.paths.database.unlink()
        rebuild(self.paths)
        cases = {case["id"]: case for case in list_cases(self.paths, include_inactive=True)}
        self.assertEqual(cases[first]["status"], "superseded")
        self.assertEqual(cases[first]["superseded_by"], second)
        self.assertEqual(cases[first]["valid_to_commit"], "abc123")

    def test_case_archive_filters_active_cases(self) -> None:
        case_id = create_case(
            self.paths, session_id=None, title="Archive me",
            problem="No longer useful",
        )
        archive_case(self.paths, case_id)
        self.assertEqual(list_cases(self.paths), [])
        self.assertEqual(list_cases(self.paths, include_inactive=True)[0]["status"], "archived")

    def test_cases_initializes_a_new_vault(self) -> None:
        self.assertEqual(list_cases(self.paths), [])
        self.assertTrue(self.paths.database.exists())

    def test_invalid_case_session_is_rejected_before_annotation(self) -> None:
        with self.assertRaisesRegex(ValueError, "unknown session id"):
            create_case(
                self.paths, session_id="missing-session", title="Invalid reference",
                problem="Must not enter the canonical event log",
            )
        self.assertFalse(self.paths.annotations.exists())

    def test_invalid_git_reference_is_rejected_before_annotation(self) -> None:
        repo = self.root / "repo-invalid-link"
        repo.mkdir()
        subprocess.run(["git", "init", "-q", str(repo)], check=True)
        with self.assertRaisesRegex(ValueError, "unknown case id"):
            link_git(
                self.paths, repo=repo, case_id="missing-case",
                reason="Must not enter the canonical event log",
            )
        self.assertFalse(self.paths.annotations.exists())

    def test_cli_reports_validation_errors_without_traceback(self) -> None:
        exit_code = main([
            "--vault", str(self.paths.root), "case-add", "--session", "missing",
            "--title", "Invalid", "--problem", "Invalid reference",
        ])
        self.assertEqual(exit_code, 2)
        self.assertFalse(self.paths.annotations.exists())

    def test_cli_case_add_requires_title_and_problem_without_interactive(self) -> None:
        exit_code = main(["--vault", str(self.paths.root), "case-add", "--title", "Missing problem"])
        self.assertEqual(exit_code, 2)
        self.assertFalse(self.paths.annotations.exists())

    def test_cli_case_add_accepts_multiline_files(self) -> None:
        source = self.root / "session.jsonl"
        source.write_bytes(FIXTURE.read_bytes())
        RawStore(self.paths).import_file(source)
        rebuild(self.paths)
        evidence = self.root / "evidence.txt"
        failures = self.root / "failures.txt"
        verification = self.root / "verification.txt"
        evidence.write_text("Unknown symbol\n\nMissing trigger support\n", encoding="utf-8")
        failures.write_text("Reloading the module\n", encoding="utf-8")
        verification.write_text("Reboot and sample sensor\n", encoding="utf-8")
        exit_code = main([
            "--vault", str(self.paths.root), "case-add",
            "--session", "demo-session-001",
            "--title", "File backed case",
            "--problem", "Sensor fails",
            "--evidence-file", str(evidence),
            "--failed-attempt-file", str(failures),
            "--verification-file", str(verification),
        ])
        self.assertEqual(exit_code, 0)
        case = list_cases(self.paths)[0]
        self.assertEqual(case["evidence"], ["Unknown symbol", "Missing trigger support"])
        self.assertEqual(case["failed_attempts"], ["Reloading the module"])
        self.assertEqual(case["verification"], ["Reboot and sample sensor"])

    def test_mcp_stdio_discovery_and_tools(self) -> None:
        inp = io.StringIO(
            json.dumps({"jsonrpc":"2.0","id":1,"method":"server/discover","params":{"_meta":{
                "io.modelcontextprotocol/protocolVersion":"2026-07-28",
                "io.modelcontextprotocol/clientCapabilities":{}}}}) + "\n" +
            json.dumps({"jsonrpc":"2.0","id":2,"method":"tools/list","params":{"_meta":{
                "io.modelcontextprotocol/protocolVersion":"2026-07-28",
                "io.modelcontextprotocol/clientCapabilities":{}}}}) + "\n"
        )
        out = io.StringIO()
        serve(self.paths, inp, out)
        responses = [json.loads(line) for line in out.getvalue().splitlines()]
        self.assertEqual(responses[0]["result"]["supportedVersions"], ["2026-07-28"])
        self.assertEqual(len(responses[1]["result"]["tools"]), 3)

    def test_git_why_link_is_rebuildable(self) -> None:
        source = self.root / "session.jsonl"
        source.write_bytes(FIXTURE.read_bytes())
        RawStore(self.paths).import_file(source)
        rebuild(self.paths)
        case_id = create_case(
            self.paths, session_id="demo-session-001", title="Why-layer case",
            problem="Need a reproducible fix", solution="Change tracked code",
        )
        repo = self.root / "repo"
        repo.mkdir()
        subprocess.run(["git", "init", "-q", str(repo)], check=True)
        (repo / "fix.txt").write_text("fixed\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(repo), "add", "fix.txt"], check=True)
        subprocess.run([
            "git", "-C", str(repo), "-c", "user.name=AgentVault Test",
            "-c", "user.email=test@example.invalid", "commit", "-qm", "fix: demo"
        ], check=True)
        link_git(self.paths, repo=repo, case_id=case_id, reason="Fix the reproduced failure")
        db = sqlite3.connect(self.paths.database)
        row = db.execute("SELECT case_id,reason,commit_sha FROM git_links").fetchone()
        db.close()
        self.assertEqual(row[0], case_id)
        self.assertEqual(row[1], "Fix the reproduced failure")
        self.assertEqual(len(row[2]), 40)


if __name__ == "__main__":
    unittest.main()
