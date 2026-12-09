"""The Process ontology layer: the CPG R&D / Formulation flow as governed,
team-editable activities. The flow is a spine with branches and loops (a failed
stability test returns to formulation), not a fixed sequence. Activities carry
typed, directional relationships with confidence, and cross-layer produces/uses
links to Domain concepts."""

from __future__ import annotations

import pytest

from api.service import MiddleLayer
from knowledge import process


@pytest.fixture
def graph(tmp_path):
    return MiddleLayer(str(tmp_path / "g.duckdb")).graph


def test_seed_loads_the_rnd_activities_as_approved(graph):
    out = process.seed(graph)
    assert out["added"] == 9 and out["repo"] == "cpg_personal_care"
    rows = process.activities(graph, "cpg_personal_care")
    assert len(rows) == 9
    assert all(r["approval_status"] == "Approved" for r in rows)
    formulate = process.get(graph, "cpg_personal_care", "proc.formulate")
    assert formulate["payload"]["stage"] == "Formulation"
    assert "cpg.formula" in formulate["payload"]["outputs"]


def test_flow_orders_the_spine_from_brief_to_launch(graph):
    process.seed(graph)
    stages = [a["id"] for a in process.flow(graph)["stages"]]
    assert stages[0] == "proc.brief"
    assert stages[-1] == "proc.launch"
    # formulation comes before the trials, which come before launch
    assert stages.index("proc.formulate") < stages.index("proc.stability")
    assert stages.index("proc.stability") < stages.index("proc.launch")
    assert len(stages) == 9                       # every activity is placed


def test_flow_surfaces_the_rework_loops(graph):
    process.seed(graph)
    loops = process.flow(graph)["loops"]
    # a failed stability test repeats back to formulation
    assert any(l["from"] == "proc.stability" and l["predicate"] == "repeats_to"
               and l["to"] == "proc.formulate" for l in loops)
    # a failed quality release branches back to the pilot batch
    assert any(l["from"] == "proc.quality_release" and l["predicate"] == "branches_to"
               and l["to"] == "proc.pilot_batch" for l in loops)


def test_relationships_are_typed_directional_with_confidence(graph):
    process.seed(graph)
    stability = process.get(graph, "cpg_personal_care", "proc.stability")
    repeats = [r for r in stability["relationships"] if r["predicate"] == "repeats_to"]
    assert repeats and repeats[0]["direction"] == "outgoing"
    assert 0.0 <= repeats[0]["confidence"] <= 1.0


def test_matcher_resolves_activity_name_and_synonym(graph):
    process.seed(graph)
    m = process.matcher(graph)
    assert m.match("Formulation Development")["id"] == "proc.formulate"
    assert m.match("stability trial")["id"] == "proc.stability"   # a synonym


def test_team_can_add_and_approve_an_activity(graph):
    process.seed(graph)
    process.create(graph, "cpg_personal_care", "proc.consumer_test",
                   name="Consumer Test", stage="Validation",
                   definition="Panel test with real consumers.",
                   relationships=[{"predicate": "depends_on", "target": "proc.stability"}],
                   by="asha")
    process.set_status(graph, "cpg_personal_care", "proc.consumer_test", "In Review", by="asha")
    it = process.set_status(graph, "cpg_personal_care", "proc.consumer_test", "Approved", by="lead")
    assert it["approval_status"] == "Approved"
    assert len(process.activities(graph, "cpg_personal_care")) == 10
