"""Chat memory on DuckDB: sessions, turns, preferences, long-term facts, audit."""

from __future__ import annotations

import json
import uuid
from typing import Any

from chatbot.db import connect, init_schema


def _is_uuid(text: str) -> bool:
    try:
        uuid.UUID(str(text))
        return True
    except ValueError:
        return False


class ChatMemory:
    def __init__(self, user_key: str = "anonymous") -> None:
        self.user_key = (user_key or "anonymous").strip() or "anonymous"
        init_schema()

    def ensure_session(self, ontology_id: str, session_id: str | None = None) -> str:
        with connect() as con:
            if session_id and _is_uuid(session_id):
                row = con.execute(
                    "SELECT id FROM chat_sessions WHERE id = %s::uuid", [session_id]
                ).fetchone()
                if row:
                    return str(row["id"])
            row = con.execute(
                """
                INSERT INTO chat_sessions (ontology_id, user_key)
                VALUES (%s, %s)
                RETURNING id
                """,
                [ontology_id, self.user_key],
            ).fetchone()
            con.commit()
            return str(row["id"])

    def recent(self, ontology_id: str, limit: int = 8,
               session_id: str | None = None) -> list[dict]:
        with connect() as con:
            if session_id:
                rows = con.execute(
                    """
                    SELECT role, content, meta, created_at AS ts
                    FROM chat_turns
                    WHERE session_id = %s::uuid
                    ORDER BY created_at DESC, id DESC
                    LIMIT %s
                    """,
                    [session_id, int(limit)],
                ).fetchall()
            else:
                rows = con.execute(
                    """
                    SELECT role, content, meta, created_at AS ts
                    FROM chat_turns
                    WHERE ontology_id = %s AND user_key = %s
                    ORDER BY created_at DESC, id DESC
                    LIMIT %s
                    """,
                    [ontology_id, self.user_key, int(limit)],
                ).fetchall()
        out = []
        for row in reversed(rows or []):
            meta = row.get("meta") or {}
            if isinstance(meta, str):
                try:
                    meta = json.loads(meta)
                except Exception:  # noqa: BLE001
                    meta = {}
            out.append({
                "role": row["role"],
                "content": row["content"],
                "meta": meta,
                "ts": row["ts"].timestamp() if hasattr(row["ts"], "timestamp") else row["ts"],
            })
        return out

    def add(self, ontology_id: str, role: str, content: str,
            meta: dict | None = None, session_id: str | None = None) -> None:
        sid = self.ensure_session(ontology_id, session_id)
        with connect() as con:
            con.execute(
                """
                INSERT INTO chat_turns (session_id, ontology_id, user_key, role, content, meta)
                VALUES (%s::uuid, %s, %s, %s, %s, %s::jsonb)
                """,
                [sid, ontology_id, self.user_key, role, (content or "")[:8000],
                 json.dumps(meta or {})],
            )
            con.execute(
                """
                UPDATE chat_sessions
                SET updated_at = now(),
                    title = CASE
                        WHEN title = 'New chat' AND %s = 'user'
                        THEN left(%s, 80)
                        ELSE title
                    END
                WHERE id = %s::uuid
                """,
                [role, (content or "").strip() or "New chat", sid],
            )
            con.commit()

    def as_messages(self, ontology_id: str, limit: int = 6,
                    session_id: str | None = None) -> list[dict]:
        return [
            {
                "role": t["role"] if t["role"] in ("user", "assistant", "system") else "user",
                "content": t["content"],
            }
            for t in self.recent(ontology_id, limit, session_id=session_id)
        ]

    def remember(self, ontology_id: str, content: str, *, kind: str = "fact",
                 meta: dict | None = None) -> None:
        with connect() as con:
            con.execute(
                """
                INSERT INTO long_term_memory (ontology_id, user_key, kind, content, meta)
                VALUES (%s, %s, %s, %s, %s::jsonb)
                """,
                [ontology_id, self.user_key, kind, content[:4000], json.dumps(meta or {})],
            )
            con.commit()

    def recall(self, ontology_id: str, needle: str = "", limit: int = 5) -> list[dict]:
        """Text recall for long-term facts (pgvector similarity can replace later)."""
        q = (needle or "").strip()[:80]
        with connect() as con:
            if q:
                rows = con.execute(
                    """
                    SELECT kind, content, meta, created_at
                    FROM long_term_memory
                    WHERE ontology_id = %s AND user_key = %s
                      AND content ILIKE %s
                    ORDER BY created_at DESC
                    LIMIT %s
                    """,
                    [ontology_id, self.user_key, f"%{q}%", int(limit)],
                ).fetchall()
            else:
                rows = con.execute(
                    """
                    SELECT kind, content, meta, created_at
                    FROM long_term_memory
                    WHERE ontology_id = %s AND user_key = %s
                    ORDER BY created_at DESC
                    LIMIT %s
                    """,
                    [ontology_id, self.user_key, int(limit)],
                ).fetchall()
        return [dict(r) for r in (rows or [])]

    def set_prefs(self, prefs: dict[str, Any]) -> None:
        merged = {**self.get_prefs(), **(prefs or {})}
        with connect() as con:
            con.execute(
                """
                INSERT INTO chat_preferences (user_key, prefs, updated_at)
                VALUES (%s, %s::jsonb, now())
                ON CONFLICT (user_key) DO UPDATE
                SET prefs = EXCLUDED.prefs, updated_at = now()
                """,
                [self.user_key, json.dumps(merged)],
            )
            con.commit()

    def get_prefs(self) -> dict:
        with connect() as con:
            row = con.execute(
                "SELECT prefs FROM chat_preferences WHERE user_key = %s",
                [self.user_key],
            ).fetchone()
        return dict(row["prefs"]) if row and row.get("prefs") else {}

    def audit(self, event: str, ontology_id: str | None = None,
              detail: dict | None = None) -> None:
        with connect() as con:
            con.execute(
                """
                INSERT INTO chat_audit (ontology_id, user_key, event, detail)
                VALUES (%s, %s, %s, %s::jsonb)
                """,
                [ontology_id, self.user_key, event, json.dumps(detail or {})],
            )
            con.commit()
