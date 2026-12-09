"""Shared test setup."""

from __future__ import annotations

import pytest


@pytest.fixture(autouse=True, scope="session")
def _connector_scratch_in_pytest_temp(tmp_path_factory):
    """Database connectors copy tables to a scratch folder (STRATA_SCRATCH,
    default the system temp folder). Tests used to leave hundreds of them in
    %TEMP%; pytest's own temp folder is cleaned up after a few runs."""
    mp = pytest.MonkeyPatch()
    mp.setenv("STRATA_SCRATCH", str(tmp_path_factory.mktemp("connector-scratch")))
    yield
    mp.undo()


TEST_PG = "postgresql://postgres:postgres@127.0.0.1:5434/strata_test"


@pytest.fixture(autouse=True, scope="session")
def _graphs_in_the_test_database():
    """Tests never touch the real database: every graph lives in
    `strata_test` (whatever backend is selected), and every schema a test
    created is dropped when the session ends."""
    import os
    mp = pytest.MonkeyPatch()
    mp.setenv("STRATA_GRAPH_PG", TEST_PG)
    mp.delenv("STRATA_GRAPH_SCHEMA", raising=False)
    yield
    mp.undo()
    if (os.environ.get("STRATA_GRAPH_BACKEND") or "postgres").lower() != "postgres":
        return
    try:
        import psycopg

        from knowledge_graph.pg_store import CREATED_SCHEMAS
        mine = [sch for (url, sch) in CREATED_SCHEMAS
                if url == TEST_PG and sch.startswith("g_")]
        with psycopg.connect(TEST_PG, autocommit=True) as con:
            for name in mine:          # only this session's own schemas
                con.execute(f'DROP SCHEMA IF EXISTS "{name}" CASCADE')
    except Exception:  # noqa: BLE001 - cleanup must never fail a run
        pass
