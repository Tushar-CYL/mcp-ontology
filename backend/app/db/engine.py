"""Connections. The API uses the owner engine; SQL answers use reporting_ro.

Two engines behind one contract: Postgres (psycopg), or, with
``STRATA_APP_DB=duckdb``, one embedded DuckDB file (see ``db/duck.py``) for machines
that cannot run Postgres or Docker."""

from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator

import psycopg
from psycopg.rows import dict_row

from backend.app.config import database_url, reporting_role_url
from backend.app.db import duck


@contextmanager
def connect(*, readonly: bool = False) -> Iterator[psycopg.Connection]:
    if duck.enabled():
        with duck.connect(readonly=readonly) as con:
            yield con
        return
    url = reporting_role_url() if readonly else database_url()
    with psycopg.connect(url, row_factory=dict_row) as con:
        yield con
