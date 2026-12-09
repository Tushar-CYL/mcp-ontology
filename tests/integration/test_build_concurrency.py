"""Two graph builds must never run on the same connection at once (DuckDB raises
'connection is busy with another call'). The layer serialises mutations, so a
user build and a scheduled refresh building at the same moment are safe, while
ordinary reads still interleave.
"""

from __future__ import annotations

import concurrent.futures as cf

from api.service import MiddleLayer
from tests.integration.simple_fixtures import make_iot


def _two_sources(tmp_path):
    a = make_iot(tmp_path / "iot_a")
    b = make_iot(tmp_path / "iot_b")
    return str(a), str(b)


def test_concurrent_builds_do_not_hit_the_busy_error(tmp_path):
    a, b = _two_sources(tmp_path)
    layer = MiddleLayer(str(tmp_path / "g.duckdb"))
    errors = []

    def build(origin, name):
        try:
            layer.add_source(origin, source=name)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{type(exc).__name__}: {exc}")
    with cf.ThreadPoolExecutor(2) as pool:
        list(pool.map(lambda t: build(*t), [(a, "sa"), (b, "sb")]))
    assert not errors, errors
    ids = layer.graph.source_ids()
    assert "sa" in ids and "sb" in ids           # both built, no corruption


def test_reads_work_while_a_build_runs(tmp_path):
    a, b = _two_sources(tmp_path)
    layer = MiddleLayer(str(tmp_path / "g.duckdb"))
    layer.add_source(a, source="sa")             # one source already live
    errors, reads = [], []

    def build():
        try:
            layer.add_source(b, source="sb")
        except Exception as exc:  # noqa: BLE001
            errors.append(f"build: {exc}")

    def read():
        try:
            for _ in range(40):
                reads.append(layer.graph.sql("SELECT count(*) FROM sources")[0][0])
        except Exception as exc:  # noqa: BLE001
            errors.append(f"read: {exc}")
    with cf.ThreadPoolExecutor(2) as pool:
        futs = [pool.submit(build), pool.submit(read)]
        [f.result() for f in futs]
    assert not errors, errors
    assert reads and all(r >= 1 for r in reads)  # reads succeeded during the build
