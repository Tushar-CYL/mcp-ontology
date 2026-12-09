"""Publishing and versioning: only approved, validated knowledge is frozen as a
numbered version; prior versions are kept; a diff compares two versions."""

from __future__ import annotations

import pytest

from api.service import MiddleLayer
from knowledge import domain, process, publish, store

REPO = "cpg_personal_care"


@pytest.fixture
def graph(tmp_path):
    g = MiddleLayer(str(tmp_path / "g.duckdb")).graph
    domain.seed(g)
    process.seed(g)
    return g


def test_publish_freezes_approved_items_and_marks_them_published(graph):
    v = publish.publish(graph, REPO, by="lead", notes="first release")
    assert v["version"] == 1 and len(v["items"]) == 26          # 17 domain + 9 process
    # the live items are now Published
    assert all(i["approval_status"] == "Published"
               for i in store.items(graph, repo=REPO))


def test_versions_are_listed_and_retrievable(graph):
    publish.publish(graph, REPO, by="lead")
    vs = publish.versions(graph, REPO)
    assert len(vs) == 1 and vs[0]["version"] == 1 and vs[0]["items"] == 26
    assert publish.version(graph, REPO)["version"] == 1          # latest


def test_publish_refuses_when_validation_has_errors(graph):
    domain.create(graph, REPO, "cpg.bad", term="Bad", status="Approved",
                  relationships=[{"predicate": "belongs_to", "target": "cpg.ghost"}])
    with pytest.raises(store.KnowledgeError, match="validation"):
        publish.publish(graph, REPO, by="lead")


def test_publish_refuses_when_nothing_is_approved(tmp_path):
    g = MiddleLayer(str(tmp_path / "x.duckdb")).graph
    store.create(g, "fresh", "DOMAIN", "a", payload={"term": "A", "definition": "d"},
                 provenance=["HUMAN_CURATED"], status="Draft")
    with pytest.raises(store.KnowledgeError, match="nothing is approved"):
        publish.publish(g, "fresh", by="lead")


def test_diff_reports_added_and_changed_between_versions(graph):
    publish.publish(graph, REPO, by="lead")                      # v1
    # change an existing concept (reopens -> re-approve) and add a new one
    domain.update(graph, REPO, "cpg.brand", by="asha", definition="A revised brand meaning.")
    domain.set_status(graph, REPO, "cpg.brand", "Approved", by="lead")
    domain.create(graph, REPO, "cpg.fragrance", term="Fragrance",
                  definition="A scent system.", status="Approved")
    publish.publish(graph, REPO, by="lead")                      # v2
    d = publish.diff(graph, REPO, 1, 2)
    assert {"layer": "DOMAIN", "id": "cpg.fragrance"} in d["added"]
    assert {"layer": "DOMAIN", "id": "cpg.brand"} in d["changed"]
    assert d["removed"] == []


def test_a_published_version_is_immutable_after_more_edits(graph):
    publish.publish(graph, REPO, by="lead")                      # v1 snapshot
    before = publish.version(graph, REPO, 1)["items"]
    domain.update(graph, REPO, "cpg.brand", by="asha", definition="changed again")
    after = publish.version(graph, REPO, 1)["items"]
    assert before == after                                       # v1 never changes
