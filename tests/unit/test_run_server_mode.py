"""`python run_server.py` on a machine with only Python and the requirements.

There is one database (DuckDB files under data/): nothing to install, nothing to
choose, nothing to probe. A built web app that came with the code is used when
Node.js is not installed.
"""

from __future__ import annotations

import pytest

import run_server as rs


def test_duckdb_is_the_default_for_everything(monkeypatch):
    monkeypatch.delenv("STRATA_GRAPH_BACKEND", raising=False)
    monkeypatch.delenv("STRATA_APP_DB", raising=False)
    from backend.app.db import duck
    from knowledge_graph.store import backend
    assert backend() == "duckdb" and duck.enabled() is True


def test_old_launchers_that_pass_embedded_still_start(monkeypatch):
    """start.bat files from earlier bundles run `run_server.py --embedded`."""
    seen = {}
    monkeypatch.setattr(rs, "build_ui", lambda force=False: True)
    import uvicorn
    monkeypatch.setattr(uvicorn, "run", lambda *a, **k: seen.setdefault("ran", k.get("port")))
    assert rs.main(["--embedded", "--no-build", "--port", "8123"]) == 0
    assert seen["ran"] == 8123


def test_no_postgres_options_are_left():
    assert not hasattr(rs, "choose_database") and not hasattr(rs, "postgres_reachable")
    with pytest.raises(SystemExit):
        rs.main(["--postgres"])


def test_a_missing_node_with_a_built_web_app_is_not_an_error(tmp_path, monkeypatch, capsys):
    """An office laptop with Python only: the web app that came with the code is used."""
    dist = tmp_path / "frontend" / "dist"
    dist.mkdir(parents=True)
    (dist / "index.html").write_text("<html></html>")
    monkeypatch.setattr(rs, "DIST_INDEX", dist / "index.html")
    monkeypatch.setattr(rs, "ui_needs_build", lambda: True)         # looks out of date
    monkeypatch.setattr(rs, "_npm", lambda *a: (_ for _ in ()).throw(FileNotFoundError()))
    assert rs.build_ui(force=False) is True
    out = capsys.readouterr().out
    assert "cannot be built" not in out and "already built" in out
