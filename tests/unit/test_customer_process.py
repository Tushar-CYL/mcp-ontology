"""Customer process parse / store precedence helpers."""

from knowledge import customer_process as cp


def test_parse_numbered_and_pipe_lines():
    text = """
# ignore
1. Formula lock: R&D signs off before pilot.
QC release | batch release | Batches need QA sign-off.
Launch readiness — Marketing confirms claims.
Bare stage
"""
    acts = cp.parse_process_text(text)
    assert [a["name"] for a in acts] == [
        "Formula lock", "QC release", "Launch readiness", "Bare stage",
    ]
    assert acts[0]["definition"].startswith("R&D")
    assert acts[1]["synonyms"] == ["batch release"]
    assert acts[2]["definition"].startswith("Marketing")
    assert acts[0]["relationships"][0]["predicate"] == "precedes"
    assert acts[0]["relationships"][0]["target"] == acts[1]["id"]
    assert acts[-1]["relationships"] == []


def test_read_process_files_concat(tmp_path):
    a = tmp_path / "a.md"
    b = tmp_path / "b.txt"
    a.write_text("1. Stage A: first\n", encoding="utf-8")
    b.write_text("Stage B: second\n", encoding="utf-8")
    blob = cp.read_process_files([str(a), str(b), str(tmp_path / "missing.md")])
    acts = cp.parse_process_text(blob)
    assert [x["name"] for x in acts] == ["Stage A", "Stage B"]
