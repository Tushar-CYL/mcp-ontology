"""Draft -> in review -> certified -> published: who may do what, from which
state, and what agents can see at each point."""

from __future__ import annotations

import sqlite3

import pytest

from api.service import MiddleLayer
from ontology import lifecycle as lc
from ontology import registry as reg
from ontology import simple

CREATOR = "creator@acme.com"
REVIEWER = "expert@acme.com"
STRANGER = "someone@else.com"


def _shop(path):
    db = sqlite3.connect(path)
    db.executescript("""
        create table customer(customer_id integer primary key, name text, segment text);
        create table sale(sale_id integer primary key, amount real, status text,
                          customer_id integer references customer(customer_id));""")
    db.executemany("insert into customer values(?,?,?)",
                   [(i, f"C{i}", ["SMB", "Ent"][i % 2]) for i in range(1, 41)])
    db.executemany("insert into sale values(?,?,?,?)",
                   [(i, 2.5 * i, ["open", "paid"][i % 2], i % 40 + 1) for i in range(1, 121)])
    db.commit()
    db.close()
    return path


@pytest.fixture
def built(tmp_path):
    """An ontology built the way the app builds one (the lifecycle in charge)."""
    layer = MiddleLayer(str(tmp_path / "g.duckdb"))
    layer.add_source(str(_shop(tmp_path / "shop.db")), source="shop")
    token = simple.MANAGED.set(True)
    try:
        oid = simple.create_and_build(layer, "Shop", ["shop"], client=None,
                                      owner_email=CREATOR)["ontology"]
        yield layer, oid
    finally:
        simple.MANAGED.reset(token)
        layer.graph.close()


def _mcp_pick(layer, ref):
    from api.mcp_server import _ontology
    return _ontology(layer, {"ontology": ref}, None)


# ------------------------------------------------------------ the draft
def test_a_build_inside_the_app_is_a_draft_that_agents_cannot_see(built):
    layer, oid = built
    st = lc.status(layer.graph, oid, CREATOR)
    assert st["status"] == "draft" and st["live_version"] is None
    assert reg.published_versions(layer.graph, oid) == []
    with pytest.raises(KeyError):
        reg.version(layer.graph, oid)                   # nothing live
    assert reg.latest_snapshot(layer.graph, oid)["version"] == 0   # the working copy
    with pytest.raises(ValueError, match="not published yet"):
        _mcp_pick(layer, oid)                           # agents are told plainly


def test_the_creator_can_still_explore_the_draft(built):
    layer, oid = built
    view = simple.view(layer.graph, oid)                # the working copy
    assert view["things"], "a draft must be fully explorable while it is worked on"


# ------------------------------------------------------- review and access
def test_submitting_names_a_reviewer_and_gives_them_access(built):
    layer, oid = built
    with pytest.raises(lc.LifecycleError):
        lc.submit_for_review(layer.graph, oid, CREATOR, "not-an-email")
    with pytest.raises(lc.LifecycleError):
        lc.submit_for_review(layer.graph, oid, CREATOR, CREATOR)     # not yourself
    with pytest.raises(lc.NotAllowed):
        lc.submit_for_review(layer.graph, oid, STRANGER, REVIEWER)   # not your ontology
    st = lc.submit_for_review(layer.graph, oid, CREATOR, REVIEWER, "please check the links")
    assert st["status"] == "in_review" and st["assigned_to"] == REVIEWER
    assert st["review_note"] == "please check the links"
    # The reviewer can now open it and sees it in their list; a stranger cannot.
    reg.require_access(layer.graph, oid, REVIEWER)
    assert oid in {o["id"] for o in reg.list_ontologies(layer.graph, owner_email=REVIEWER)}
    with pytest.raises(KeyError):
        reg.require_access(layer.graph, oid, STRANGER)
    assert lc.status(layer.graph, oid, REVIEWER)["allowed"] == ["certify", "request_changes"]


