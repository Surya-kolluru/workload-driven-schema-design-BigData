"""Offline TPC-H data generator using isolated DuckDB TPC-H extension.

Run ONLY with: runtime\\tpch_gen_venv\\Scripts\\python.exe scripts\\datasets\\generate_tpch.py
Never uses DuckDB as a source query engine or evaluation oracle; exports raw CSVs
plus independent expected row counts and SHA-256 hashes for MySQL 8.4 loading.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[2]
TABLES = ["region", "nation", "supplier", "customer", "part", "partsupp", "orders", "lineitem"]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def generate_scale(sf: float, tag: str) -> dict:
    raw_dir = ROOT / "data" / "raw" / "tpch" / tag
    raw_dir.mkdir(parents=True, exist_ok=True)
    expected_path = ROOT / "data" / "processed" / f"tpch_{tag}_expected.json"
    expected_path.parent.mkdir(parents=True, exist_ok=True)

    con = duckdb.connect(":memory:")
    con.execute("LOAD tpch")
    ext_info = con.execute(
        "SELECT extension_name, extension_version, installed_from "
        "FROM duckdb_extensions() WHERE extension_name = 'tpch'"
    ).fetchone()
    con.execute(f"CALL dbgen(sf={sf})")

    table_meta = {}
    for tbl in TABLES:
        csv_path = raw_dir / f"{tbl}.csv"
        con.execute(
            f"COPY {tbl} TO '{csv_path.as_posix()}' (HEADER true, DELIMITER ',', QUOTE '\"', ESCAPE '\"')"
        )
        row_count = int(con.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0])
        cols = [r[0] for r in con.execute(f"DESCRIBE {tbl}").fetchall()]
        table_meta[tbl] = {
            "csv_file": str(csv_path.relative_to(ROOT)).replace("\\", "/"),
            "size_bytes": csv_path.stat().st_size,
            "sha256": sha256_file(csv_path),
            "expected_row_count": row_count,
            "columns": cols,
        }
    con.close()

    manifest = {
        "dataset": f"tpch_{tag}",
        "scale_factor": sf,
        "non_official_note": "Scaled-down TPC-H-derived research dataset; not an official TPC benchmark result.",
        "generator": f"duckdb=={duckdb.__version__}",
        "extension": {"name": ext_info[0], "version": ext_info[1], "installed_from": ext_info[2]},
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "total_expected_rows": sum(m["expected_row_count"] for m in table_meta.values()),
        "tables": table_meta,
    }
    expected_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def main() -> int:
    for sf, tag in [(0.01, "sf001"), (0.1, "sf01")]:
        m = generate_scale(sf, tag)
        print(f"Generated TPC-H {tag} (sf={sf}): total_rows={m['total_expected_rows']}")
        for t, info in m["tables"].items():
            print(f"  {t:10s}: {info['expected_row_count']:7d} rows | {info['size_bytes']:10d} B")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
