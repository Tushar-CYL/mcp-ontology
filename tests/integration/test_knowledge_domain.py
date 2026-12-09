"""The Domain ontology layer: the embedded CPG concepts become governed,
team-editable knowledge. Seeding is idempotent and preserves a team's edits;
matching recognises a thing by term or synonym; only trusted concepts are used
for recognition by default."""

from __future__ import annotations

import pytest

from api.service import MiddleLayer
from knowledge import domain, store


@pytest.fixture
def graph(tmp_path):
    return MiddleLayer(str(tmp_path / "g.duckdb")).graph


def test_seed_loads_the_seventeen_cpg_concepts_as_approved(graph):
    out = domain.seed(graph)
    assert out["added"] == 17 and out["repo"] == "cpg_personal_care"
    rows = domain.concepts(graph, "cpg_personal_care")
    assert len(rows) == 17
    assert all(r["approval_status"] == "Approved" for r in rows)
    assert all(r["provenance"] == ["PLATFORM_REFERENCE"] for r in rows)
    product = domain.get(graph, "cpg_personal_care", "cpg.product")
    assert product["payload"]["term"] == "Product"
    assert any(rel["predicate"] == "belongs_to" for rel in product["relationships"])


def test_seed_is_idempotent_and_keeps_team_edits(graph):
    domain.seed(graph)
    domain.update(graph, "cpg_personal_care", "cpg.brand", by="asha",
                  definition="Our own brand definition.")
    out = domain.seed(graph)                         # re-seed
    assert out["added"] == 0 and out["skipped"] == 17
    brand = domain.get(graph, "cpg_personal_care", "cpg.brand")
    assert brand["payload"]["definition"] == "Our own brand definition."


def test_ensure_seeded_only_seeds_once(graph):
    domain.ensure_seeded(graph)
    n = len(domain.concepts(graph, "cpg_personal_care"))
    domain.ensure_seeded(graph)
    assert len(domain.concepts(graph, "cpg_personal_care")) == n == 17


def test_matcher_resolves_term_synonym_and_plural(graph):
    domain.seed(graph)
    m = domain.matcher(graph)
    assert m.match("Product")["id"] == "cpg.product"
    assert m.match("SKU")["id"] == "cpg.product"          # a synonym
    assert m.match("suppliers")["id"] == "cpg.supplier"   # plural, lower-case


def test_matcher_uses_only_trusted_concepts_by_default(graph):
    domain.seed(graph)
    domain.create(graph, "cpg_personal_care", "cpg.fragrance", term="Fragrance",
                  definition="A scent system.", status="Draft")
    assert domain.matcher(graph).match("Fragrance") is None          # draft excluded
    assert domain.matcher(graph, trusted_only=False).match("Fragrance")["id"] == "cpg.fragrance"


def test_create_update_and_approve_a_new_concept(graph):
    domain.seed(graph)
    domain.create(graph, "cpg_personal_care", "cpg.fragrance", term="Fragrance",
                  definition="A scent system.", by="asha")
    domain.set_status(graph, "cpg_personal_care", "cpg.fragrance", "In Review", by="asha")
    it = domain.set_status(graph, "cpg_personal_care", "cpg.fragrance", "Approved", by="lead")
    assert it["approval_status"] == "Approved"
    assert domain.matcher(graph).match("Fragrance")["id"] == "cpg.fragrance"
