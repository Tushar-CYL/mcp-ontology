"""Validation of a repository's governed knowledge: the seeded CPG foundation
is clean; injected problems (missing provenance, dangling reference, self
reference, duplicate term, circular relationship) are each flagged with the
right severity, and only errors block (ok=False)."""

from __future__ import annotations

import pytest

from api.service import MiddleLayer
from knowledge import domain, process, store, validate

REPO = "cpg_personal_care"


@pytest.fixture
def graph(tmp_path):
    g = MiddleLayer(str(tmp_path / "g.duckdb")).graph
    domain.seed(g)
    process.seed(g)
    return g


def _codes(result):
    return {i["code"] for i in result["issues"]}


def test_the_seeded_foundation_validates_clean(graph):
    result = validate.validate_repo(graph, REPO)
    assert result["ok"] is True, [i for i in result["issues"] if i["severity"] == "error"]
    assert result["counts"]["error"] == 0


def test_missing_provenance_is_an_error(graph):
    # write an item straight to the store with an empty provenance list
    with graph.lock:
        graph.con.execute(
            "UPDATE k_items SET provenance = '[]' WHERE repo = ? AND cid = ?",
            [REPO, "cpg.brand"])
    result = validate.validate_repo(graph, REPO)
    assert result["ok"] is False
    assert "missing_provenance" in _codes(result)


def test_dangling_reference_is_an_error(graph):
    domain.create(graph, REPO, "cpg.widget", term="Widget", status="Approved",
                  relationships=[{"predicate": "belongs_to", "target": "cpg.nonexistent"}])
    result = validate.validate_repo(graph, REPO)
    assert result["ok"] is False
    assert any(i["code"] == "dangling_reference" and i["id"] == "cpg.widget"
               for i in result["issues"])


def test_self_reference_is_an_error(graph):
    domain.create(graph, REPO, "cpg.loop", term="Loop", status="Approved",
                  relationships=[{"predicate": "belongs_to", "target": "cpg.loop"}])
    result = validate.validate_repo(graph, REPO)
    assert "self_reference" in _codes(result) and result["ok"] is False


def test_duplicate_term_is_a_warning_not_an_error(graph):
    domain.create(graph, REPO, "cpg.product_dup", term="Product", status="Approved")
    result = validate.validate_repo(graph, REPO)
    assert "duplicate_term" in _codes(result)
    # a duplicate alone does not block publishing
    assert all(i["severity"] == "warning" for i in result["issues"]
               if i["code"] == "duplicate_term")


def test_missing_definition_is_a_warning(graph):
    domain.create(graph, REPO, "cpg.empty", term="Empty", definition="", status="Approved")
    result = validate.validate_repo(graph, REPO)
    assert any(i["code"] == "missing_definition" and i["id"] == "cpg.empty"
               for i in result["issues"])


def test_circular_relationship_is_flagged(graph):
    domain.create(graph, REPO, "cpg.a", term="A", status="Approved",
                  relationships=[{"predicate": "part_of", "target": "cpg.b"}])
    domain.create(graph, REPO, "cpg.b", term="B", status="Approved",
                  relationships=[{"predicate": "part_of", "target": "cpg.a"}])
    result = validate.validate_repo(graph, REPO)
    assert any(i["code"] == "circular_containment" for i in result["issues"])


def test_intentional_process_loops_are_not_cycles(graph):
    # the seeded process has repeats_to / branches_to loops; they must not flag
    result = validate.validate_repo(graph, REPO, layer="PROCESS")
    assert not any(i["code"].startswith("circular") for i in result["issues"])
