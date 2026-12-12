"""Approved same-as pairs stick and collapse identity counts."""

from __future__ import annotations

import duckdb
import pytest

from knowledge_graph import same_as as sa


class _Graph:
    def __init__(self):
        self.con = duckdb.connect(":memory:")
        self.lock = __import__("threading").RLock()

    def sql(self, q, args=None):
        with self.lock:
            if args:
                return self.con.execute(q, args).fetchall()
            return self.con.execute(q).fetchall()


@pytest.fixture
def g():
    return _Graph()


def test_approve_builds_cluster_and_unique_count(g):
    sa.decide(g, "demo", "Person", "diana", "diane", approve=True, decided_by="Asha")
    sa.decide(g, "demo", "Person", "diane", "d.mercer", approve=True, decided_by="Asha")
    cmap = sa.cluster_map(g, "demo", "Person")
    assert cmap["diana"] == cmap["diane"] == cmap["d.mercer"]
    assert sa.unique_count(["diana", "diane", "d.mercer", "other"], cmap) == 2


def test_propose_then_approve(g):
    sa.propose(g, "demo", "Brand", "a1", "a2", method="manual", confidence=0.9)
    proposed = sa.pairs(g, "demo", thing="Brand", status="proposed")
    assert len(proposed) == 1 and proposed[0]["a_key"] == "a1"
    sa.decide(g, "demo", "Brand", "a1", "a2", approve=True)
    assert sa.pairs(g, "demo", thing="Brand", status="proposed") == []
    approved = sa.pairs(g, "demo", thing="Brand", status="approved")
    assert len(approved) == 1
    info = sa.explain(g, "demo", "Brand", "a2")
    assert info["resolved"] is True
    assert set(info["members"]) == {"a1", "a2"}
    assert info["canonical"] == "a1"


def test_reject_keeps_keys_separate(g):
    sa.propose(g, "demo", "Person", "x", "y")
    sa.decide(g, "demo", "Person", "x", "y", approve=False)
    assert sa.cluster_map(g, "demo", "Person") == {}
    assert sa.explain(g, "demo", "Person", "x")["resolved"] is False


def test_overview_counts_estimate(g):
    sa.decide(g, "demo", "Person", "a", "b", approve=True)
    out = sa.overview_counts(g, "demo", {"Person": 100})
    assert out["Person"]["merged_keys"] == 1
    assert out["Person"]["unique_est"] == 99


def test_identical_keys_rejected(g):
    with pytest.raises(ValueError):
        sa.propose(g, "demo", "Person", "same", "same")
