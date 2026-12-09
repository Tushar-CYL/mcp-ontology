"""Industry-model alignment: comparing a built ontology's links to the
repository's expected relationships, counting only relationships whose both ends
exist in the ontology."""

from __future__ import annotations

from knowledge import alignment
from knowledge import repository as kr


def _view(things, links):
    return {"things": [{"name": n} for n in things], "links": links}


def test_present_and_missing_relationships_are_separated():
    repo = kr.load("cpg_personal_care")
    # Formula + Product + Ingredient present; Formula->Product linked, but the
    # 'contains' Formula->Ingredient link is NOT in the data.
    view = _view(
        ["Formula", "Product", "Ingredient"],
        [{"from_thing": "Formula", "to_thing": "Product"}],
    )
    out = alignment.align(view, repo)
    assert out["repository"] == "Formulation Development"
    assert out["repository_key"] == "cpg_personal_care"
    assert out["concepts_matched"] == 3
    assert out["links_expected"] == 2          # formula->product and formula->ingredient
    assert out["links_present"] == 1
    assert out["fit_pct"] == 50
    missing = {m["to"] for m in out["links_missing"]}
    assert missing == {"Ingredient"}
    assert any("contains" in m["text"] for m in out["links_missing"])


def test_a_relationship_with_a_missing_end_is_not_counted():
    repo = kr.load("cpg_personal_care")
    # Only Formula + Ingredient here: Formula->Product can't be expected (no Product).
    view = _view(["Formula", "Ingredient"],
                 [{"from_thing": "Formula", "to_thing": "Ingredient"}])
    out = alignment.align(view, repo)
    assert out["links_expected"] == 1 and out["links_present"] == 1
    assert out["fit_pct"] == 100


def test_link_direction_does_not_matter():
    repo = kr.load("cpg_personal_care")
    view = _view(["Formula", "Product"],
                 [{"from_thing": "Product", "to_thing": "Formula"}])   # reversed
    out = alignment.align(view, repo)
    assert out["links_present"] == 1


def test_nothing_matched_gives_a_null_fit():
    repo = kr.load("cpg_personal_care")
    out = alignment.align(_view(["Spaceship", "Wizard"], []), repo)
    assert out["concepts_matched"] == 0 and out["links_expected"] == 0
    assert out["fit_pct"] is None
