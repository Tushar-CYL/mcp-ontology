"""The three shipped value chains: CPG, Pharma, Retail."""

from knowledge import chains
from knowledge import repository as kr


def test_three_industries_are_offered_and_process_files_are_not():
    names = kr.available()
    assert {"cpg", "pharma", "retail", "cpg_personal_care"} <= set(names)
    assert all(not n.endswith("_process") for n in names)


def test_cpg_chain_has_the_eight_towers_and_nineteen_areas():
    meta, concepts = chains.domain_seed("cpg")
    assert meta["subdomain"] == "CPG / FMCG"
    stages = [c for c in concepts if c["kind"] == "stage"]
    areas = [c for c in concepts if c["kind"] == "area"]
    entities = [c for c in concepts if c["kind"] == "entity"]
    assert len(stages) == 8
    assert len(areas) == 19
    assert any(c["term"] == "Brand" for c in entities)
    assert kr.load("cpg").match("Formula").id == "cpg.entity.formula"


def test_pharma_and_retail_cover_their_boards():
    _, pharma = chains.domain_seed("pharma")
    _, retail = chains.domain_seed("retail")
    assert len([c for c in pharma if c["kind"] == "stage"]) == 9
    assert len([c for c in retail if c["kind"] == "stage"]) == 8
    assert any(c["term"] == "Pharmacovigilance" for c in pharma)
    assert any(c["term"] == "Customer 360" for c in retail)


def test_seeded_cpg_flow_walks_the_chain(tmp_path):
    from api.service import MiddleLayer
    from knowledge import domain, process
    graph = MiddleLayer(str(tmp_path / "g.duckdb")).graph
    domain.seed(graph, "cpg")
    process.seed(graph, "cpg")
    walked = process.flow(graph, "cpg")["stages"]
    assert len(walked) == 8
    assert walked[0]["payload"]["name"] == "Understand Consumer & Market"
    assert walked[-1]["payload"]["name"] == "Run the Enterprise"
    assert walked[0]["payload"]["order"] == 1


def test_process_is_the_same_stages_in_one_line():
    _, activities = chains.process_seed("cpg")
    assert [a["name"] for a in activities][0] == "Understand Consumer & Market"
    assert [a["name"] for a in activities][-1] == "Run the Enterprise"
    assert activities[-1]["relationships"] == []
    assert activities[0]["relationships"][0]["target"] == activities[1]["id"]
    assert len(activities) == 8
