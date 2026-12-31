"""Shared deterministic CSV, JSON, Parquet & plot serialization helpers (Phase 8 — Sections 28, 29)."""
from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

import pandas as pd

STRATEGY_COLORS: dict[str, str] = {
    "B1": "#7c3aed",        # purple (base paper integral)
    "B2": "#64748b",        # slate (structure-driven)
    "B3": "#dc2626",        # red (infeasible all-embedded)
    "B4": "#0284c7",        # sky blue (all-referenced)
    "B5": "#059669",        # emerald (proposed hybrid)
    "B5_read_heavy_fitting": "#059669",
    "MYSQL_REF": "#d97706", # amber (relational reference)
    "ABL_UNIFORM": "#0891b2",
}


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, default=str), encoding="utf-8")


def write_csv(path: Path, rows: list[dict[str, Any]], fieldnames: list[str] | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        cols = fieldnames or []
        with path.open("w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            if cols:
                w.writerow(cols)
        return
    cols = fieldnames or list(rows[0].keys())
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(r)


def write_parquet(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    df = pd.DataFrame(rows)
    df.to_parquet(path, index=False, compression="snappy")


def read_csv_rows(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as fh:
        return list(csv.DictReader(fh))
