"""Business-document ingestion: pull terms/synonyms/definitions out of a
customer's .txt / .csv / .xlsx / .docx and stage them as Draft proposals in the
governed store, tagged CUSTOMER_PROVIDED and with the source document. Nothing
is trusted until a person approves it; an existing concept is never overwritten
by an upload; PDFs and unknown types are refused honestly."""

from __future__ import annotations

import zipfile

import pytest

from api.service import MiddleLayer
from knowledge import ingest, store

REPO = "acme_personal_care"


@pytest.fixture
def graph(tmp_path):
    return MiddleLayer(str(tmp_path / "g.duckdb")).graph


def _docx(path, paragraphs):
    body = "".join(f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in paragraphs)
    xml = ("<?xml version='1.0' encoding='UTF-8'?>"
           "<w:document xmlns:w='http://schemas.openxmlformats.org/wordprocessingml/2006/main'>"
           f"<w:body>{body}</w:body></w:document>")
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", xml)
    return path


def _xlsx(path, rows):
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    for row in rows:
        ws.append(row)
    wb.save(path)
    return path


# ---------------------------------------------------------------- extraction
def test_extract_terms_from_a_plain_glossary(tmp_path):
    f = tmp_path / "glossary.txt"
    f.write_text("# notes\nFormula (recipe): Our locked master recipe.\n"
                 "Supplier | vendor, partner | An approved vendor.\n", encoding="utf-8")
    terms = {t["term"]: t for t in ingest.extract_terms(f)}
    assert set(terms) == {"Formula", "Supplier"}
    assert "recipe" in terms["Formula"]["synonyms"]
    assert terms["Supplier"]["synonyms"] == ["vendor", "partner"]


def test_extract_terms_from_docx(tmp_path):
    f = _docx(tmp_path / "spec.docx",
              ["Batch: A single production run of a formula.",
               "Claim (label claim): A stated product benefit."])
    terms = {t["term"]: t for t in ingest.extract_terms(f)}
    assert set(terms) == {"Batch", "Claim"}
    assert "label claim" in terms["Claim"]["synonyms"]


def test_extract_terms_from_csv_with_a_header(tmp_path):
    f = tmp_path / "terms.csv"
    f.write_text("Term,Definition,Synonyms\n"
                 "Stability Test,A shelf-life trial,ageing test\n"
                 "Fill Weight,The target net weight,\n", encoding="utf-8")
    terms = {t["term"]: t for t in ingest.extract_terms(f)}
    assert set(terms) == {"Stability Test", "Fill Weight"}
    assert terms["Stability Test"]["synonyms"] == ["ageing test"]
    assert terms["Fill Weight"]["definition"].startswith("The target")


def test_extract_terms_from_xlsx(tmp_path):
    f = _xlsx(tmp_path / "terms.xlsx",
              [["name", "meaning"], ["Viscosity", "How thick the product is"],
               ["pH", "Acidity of the formula"]])
    terms = {t["term"]: t for t in ingest.extract_terms(f)}
    assert set(terms) == {"Viscosity", "pH"}


# ---------------------------------------------------------------- ingestion
def test_ingest_stages_drafts_with_provenance_and_document(graph, tmp_path):
    f = tmp_path / "glossary.txt"
    f.write_text("Formula (recipe): Our locked master recipe.\n"
                 "Supplier: An approved vendor.\n", encoding="utf-8")
    out = ingest.ingest(graph, REPO, f, by="asha")
    assert out["added"] == 2 and out["document"] == "glossary.txt"
    item = store.get(graph, REPO, "DOMAIN", "doc.formula")
    assert item["approval_status"] == "Draft"
    assert item["provenance"] == ["CUSTOMER_PROVIDED"]
    assert item["payload"]["source_document"] == "glossary.txt"
    assert item["created_by"] == "asha"


def test_ingested_drafts_are_not_used_until_approved(graph, tmp_path):
    f = tmp_path / "g.txt"
    f.write_text("Formula: Our recipe.\n", encoding="utf-8")
    ingest.ingest(graph, REPO, f, by="asha")
    # a draft is not trusted knowledge
    trusted = store.items(graph, repo=REPO, layer="DOMAIN", status="Approved")
    assert trusted == []
    # the review lifecycle promotes it
    store.set_status(graph, REPO, "DOMAIN", "doc.formula", "In Review", by="asha")
    it = store.set_status(graph, REPO, "DOMAIN", "doc.formula", "Approved", by="lead")
    assert it["approval_status"] == "Approved"


def test_ingest_never_overwrites_an_existing_concept(graph, tmp_path):
    store.create(graph, REPO, "DOMAIN", "doc.formula",
                 payload={"term": "Formula", "definition": "the approved one"},
                 status="Approved", by="lead")
    f = tmp_path / "g.txt"
    f.write_text("Formula: A different uploaded meaning.\n", encoding="utf-8")
    out = ingest.ingest(graph, REPO, f)
    assert out["added"] == 0 and out["existing"] == 1
    assert store.get(graph, REPO, "DOMAIN", "doc.formula")["payload"]["definition"] == "the approved one"


def test_proposals_lists_only_staged_drafts(graph, tmp_path):
    f = tmp_path / "g.txt"
    f.write_text("Formula: r.\nSupplier: v.\n", encoding="utf-8")
    ingest.ingest(graph, REPO, f)
    # a hand-authored draft without a source document is not an ingestion proposal
    store.create(graph, REPO, "DOMAIN", "hand.made", payload={"term": "Hand"}, status="Draft")
    props = ingest.proposals(graph, REPO)
    assert {p["id"] for p in props} == {"doc.formula", "doc.supplier"}


# ---------------------------------------------------------------- guards
def test_pdf_is_refused_with_a_clear_message(tmp_path):
    f = tmp_path / "doc.pdf"
    f.write_bytes(b"%PDF-1.4 not really")
    with pytest.raises(ingest.IngestError, match="pypdf"):
        ingest.extract_terms(f)


def test_unsupported_type_is_refused(tmp_path):
    f = tmp_path / "image.png"
    f.write_bytes(b"\x89PNG")
    with pytest.raises(ingest.IngestError, match="unsupported"):
        ingest.extract_terms(f)


def test_a_missing_file_is_refused(tmp_path):
    with pytest.raises(ingest.IngestError, match="no such file"):
        ingest.extract_terms(tmp_path / "nope.txt")
