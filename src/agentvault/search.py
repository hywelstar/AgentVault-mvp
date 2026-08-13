from __future__ import annotations

import sqlite3

from .index import connect, ensure_index
from .paths import VaultPaths


def search(paths: VaultPaths, query: str, limit: int = 20) -> list[dict]:
    ensure_index(paths)
    db = connect(paths)
    fts = db.execute("SELECT value FROM meta WHERE key='fts5'").fetchone()
    rows: list[sqlite3.Row]
    if fts and fts[0] == "1":
        try:
            rows = db.execute(
                """SELECT entity_type,entity_id,title,body,bm25(search_fts) AS score
                   FROM search_fts WHERE search_fts MATCH ? ORDER BY score LIMIT ?""",
                (query, limit),
            ).fetchall()
        except sqlite3.OperationalError:
            # User input such as punctuation may not be valid FTS query syntax.
            phrase = '"' + query.replace('"', '""') + '"'
            rows = db.execute(
                """SELECT entity_type,entity_id,title,body,bm25(search_fts) AS score
                   FROM search_fts WHERE search_fts MATCH ? ORDER BY score LIMIT ?""",
                (phrase, limit),
            ).fetchall()
    else:
        needle = f"%{query}%"
        rows = db.execute(
            """SELECT 'message' entity_type, session_id || ':' || seq entity_id,
                      session_id title, text body, 0 score
               FROM messages WHERE text LIKE ? LIMIT ?""",
            (needle, limit),
        ).fetchall()
    result = [dict(row) for row in rows]
    db.close()
    return result

