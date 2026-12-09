"""Shared helpers for the synthetic dataset generators (CPG / retail / pharma).

A tiny CSV sink plus deterministic random helpers, so each generator stays
short and every run is reproducible from a seed.
"""

from __future__ import annotations

import csv
import random
from datetime import date, timedelta
from pathlib import Path


class Writer:
    """Open a CSV, write the header, stream rows, report the count."""

    def __init__(self, folder: Path, name: str, header: list[str]):
        self.path = folder / f"{name}.csv"
        self._fh = self.path.open("w", newline="", encoding="utf-8")
        self._w = csv.writer(self._fh)
        self._w.writerow(header)
        self.name = name
        self.rows = 0

    def write(self, row: list) -> None:
        self._w.writerow(row)
        self.rows += 1

    def close(self) -> None:
        self._fh.close()


class Gen:
    """A seeded generator context: deterministic picks, chances and dates."""

    def __init__(self, out: Path, seed: int = 42):
        self.out = out
        self.rnd = random.Random(seed)
        out.mkdir(parents=True, exist_ok=True)
        self.counts: dict[str, int] = {}

    def pick(self, seq):
        return seq[self.rnd.randrange(len(seq))]

    def chance(self, p: float) -> bool:
        return self.rnd.random() < p

    def code(self, prefix: str, n: int, width: int = 6) -> str:
        return f"{prefix}-{n:0{width}d}"

    def day_between(self, a: date, b: date) -> str:
        return (a + timedelta(days=self.rnd.randrange(max(1, (b - a).days)))).isoformat()

    def money(self, low: float, high: float) -> str:
        return f"{self.rnd.uniform(low, high):.2f}"

    def table(self, name: str, header: list[str]) -> Writer:
        return Writer(self.out, name, header)

    def done(self, w: Writer) -> None:
        self.counts[w.name] = w.rows
        w.close()