def test_the_reviewer_can_send_it_back_and_the_creator_resubmits(built):
    layer, oid = built
    lc.submit_for_review(layer.graph, oid, CREATOR, REVIEWER)
    with pytest.raises(lc.NotAllowed):
        lc.request_changes(layer.graph, oid, CREATOR, "no")          # only the reviewer
    with pytest.raises(lc.LifecycleError):
        lc.request_changes(layer.graph, oid, REVIEWER, "  ")         # a reason is required
    st = lc.request_changes(layer.graph, oid, REVIEWER, "Segment needs a clearer meaning")
    assert st["status"] == "changes_requested"
    assert st["review_note"] == "Segment needs a clearer meaning"
    assert "submit" in lc.status(layer.graph, oid, CREATOR)["allowed"]
    assert lc.submit_for_review(layer.graph, oid, CREATOR, REVIEWER)["status"] == "in_review"


# ------------------------------------------------- certify and publish
def test_only_the_assigned_reviewer_certifies_and_only_certified_publishes(built):
    layer, oid = built
    lc.submit_for_review(layer.graph, oid, CREATOR, REVIEWER)
    for impostor in (CREATOR, STRANGER):
        with pytest.raises(lc.NotAllowed):
            lc.certify(layer.graph, oid, impostor)
    with pytest.raises(lc.LifecycleError, match="only a certified ontology"):
        lc.publish(layer, oid, CREATOR)                              # not certified yet

    st = lc.certify(layer.graph, oid, REVIEWER, "Reviewed with the sales team")
    assert st["status"] == "certified" and st["certified_by"] == REVIEWER
    assert st["cert_mode"] == "reviewer"

    out = lc.publish(layer, oid, CREATOR, "first release")
    assert out["status"] == "published" and out["version"] == 1
    assert out["ref"] == f"{oid}@v1" and out["live_ref"] == f"{oid}@v1"
    frozen = reg.version(layer.graph, oid)                           # latest published
    assert frozen["state"] == "published"
    assert frozen["meta"]["certified_by"] == REVIEWER
    assert frozen["meta"]["sources"][0]["source_id"] == "shop"       # what the data was


def test_agents_see_it_only_once_published_and_can_pin_a_version(built):
    layer, oid = built
    lc.submit_for_review(layer.graph, oid, CREATOR, REVIEWER)
    lc.certify(layer.graph, oid, REVIEWER)
    with pytest.raises(ValueError, match="not published yet"):
        _mcp_pick(layer, oid)                                        # certified, not live
    lc.publish(layer, oid, REVIEWER)
    assert _mcp_pick(layer, oid) == (oid, None)                      # the live version
    assert _mcp_pick(layer, f"{oid}@v1") == (oid, 1)                 # pinned
    with pytest.raises(ValueError, match="not published"):
        _mcp_pick(layer, f"{oid}@v9")


def test_a_creator_may_certify_their_own_when_no_reviewer_is_assigned(built):
    layer, oid = built
    with pytest.raises(lc.NotAllowed):
        lc.certify(layer.graph, oid, STRANGER)               # not theirs to certify
    st = lc.certify(layer.graph, oid, CREATOR, "solo work")
    assert st["status"] == "certified" and st["cert_mode"] == "self"   # marked self-certified
    assert lc.publish(layer, oid, CREATOR)["version"] == 1


def test_open_conflicts_block_certification_unless_acknowledged(built, monkeypatch):
    layer, oid = built
    real = simple.view

    def with_conflicts(*a, **k):
        v = real(*a, **k)
        v["summary"]["checks"] = {"verified": 5, "conflict": 2, "unchecked": 0}
        return v
    monkeypatch.setattr(simple, "view", with_conflicts)
    with pytest.raises(lc.LifecycleError, match="2 field"):
        lc.certify(layer.graph, oid, CREATOR)
    st = lc.certify(layer.graph, oid, CREATOR, "known gaps", acknowledge_conflicts=True)
    assert st["status"] == "certified" and "acknowledged 2" in st["certify_note"]


