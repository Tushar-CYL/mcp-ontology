"""Backend tests share the graph isolation of the main suite: every knowledge
graph a test opens lives in the `strata_test` database, never the app's own,
and each session drops exactly the schemas it created."""

from tests.conftest import _graphs_in_the_test_database  # noqa: F401  (autouse fixture)


import os as _os

import pytest as _pytest


@_pytest.fixture(scope="session", autouse=True)
def _embedded_database(tmp_path_factory):
    """With STRATA_APP_DB=duckdb the backend tests run on a throwaway DuckDB file
    seeded the way the Postgres reporting database is (CPG tables, ontology)."""
    if (_os.environ.get("STRATA_APP_DB") or "").lower() != "duckdb":
        yield
        return
    from backend.app.db import duck
    path = tmp_path_factory.mktemp("duck") / "strata.duckdb"
    _os.environ["STRATA_DB_PATH"] = str(path)
    duck.reset()
    from backend.scripts import load_analytics, load_ontology
    load_analytics.load()
    load_ontology.load()
    from backend.scripts import seed_cpg_metrics
    seed_cpg_metrics.seed()
    yield
    duck.reset()
