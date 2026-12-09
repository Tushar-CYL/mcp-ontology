"""Unit tests for governed business Actions (deny / approval / apply)."""

from knowledge import actions as act


def test_catalogue_covers_three_industries():
    for industry in ("cpg", "pharma", "retail"):
        rows = act.catalogue(industry)
        assert len(rows) >= 6
        assert all(a["id"] and a["runners"] and isinstance(a["rules"], list) for a in rows)


def test_canonical_industry():
    assert act.canonical_industry("cpg_personal_care") == "cpg"
    assert act.canonical_industry("Pharma / Life Sciences") == "pharma"
    assert act.canonical_industry("retail") == "retail"


def test_deny_already_approved_formula():
    action = act.get_action("cpg", "approve_formula")
    verdict = act.evaluate_rules(action, {"status": "Approved"})
    assert verdict["outcome"] == "denied"
    assert "already approved" in verdict["message"].lower()
    assert any(t["fired"] and t["effect"] == "deny" for t in verdict["trace"])


def test_approval_for_formula_in_trial():
    action = act.get_action("cpg", "approve_formula")
    verdict = act.evaluate_rules(action, {"status": "In Trial"})
    assert verdict["outcome"] == "needs_approval"
    assert verdict["needed_role"] == "plant_manager"


def test_allowed_draft_formula():
    action = act.get_action("cpg", "approve_formula")
    verdict = act.evaluate_rules(action, {"status": "Draft"})
    assert verdict["outcome"] == "allowed"
    assert verdict["set"]["status"] == "Approved"


def test_supplier_high_risk_needs_plant_manager():
    action = act.get_action("cpg", "approve_supplier")
    verdict = act.evaluate_rules(action, {"approved": "N", "risk_rating": "High"})
    assert verdict["outcome"] == "needs_approval"
    assert verdict["needed_role"] == "plant_manager"


def test_submit_trial_only_draft():
    action = act.get_action("cpg", "submit_formula_for_trial")
    assert act.evaluate_rules(action, {"status": "Approved"})["outcome"] == "denied"
    assert act.evaluate_rules(action, {"status": "Draft"})["outcome"] == "allowed"


def test_pharma_gmp_hold_needs_medical():
    action = act.get_action("pharma", "release_gmp_batch")
    verdict = act.evaluate_rules(action, {"disposition": "On Hold"})
    assert verdict["outcome"] == "needs_approval"
    assert verdict["needed_role"] == "medical"


def test_retail_deep_discount_needs_finance():
    action = act.get_action("retail", "release_promotion")
    verdict = act.evaluate_rules(action, {"status": "Scheduled", "discount_pct": 35})
    assert verdict["outcome"] == "needs_approval"
    assert verdict["needed_role"] == "finance"


def test_or_clause_scaled_up():
    action = act.get_action("cpg", "approve_formula")
    verdict = act.evaluate_rules(action, {"status": "Scaled Up"})
    assert verdict["outcome"] == "denied"


def test_match_prefers_formula_table_over_ingredient():
    view = {
        "things": [
            {"name": "Formula Ingredient", "key": "FormulaIngredient",
             "tables": ["cpg.formula_ingredient"]},
            {"name": "Product Formula", "key": "Formula",
             "tables": ["cpg.formula"]},
        ]
    }
    hit = act._match_thing(view, "formula")
    assert hit is not None
    assert hit["name"] == "Product Formula"
