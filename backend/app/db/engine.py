"""Connections: the owner connection for the API, read-only for SQL answers.

One database, an embedded DuckDB file (see ``db/duck.py``): nothing to install."""

from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator

from backend.app.db import duck


@contextmanager
def connect(*, readonly: bool = False) -> Iterator["duck.Connection"]:
    with duck.connect(readonly=readonly) as con:
        yield con
