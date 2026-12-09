"""Conversation memory: recall a user's recent turns and record new ones.

Cross-session memory keyed by ``(user_id, ontology_id)``: a follow-up question
can see what the user asked and what was answered before — in this session or an
earlier one. Writes use the owner engine (which bypasses RLS) and are
best-effort: a memory failure must never break a chat turn.

Tables (migration 0002): ``app.conversation`` (one per user+ontology, reused)
and ``app.conversation_turn`` (role ∈ user/assistant, content). ``app.app_user``
is upserted first because ``conversation.user_id`` references it.
"""

from __future__ import annotations

from backend.app.db.engine import connect

_ROLES = ("director", "manager", "reviewer", "viewer")
_MAX = 4000


def _ensure_user(con, user_id: str, role: str) -> None:
    con.execute(
        "INSERT INTO app.app_user (id, email, role) VALUES (%s, %s, %s) "
        "ON CONFLICT (id) DO NOTHING",
        [user_id, f"{user_id}@local", role if role in _ROLES else "manager"],
    )


def _conversation_id(con, user_id: str, ontology_id: str) -> str:
    row = con.execute(
        "SELECT id FROM app.conversation WHERE user_id = %s AND ontology_id = %s "
        "ORDER BY created_at DESC LIMIT 1",
        [user_id, ontology_id],
    ).fetchone()
    if row:
        return row["id"]
    row = con.execute(
        "INSERT INTO app.conversation (user_id, ontology_id) VALUES (%s, %s) RETURNING id",
        [user_id, ontology_id],
    ).fetchone()
    return row["id"]


def recall(user_id: str, ontology_id: str, k: int = 5) -> list[dict]:
    """The user's last ``k`` exchanges for this ontology, oldest first.

    Returns a flat list of ``{role, content}`` (role is 'user' or 'assistant'),
    spanning earlier sessions. Empty on any error or when nothing is stored.
    """
    k = max(1, min(int(k or 5), 20))
    try:
        with connect() as con:
            rows = con.execute(
                "SELECT t.role, t.content FROM app.conversation_turn t "
                "JOIN app.conversation c ON c.id = t.conversation_id "
                "WHERE c.user_id = %s AND c.ontology_id = %s "
                "ORDER BY t.id DESC LIMIT %s",
                [user_id or "anonymous", ontology_id, k * 2],
            ).fetchall()
        return [{"role": r["role"], "content": r["content"]} for r in reversed(rows)]
    except Exception:  # noqa: BLE001 - memory is best-effort
        return []


def record(user_id: str, ontology_id: str, *, role: str,
           question: str, answer: str) -> None:
    """Append the user question and the assistant answer. Best-effort."""
    if not (user_id and question):
        return
    try:
        with connect() as con:
            _ensure_user(con, user_id, role)
            cid = _conversation_id(con, user_id, ontology_id)
            con.execute(
                "INSERT INTO app.conversation_turn (conversation_id, role, content) "
                "VALUES (%s, 'user', %s), (%s, 'assistant', %s)",
                [cid, question[:_MAX], cid, (answer or "")[:_MAX]],
            )
            con.commit()
    except Exception:  # noqa: BLE001 - memory is best-effort
        return


def as_prompt(turns: list[dict], limit: int = 6) -> str:
    """Recent turns as a short transcript for a prompt (newest kept)."""
    recent = turns[-limit:]
    lines = []
    for t in recent:
        who = "User" if t.get("role") == "user" else "Assistant"
        lines.append(f"{who}: {str(t.get('content') or '').strip()[:300]}")
    return "\n".join(lines)
