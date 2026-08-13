from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, TextIO

from .cases import list_cases
from .context_pack import build_context_pack
from .paths import VaultPaths
from .search import search


MODERN_PROTOCOL = "2026-07-28"
LEGACY_PROTOCOL = "2025-11-25"
SERVER_INFO = {"name": "agentvault", "version": "0.1.0.dev0"}


TOOLS = [
    {
        "name": "agentvault.search",
        "description": "Search local engineering sessions, cases, failures, root causes and solutions.",
        "inputSchema": {
            "type": "object",
            "properties": {"query": {"type": "string"}, "limit": {"type": "integer", "minimum": 1, "maximum": 50}},
            "required": ["query"],
            "additionalProperties": False,
        },
    },
    {
        "name": "agentvault.get_case",
        "description": "Get a verified Engineering Case by id, including Failure Memory.",
        "inputSchema": {
            "type": "object",
            "properties": {"case_id": {"type": "string"}},
            "required": ["case_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "agentvault.context_pack",
        "description": "Build a compact context pack for a coding task from local engineering memory.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "repo": {"type": "string", "description": "Optional local Git repository path"},
            },
            "required": ["query"],
            "additionalProperties": False,
        },
    },
]


def _result_meta() -> dict[str, Any]:
    return {"io.modelcontextprotocol/serverInfo": SERVER_INFO}


def _text_result(value: Any) -> dict[str, Any]:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, indent=2)
    return {
        "resultType": "complete",
        "content": [{"type": "text", "text": text}],
        "isError": False,
        "_meta": _result_meta(),
    }


def _error(req_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}


def _handle(paths: VaultPaths, request: dict[str, Any]) -> dict[str, Any] | None:
    if "id" not in request:  # Notifications do not receive a response.
        return None
    req_id = request["id"]
    method = request.get("method")
    params = request.get("params") or {}
    if method == "server/discover":
        result = {
            "resultType": "complete",
            "supportedVersions": [MODERN_PROTOCOL],
            "capabilities": {"tools": {}},
            "instructions": "Use search first; fetch a Case or Context Pack when provenance is needed.",
            "ttlMs": 300000,
            "cacheScope": "private",
            "_meta": _result_meta(),
        }
        return {"jsonrpc": "2.0", "id": req_id, "result": result}
    if method == "initialize":  # Legacy MCP clients (through 2025-11-25).
        requested = params.get("protocolVersion")
        version = requested if requested in {LEGACY_PROTOCOL, "2025-06-18", "2025-03-26", "2024-11-05"} else LEGACY_PROTOCOL
        return {"jsonrpc": "2.0", "id": req_id, "result": {
            "protocolVersion": version,
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": SERVER_INFO,
        }}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {
            "resultType": "complete", "tools": TOOLS, "_meta": _result_meta()
        }}
    if method != "tools/call":
        return _error(req_id, -32601, f"Method not found: {method}")

    name = params.get("name")
    args = params.get("arguments") or {}
    try:
        if name == "agentvault.search":
            query = args.get("query")
            if not isinstance(query, str) or not query.strip():
                return _error(req_id, -32602, "query must be a non-empty string")
            value = search(paths, query, min(max(int(args.get("limit", 10)), 1), 50))
        elif name == "agentvault.get_case":
            case_id = args.get("case_id")
            value = next((case for case in list_cases(paths, True) if case["id"] == case_id), None)
            if value is None:
                return _error(req_id, -32602, f"Unknown case: {case_id}")
        elif name == "agentvault.context_pack":
            query = args.get("query")
            if not isinstance(query, str) or not query.strip():
                return _error(req_id, -32602, "query must be a non-empty string")
            repo = Path(args["repo"]).expanduser() if args.get("repo") else None
            value = build_context_pack(paths, query=query, repo=repo)
        else:
            return _error(req_id, -32602, f"Unknown tool: {name}")
        result = _text_result(value)
        return {"jsonrpc": "2.0", "id": req_id, "result": result}
    except Exception as exc:  # Keep stdout protocol-clean; execution errors are tool results.
        result = {
            "resultType": "complete",
            "content": [{"type": "text", "text": str(exc)}],
            "isError": True,
            "_meta": _result_meta(),
        }
        return {"jsonrpc": "2.0", "id": req_id, "result": result}


def serve(paths: VaultPaths, inp: TextIO = sys.stdin, out: TextIO = sys.stdout) -> None:
    """Serve newline-delimited JSON-RPC over stdio.

    Supports current MCP discovery (2026-07-28) and the legacy initialize handshake so
    existing coding-agent clients can migrate without making the core depend on an SDK.
    """
    for line in inp:
        if not line.strip():
            continue
        try:
            request = json.loads(line)
            if not isinstance(request, dict) or request.get("jsonrpc") != "2.0":
                response = _error(request.get("id") if isinstance(request, dict) else None, -32600, "Invalid Request")
            else:
                response = _handle(paths, request)
        except json.JSONDecodeError:
            response = _error(None, -32700, "Parse error")
        if response is not None:
            out.write(json.dumps(response, ensure_ascii=False, separators=(",", ":")) + "\n")
            out.flush()

