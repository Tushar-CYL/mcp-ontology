"""Business-document ingestion (Phase 4).

A customer uploads their own documents - a glossary, a spec, a process note -
and we extract the terms, synonyms and definitions they contain and stage them
as **Draft** proposals in the governed store, each tagged with the provenance
``CUSTOMER_PROVIDED`` and the document it came from. Nothing is trusted until a
person reviews and approves it (the Phase 2 lifecycle).

Supported without any new dependency: ``.txt`` / ``.md`` (plain text),
``.csv`` / ``.tsv`` (tabular), ``.xlsx`` (via openpyxl, already used) and
``.docx`` (a zip of XML - read directly). ``.pdf`` needs a parser the platform
does not ship; it is reported honestly rather than guessed at.

Text is parsed with the same forgiving glossary grammar as a pasted glossary
(:func:`knowledge.customer.parse_glossary`); tabular files use their columns
(term / definition / synonyms) when they have a recognisable header.
"""

from __future__ import annotations

import csv
import html
import re
import zipfile
from pathlib import Path

from knowledge import customer as kc
from knowledge import store

TEXT_EXT = (".txt", ".md", ".text")
TABLE_EXT = (".csv", ".tsv")
SUPPORTED = TEXT_EXT + TABLE_EXT + (".xlsx", ".docx")
NEEDS_PARSER = {".pdf": "pypdf"}
MAX_BYTES = 15 * 1024 * 1024

# Column headers we recognise in a tabular glossary.
_TERM_COLS = ("term", "name", "concept", "word", "label")
_DEF_COLS = ("definition", "meaning", "description", "desc", "explanation")
_SYN_COLS = ("synonym", "synonyms", "aliases", "alias", "also known as", "aka")


class IngestError(ValueError):
    """A file we cannot or will not read (bad type, too big, missing parser)."""


def _ext(path) -> str:
    return Path(path).suffix.lower()


def _check_file(path) -> Path:
    p = Path(path)
    if not p.exists() or not p.is_file():
        raise IngestError(f"no such file: {path}")
    ext = _ext(p)
    if ext in NEEDS_PARSER:
        raise IngestError(f"{ext} files need the optional '{NEEDS_PARSER[ext]}' parser, "
                          f"which is not installed; export the document to .docx, .csv or .txt")
    if ext not in SUPPORTED:
        raise IngestError(f"unsupported file type {ext!r}; supported: {', '.join(SUPPORTED)}")
    if p.stat().st_size > MAX_BYTES:
        raise IngestError(f"file is larger than {MAX_BYTES // (1024 * 1024)} MB")
    return p


# -- text extraction ---------------------------------------------------------- #
def _docx_text(path: Path) -> str:
    """Plain text from a .docx without python-docx: read the document part of
    the zip, turn paragraph/line breaks into newlines and strip the XML tags."""
    try:
        with zipfile.ZipFile(path) as z:
            xml = z.read("word/document.xml").decode("utf-8", "ignore")
    except (zipfile.BadZipFile, KeyError) as exc:
        raise IngestError(f"not a readable .docx file: {exc}") from exc
    xml = re.sub(r"</w:p>", "\n", xml)
    xml = re.sub(r"<w:br\s*/?>", "\n", xml)
    xml = re.sub(r"<[^>]+>", "", xml)
    return html.unescape(xml)


def extract_text(path) -> str:
    """Plain text from a supported document (tabular files become one
    'Term | synonyms | definition' line per row)."""
    p = _check_file(path)
    ext = _ext(p)
    if ext in TEXT_EXT:
        return p.read_text(encoding="utf-8", errors="ignore")
    if ext == ".docx":
        return _docx_text(p)
    # tabular -> render the recognised columns as glossary lines
    return "\n".join(_table_lines(_table_rows(p)))


# -- tabular extraction ------------------------------------------------------- #
def _table_rows(p: Path) -> list[list[str]]:
    ext = _ext(p)
    if ext in TABLE_EXT:
        delim = "\t" if ext == ".tsv" else ","
        with p.open(encoding="utf-8", errors="ignore", newline="") as fh:
            return [[(c or "").strip() for c in row] for row in csv.reader(fh, delimiter=delim)]
    if ext == ".xlsx":
        from openpyxl import load_workbook
        wb = load_workbook(p, read_only=True, data_only=True)
        ws = wb[wb.sheetnames[0]]
        rows = [[("" if c is None else str(c)).strip() for c in row]
                for row in ws.iter_rows(values_only=True)]
        wb.close()
        return rows
    return []


def _column_map(header: list[str]) -> dict | None:
    """Find the term / definition / synonyms columns by header name."""
    low = [h.lower().strip() for h in header]
    term = next((i for i, h in enumerate(low) if h in _TERM_COLS), None)
    if term is None:
        return None
    definition = next((i for i, h in enumerate(low) if h in _DEF_COLS), None)
    synonyms = next((i for i, h in enumerate(low) if h in _SYN_COLS), None)
    return {"term": term, "definition": definition, "synonyms": synonyms}


def _table_lines(rows: list[list[str]]) -> list[str]:
    """Glossary lines from a table. Uses a recognised header when present, else
    treats the first column as the term and the second as the definition."""
    rows = [r for r in rows if any(c for c in r)]
    if not rows:
        return []
    cmap = _column_map(rows[0])
    out: list[str] = []
    if cmap:
        for r in rows[1:]:
            term = r[cmap["term"]] if cmap["term"] < len(r) else ""
            definition = (r[cmap["definition"]] if cmap["definition"] is not None
                          and cmap["definition"] < len(r) else "")
            synonyms = (r[cmap["synonyms"]] if cmap["synonyms"] is not None
                        and cmap["synonyms"] < len(r) else "")
            if term and definition:
                out.append(f"{term} | {synonyms} | {definition}" if synonyms
                           else f"{term}: {definition}")
    else:
        for r in rows:
            if len(r) >= 2 and r[0] and r[1]:
                out.append(f"{r[0]}: {r[1]}")
    return out


def extract_terms(path) -> list[dict]:
    """The {term, synonyms, definition} entries a document contains."""
    return kc.parse_glossary(extract_text(path))


# -- ingestion into the governed store ---------------------------------------- #
def _slug(term: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", term.lower()).strip("_")
    return s or "term"


def ingest(graph, repo: str, path, *, layer: str = "DOMAIN",
           by: str = "you") -> dict:
    """Extract a document's terms and stage them as Draft proposals.

    Each new term becomes a Draft item with provenance ``CUSTOMER_PROVIDED`` and
    the source document recorded. A term whose id already exists is left alone
    (an existing concept is never silently overwritten by an upload) and
    reported as ``existing``. Returns ``{document, added, existing, items}``.
    """
    p = _check_file(path)
    terms = extract_terms(p)
    document = p.name
    added, existing = [], []
    for t in terms:
        cid = f"doc.{_slug(t['term'])}"
        if store.get(graph, repo, layer, cid) is not None:
            existing.append(cid)
            continue
        store.create(graph, repo, layer, cid,
                     payload={"term": t["term"], "synonyms": t.get("synonyms", []),
                              "definition": t["definition"], "source_document": document},
                     provenance=["CUSTOMER_PROVIDED"], status="Draft", by=by)
        added.append(cid)
    return {"document": document, "added": len(added), "existing": len(existing),
            "terms": len(terms), "items": added}


def proposals(graph, repo: str, layer: str = "DOMAIN") -> list[dict]:
    """The Draft items waiting for review (what ingestion has staged)."""
    return [i for i in store.items(graph, repo=repo, layer=layer, status="Draft")
            if i["payload"].get("source_document")]
