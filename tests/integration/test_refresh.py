"""Scheduled refresh: the data moves on, so a live ontology is re-checked.

When the data has not changed nothing happens. When it has, the ontology is
rebuilt into a new draft and the reviewer who certified it is asked to look; if
only the numbers moved (no definition did) and the owner allowed it, the new
version goes live by itself, carrying the original certification.
"""

from __future__ import annotations

import sqlite3
import time

import pytest

from ontology import lifecycle as lc
from ontology import refresh
from ontology import registry as reg
from tests.integration.test_lifecycle import CREATOR, REVIEWER, built  # noqa: F401  (fixture)


def _go_live(layer, oid):
    lc.submit_for_review(layer.graph, oid, CREATOR, REVIEWER, "please certify")
    lc.certify(layer.graph, oid, REVIEWER, "ok", acknowledge_conflicts=True)
    return lc.publish(layer, oid, REVIEWER, "v1")


def _more_rows(layer, oid, n=30, status=None):
    """Add rows that keep the same shape as the fixture (alternating status,
    varied amounts), so the data grows without changing what any column *means*
    - a true volume-only change."""
    origin = reg.get(layer.graph, oid)["sources"][0]
    path = layer.graph.sql("SELECT origin FROM sources WHERE source_id = ?", [origin["source_id"]])[0][0]
    db = sqlite3.connect(path)
    db.executemany("insert into sale values(?,?,?,?)",
                   [(10_000 + i, 2.5 * (i + 1), status or ["open", "paid"][i % 2], i % 40 + 1)
                    for i in range(n)])
    db.commit()
    db.close()


def test_the_schedule_is_stored_and_validated(built):
    layer, oid = built
    _go_live(layer, oid)
    assert refresh.get(layer.graph, oid)["every_hours"] is None
    out = refresh.set_schedule(layer.graph, oid, every_hours=24, policy="notify", by=CREATOR)
    assert out["every_hours"] == 24 and out["policy"] == "notify"
    assert refresh.get(layer.graph, oid)["every_hours"] == 24
    for bad in ({"every_hours": 0}, {"every_hours": -3}, {"every_hours": 24 * 400},
                {"every_hours": 12, "policy": "yolo"}):
        with pytest.raises(ValueError):
            refresh.set_schedule(layer.graph, oid, by=CREATOR, **{"policy": "notify", **bad})
    refresh.set_schedule(layer.graph, oid, every_hours=None, policy="off", by=CREATOR)
    assert refresh.get(layer.graph, oid)["every_hours"] is None


def test_only_someone_who_works_on_it_sets_the_schedule(built):
    layer, oid = built
    _go_live(layer, oid)
    with pytest.raises(PermissionError):
        refresh.set_schedule(layer.graph, oid, every_hours=24, policy="notify", by="someone@else.com")


def test_unchanged_data_does_nothing(built):
    layer, oid = built
    _go_live(layer, oid)
    out = refresh.refresh(layer, oid, by="scheduler")
    assert out["changed"] is False and out["action"] == "none"
    assert [v["version"] for v in reg.published_versions(layer.graph, oid)] == [1]
    assert lc.status(layer.graph, oid, CREATOR)["status"] == "published"
    assert refresh.get(layer.graph, oid)["last_check_at"]


def test_changed_data_with_a_reviewer_goes_back_to_that_reviewer(built):
    layer, oid = built
    _go_live(layer, oid)
    _more_rows(layer, oid)
    out = refresh.refresh(layer, oid, by="scheduler", policy="notify")
    assert out["changed"] is True and out["action"] == "sent_for_review"
    st = lc.status(layer.graph, oid, REVIEWER)
    assert st["status"] == "in_review" and st["assigned_to"] == REVIEWER
    assert st["live_version"] == 1                           # agents still read v1
    assert [v["version"] for v in reg.published_versions(layer.graph, oid)] == [1]
    inbox = lc.inbox(layer.graph, REVIEWER)
    assert [i["id"] for i in inbox["to_review"]] == [oid]
    assert "data changed" in inbox["to_review"][0]["note"].lower()
    # the same data is not re-submitted on the next tick
    again = refresh.refresh(layer, oid, by="scheduler", policy="notify")
    assert again["action"] in ("none", "already_waiting")


