"""POST /api/sources/upload — browser file → path for onto/build."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api.server import create_app
from api import upload as upload_mod
from ontology.connect import SourceError, connect


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.delenv("EYQ_INCUBATOR_ENDPOINT", raising=False)
    monkeypatch.delenv("EYQ_INCUBATOR_KEY", raising=False)
    monkeypatch.delenv("STRATA_DATA_ROOTS", raising=False)
    # Keep uploads under the test tree.
    monkeypatch.setenv("STRATA_DATA_ROOTS", str(tmp_path))
    app = create_app(tmp_path / "graphs" / "g.duckdb", warm=False)
    with TestClient(app) as c:
        yield c


def _sqlite_bytes(tmp_path: Path) -> bytes:
    db = tmp_path / "shop_src.db"
    con = sqlite3.connect(db)
    con.executescript("""
        CREATE TABLE customers (id INTEGER PRIMARY KEY, name TEXT);
        INSERT INTO customers VALUES (1, 'Ada');
    """)
    con.commit()
    con.close()
    return db.read_bytes()


def test_upload_sqlite_and_connect(client, tmp_path):
    raw = _sqlite_bytes(tmp_path)
    r = client.post(
        "/api/sources/upload",
        files={"file": ("shop.db", raw, "application/octet-stream")},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["suffix"] == ".db"
    assert Path(body["path"]).exists()
    assert body["bytes"] == len(raw)

    schema = connect(body["path"])
    assert "customers" in {t.name for t in schema.tables}


def test_upload_sqlite_sniff_without_extension(client, tmp_path):
    raw = _sqlite_bytes(tmp_path)
    r = client.post(
        "/api/sources/upload",
        files={"file": ("mystery", raw, "application/octet-stream")},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["suffix"] == ".sqlite"
    assert Path(body["path"]).suffix == ".sqlite"
    schema = connect(body["path"])
    assert schema.tables


def test_upload_rejects_unknown_binary(client):
    r = client.post(
        "/api/sources/upload",
        files={"file": ("blob.bin", b"\x00\x01\x02not-sqlite", "application/octet-stream")},
    )
    assert r.status_code == 400
    assert "unsupported" in r.text.lower() or "UploadError" in r.text


def test_folder_with_single_db_opens(tmp_path):
    folder = tmp_path / "only_db"
    folder.mkdir()
    db = folder / "shop.sqlite"
    con = sqlite3.connect(db)
    con.executescript("CREATE TABLE t (id INTEGER PRIMARY KEY); INSERT INTO t VALUES (1);")
    con.commit()
    con.close()
    schema = connect(str(folder))
    assert {t.name for t in schema.tables} == {"t"}


def test_folder_with_multiple_dbs_is_clear_error(tmp_path):
    folder = tmp_path / "many_db"
    folder.mkdir()
    for name in ("a.db", "b.db"):
        con = sqlite3.connect(folder / name)
        con.execute("CREATE TABLE x (id INTEGER)")
        con.commit()
        con.close()
    with pytest.raises(SourceError, match="database files"):
        connect(str(folder))


def test_resolve_suffix_sniff_unit():
    assert upload_mod.resolve_suffix("x.db", b"SQLite format 3\x00") == ".db"
    assert upload_mod.resolve_suffix("noext", b"SQLite format 3\x00abc") == ".sqlite"
    with pytest.raises(upload_mod.UploadError, match="unsupported"):
        upload_mod.resolve_suffix("x.bin", b"nope")


def test_upload_rejects_oversize_without_saving(client, tmp_path, monkeypatch):
    """Cap must fail fast; never leave a partial multi-GB copy on disk."""
    monkeypatch.setattr(upload_mod, "MAX_UPLOAD_BYTES", 64)
    raw = b"SQLite format 3\x00" + b"x" * 200
    before = list((tmp_path / "strata-uploads").glob("*")) if (tmp_path / "strata-uploads").exists() else []
    r = client.post(
        "/api/sources/upload",
        files={"file": ("huge.db", raw, "application/octet-stream")},
    )
    assert r.status_code == 400, r.text
    assert "too large" in r.text.lower() or "UploadError" in r.text
    after = list((tmp_path / "strata-uploads").glob("*")) if (tmp_path / "strata-uploads").exists() else []
    assert after == before


def test_save_upload_streams_and_caps(tmp_path, monkeypatch):
    monkeypatch.setattr(upload_mod, "MAX_UPLOAD_BYTES", 100)
    monkeypatch.setenv("STRATA_DATA_ROOTS", str(tmp_path))
    small = b"SQLite format 3\x00" + b"ok"
    saved = upload_mod.save_upload(tmp_path, "tiny.db", small)
    assert Path(saved["path"]).read_bytes() == small
    with pytest.raises(upload_mod.UploadError, match="too large"):
        upload_mod.save_upload(tmp_path, "big.db", b"SQLite format 3\x00" + b"y" * 200)
    assert "paste" in upload_mod.too_large_message(13 * 1024 ** 3).lower()
