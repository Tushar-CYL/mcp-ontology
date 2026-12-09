"""The chatbot's store: sessions, memory, preferences, audit.

It lives in the same DuckDB file as the rest of the reporting app (see
``backend/app/db``): nothing to install, nothing to configure.
"""

from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator

from backend.app.db import duck


@contextmanager
def connect() -> Iterator["duck.Connection"]:
    with duck.connect() as con:
        yield con


def init_schema() -> dict:
    """Make sure the chatbot tables exist (they are created with the database)."""
    with duck.connect():
        pass
    return {"vectors": True}
