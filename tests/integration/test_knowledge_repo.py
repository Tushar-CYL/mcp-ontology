"""The reference terminology repository: a governed, well-formed set of CPG
concepts that ontology generation can match a discovered thing against, attach
an approved definition, and mark as standard knowledge rather than an AI guess."""

from __future__ import annotations

import pytest

from knowledge import repository as repo

REQUIRED_IDS = {
    "cpg.product", "cpg.brand", "cpg.category", "cpg.formula", "cpg.ingredient",
    "cpg.formula_ingredient", "cpg.raw_material", "cpg.supplier", "cpg.specification",
    "cpg.trial", "cpg.trial_result", "cpg.packaging_component", "cpg.claim",
    "cpg.plant", "cpg.production_order", "cpg.batch", "cpg.quality_check",
}


@pytest.fixture(scope="module")
def cpg():
    return repo.load("cpg_personal_care")


def test_it_loads_and_covers_the_cpg_things(cpg):
    ids = {c.id for c in cpg.all()}
    assert REQUIRED_IDS <= ids
    assert cpg.domain == "CPG" and cpg.subdomain == "Formulation Development"
    assert cpg.version >= 1


def test_every_concept_is_well_formed_and_approved_standard(cpg):
    for c in cpg.all():
        assert c.id and c.term and c.definition
        assert c.definition[0].isupper() and c.definition.endswith(".")
        assert c.owner
        assert c.source == "standard" and c.status == "approved"


def test_relationships_only_point_at_concepts_that_exist(cpg):
    ids = {c.id for c in cpg.all()}
    for c in cpg.all():
        for rel in c.relationships:
            assert rel["predicate"] and rel["target"] in ids, (c.id, rel)
    # a known relationship resolves both ways
    resolved = {(p, t.id) for p, t in cpg.related("cpg.formula")}
    assert ("belongs_to", "cpg.product") in resolved
    assert ("contains", "cpg.ingredient") in resolved


def test_match_resolves_terms_synonyms_case_and_plurals(cpg):
    assert cpg.match("Formula").id == "cpg.formula"
    assert cpg.match("formulation").id == "cpg.formula"          # synonym
    assert cpg.match("recipe").id == "cpg.formula"               # synonym
    assert cpg.match("SKU").id == "cpg.product"                  # synonym, upper
    assert cpg.match("Suppliers").id == "cpg.supplier"           # plural
    assert cpg.match("Raw Material").id == "cpg.raw_material"    # two words
    assert cpg.match("quality control").id == "cpg.quality_check"
    assert cpg.match("something unknown") is None


def test_a_synonym_never_hijacks_another_concepts_preferred_term(cpg):
    # Every preferred term must resolve to its own concept, not a synonym match.
    for c in cpg.all():
        assert cpg.match(c.term).id == c.id


def test_search_and_subdomain_filters(cpg):
    hits = {c.id for c in cpg.search("recipe")}
    assert "cpg.formula" in hits
    assert {c.id for c in cpg.by_subdomain("Formulation Development")} == {c.id for c in cpg.all()}
    assert cpg.by_subdomain("nope") == []


def test_available_lists_the_shipped_repositories():
    assert "cpg_personal_care" in repo.available()