# ------------------------------------------- update: a new draft, live stays
def test_editing_a_published_ontology_starts_a_new_draft_and_the_live_one_stays(built):
    layer, oid = built
    lc.certify(layer.graph, oid, CREATOR)
    lc.publish(layer, oid, CREATOR)
    assert lc.status(layer.graph, oid, CREATOR)["status"] == "published"

    reg.put(layer.graph, oid, "note", "extra", {"text": "a new definition"}, fact=True)
    reg.decide(layer.graph, oid, "note", "extra", "approved", by=CREATOR)
    st = lc.status(layer.graph, oid, CREATOR)
    assert st["status"] == "draft" and st["live_version"] == 1
    assert st["changes_since_live"]["total"] >= 1
    assert "Agents keep using v1" in st["note"]
    assert reg.version(layer.graph, oid)["version"] == 1             # agents still see v1

    lc.certify(layer.graph, oid, CREATOR)
    out = lc.publish(layer, oid, CREATOR)
    assert out["version"] == 2                                       # 1, 2 - no gaps
    assert reg.version(layer.graph, oid, 2)["meta"]["previous_version"] == 1
    assert reg.version(layer.graph, oid, 1)["state"] == "published"  # v1 kept, can be pinned


def test_a_certificate_does_not_cover_later_edits(built):
    layer, oid = built
    lc.certify(layer.graph, oid, CREATOR)
    reg.put(layer.graph, oid, "note", "late", {"text": "added after sign-off"}, fact=True)
    reg.decide(layer.graph, oid, "note", "late", "approved", by=CREATOR)
    st = lc.status(layer.graph, oid, CREATOR)
    assert st["status"] == "draft" and "certified" in st["note"]
    with pytest.raises(lc.LifecycleError):
        lc.publish(layer, oid, CREATOR)


# ------------------------------------------------------------ the history
def test_every_step_is_in_the_history(built):
    layer, oid = built
    lc.submit_for_review(layer.graph, oid, CREATOR, REVIEWER, "go")
    lc.certify(layer.graph, oid, REVIEWER, "ok")
    lc.publish(layer, oid, REVIEWER)
    steps = [(e["decision"], e["by"]) for e in lc.history(layer.graph, oid)]
    assert ("submitted", CREATOR) in steps and ("certified", REVIEWER) in steps
    assert any(d == "published" for d, _ in steps)


def test_the_ref_helpers():
    assert lc.ref("pharma", 3) == "pharma@v3" and lc.ref("pharma", None) == "pharma"
    assert lc.parse_ref("pharma@v3") == ("pharma", 3)
    assert lc.parse_ref("pharma") == ("pharma", None)
    assert lc.parse_ref("pharma@V12") == ("pharma", 12)


# ------------------------------------------ what was already live stays live
def test_ontologies_published_before_the_lifecycle_stay_live(tmp_path):
    layer = MiddleLayer(str(tmp_path / "g.duckdb"))
    layer.add_source(str(_shop(tmp_path / "shop.db")), source="shop")
    try:
        # library behaviour (not inside the app): the build publishes straight away
        oid = simple.create_and_build(layer, "Old", ["shop"], client=None,
                                      owner_email=CREATOR)["ontology"]
        st = lc.status(layer.graph, oid, CREATOR)
        assert st["status"] == "published" and st["live_version"] == 1
        assert reg.published_versions(layer.graph, oid)
        assert _mcp_pick(layer, oid) == (oid, None)
    finally:
        layer.graph.close()


def test_publishing_at_the_same_moment_gets_distinct_version_numbers(built):
    """Two publishes racing must not take the same number."""
    import concurrent.futures as cf
    layer, oid = built

    def publish(i):
        return reg.publish(layer.graph, oid, by=CREATOR, notes=f"race {i}")["version"]
    with cf.ThreadPoolExecutor(6) as pool:
        numbers = sorted(pool.map(publish, range(6)))
    assert numbers == [1, 2, 3, 4, 5, 6]
    assert [v["version"] for v in reg.published_versions(layer.graph, oid)] == numbers