def test_changed_data_with_no_reviewer_stays_a_draft_for_the_owner(built):
    layer, oid = built
    lc.certify(layer.graph, oid, CREATOR, "me")              # self-certified, nobody assigned
    lc.publish(layer, oid, CREATOR, "v1")
    _more_rows(layer, oid)
    out = refresh.refresh(layer, oid, by="scheduler", policy="notify")
    assert out["action"] == "draft_for_owner"
    st = lc.status(layer.graph, oid, CREATOR)
    assert st["status"] == "draft" and st["live_version"] == 1
    assert "data changed" in (refresh.get(layer.graph, oid)["last_result"]["summary"]).lower()


def test_auto_republishes_when_only_the_numbers_moved(built):
    layer, oid = built
    _go_live(layer, oid)
    # the data's volume changes, but no definition does: counts in a description
    # (e.g. "120 records") are not a change to what the ontology says
    _more_rows(layer, oid)
    out = refresh.refresh(layer, oid, by="scheduler", policy="auto")
    assert out["changed"] is True
    if out["action"] != "republished":
        pytest.fail(f"expected an automatic re-publish, got {out}")
    assert [v["version"] for v in reg.published_versions(layer.graph, oid)] == [1, 2]
    st = lc.status(layer.graph, oid, REVIEWER)
    assert st["status"] == "published" and st["live_version"] == 2
    assert st["certified_by"] == REVIEWER                    # the original certification carries over
    meta = reg.version(layer.graph, oid, 2)["meta"]
    assert meta["refresh"] is True and meta["certified_by"] == REVIEWER
    # and the new version knows the data it was made from
    assert lc.health(layer.graph, oid)["state"] == "current"


def test_auto_never_publishes_a_real_definition_change(built):
    layer, oid = built
    _go_live(layer, oid)
    # a person adds a definition after publishing: that is a draft, not a refresh
    reg.put(layer.graph, oid, "note", "extra", {"text": "a new definition"}, fact=True)
    reg.decide(layer.graph, oid, "note", "extra", "approved", by=CREATOR)
    _more_rows(layer, oid)
    out = refresh.refresh(layer, oid, by="scheduler", policy="auto")
    assert out["action"] != "republished"
    assert [v["version"] for v in reg.published_versions(layer.graph, oid)] == [1]
    assert "note extra" in out["changed_keys"]               # and it says which definition


def test_tick_runs_only_what_is_due(built):
    layer, oid = built
    _go_live(layer, oid)
    refresh.set_schedule(layer.graph, oid, every_hours=24, policy="notify", by=CREATOR)
    first = refresh.tick(layer)
    assert [r["ontology"] for r in first] == [oid]           # never checked: due now
    assert refresh.tick(layer) == []                          # checked a moment ago: not due
    now = time.time() + 25 * 3600
    assert [r["ontology"] for r in refresh.tick(layer, now=now)] == [oid]   # a day later: due


def test_tick_skips_unscheduled_and_unpublished(built):
    layer, oid = built
    assert refresh.tick(layer) == []                          # a draft with no schedule
    refresh.set_schedule(layer.graph, oid, every_hours=1, policy="notify", by=CREATOR)
    assert refresh.tick(layer) == []                          # scheduled but never published


def test_a_source_that_cannot_be_read_is_reported_not_fatal(built, tmp_path):
    layer, oid = built
    _go_live(layer, oid)
    origin = layer.graph.sql("SELECT origin FROM sources")[0][0]
    import os
    os.replace(origin, str(tmp_path / "moved.db"))
    out = refresh.refresh(layer, oid, by="scheduler")
    assert out["action"] == "error" and "shop" in out["error"]
    assert lc.status(layer.graph, oid, CREATOR)["status"] == "published"      # still live
    assert refresh.get(layer.graph, oid)["last_result"]["action"] == "error"


def test_a_source_that_is_only_partly_readable_stops_the_refresh(built, monkeypatch):
    """A file that could not be read is skipped by the loader with a warning. A
    refresh built on that would quietly drop a whole thing from the ontology, so
    it must stop and say which file instead."""
    layer, oid = built
    _go_live(layer, oid)
    real = layer.add_source

    def partly(origin, source=None, **kw):
        out = real(origin, source=source, **kw)
        return {**out, "warnings": ["skipped devices.csv: could not detect the CSV dialect"]}
    monkeypatch.setattr(layer, "add_source", partly)
    _more_rows(layer, oid)
    out = refresh.refresh(layer, oid, by="scheduler", policy="auto")
    assert out["action"] == "error" and "devices.csv" in out["error"]
    assert lc.status(layer.graph, oid, CREATOR)["status"] == "published"
    assert [v["version"] for v in reg.published_versions(layer.graph, oid)] == [1]
