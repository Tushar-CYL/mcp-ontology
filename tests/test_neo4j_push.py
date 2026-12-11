"""Neo4j connect/push helpers (no live Neo4j required)."""

from __future__ import annotations

import pytest

from knowledge_graph import neo4j_push as neo


def test_normalize_uri_aura():
    uri, db = neo._normalize_uri("neo4j+s://demo.databases.neo4j.io", "neo4j", "secret")
    assert uri == "neo4j+s://demo.databases.neo4j.io"
    assert db is None


def test_normalize_uri_aura_uuid_only():
    uri, db = neo._normalize_uri(
        "neo4j+s://12cfc744-4902-4441-a408-e5a9f0261226", "neo4j", "secret"
    )
    assert uri == "neo4j+s://12cfc744-4902-4441-a408-e5a9f0261226.databases.neo4j.io"
    assert db is None


def test_normalize_uri_local_allows_empty_password():
    uri, db = neo._normalize_uri("bolt://127.0.0.1:7687", "neo4j", "")
    assert uri == "bolt://127.0.0.1:7687"
    assert db is None


def test_browser_url_local_prefills_bolt():
    url = neo.browser_url_for("ph@v1", "bolt://127.0.0.1:7687")
    assert "127.0.0.1:7474" in url
    assert "dbms=" in url
    assert "ph%40v1" in url or "strata_ref" in url


def test_normalize_uri_with_database_query():
    uri, db = neo._normalize_uri(
        "bolt://localhost:7687?database=shop", "neo4j", "secret"
    )
    assert uri == "bolt://localhost:7687"
    assert db == "shop"


def test_normalize_uri_rejects_bad_scheme():
    with pytest.raises(neo.Neo4jPushError, match="Unsupported"):
        neo._normalize_uri("http://example.com", "neo4j", "secret")


def test_encrypt_roundtrip():
    blob = neo._encrypt("p@ss word")
    assert neo._decrypt(blob) == "p@ss word"
    assert blob != "p@ss word"


def test_redact_uri():
    assert neo._redact_uri("neo4j+s://host.example:7687") == "neo4j+s://host.example:7687"


def test_browser_url_defaults_to_aura_console():
    url = neo.browser_url_for("retail-2@v1")
    assert "console.neo4j.io" in url
