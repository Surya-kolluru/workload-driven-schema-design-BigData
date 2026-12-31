"""Exact SQL-derived relationship fan-out and preliminary row-payload profiler.

Percentile method: Linear interpolation (NumPy / Hyndman-Fan Type 7) applied
consistently across all datasets. Primary fan-out distribution ALWAYS includes
zero-child parents; nonzero-only statistics are reported separately.
No synthetic read/write workload frequencies are assigned in Phase 2.
"""
from __future__ import annotations

import math
from typing import Any

import numpy as np
import pymysql


def compute_fanout_stats(counts: list[int]) -> dict[str, Any]:
    """Compute exact distribution metrics over parent fan-out counts (including zeros)."""
    if not counts:
        return {
            "count": 0,
            "zero_child_parents": 0,
            "min": 0,
            "mean": 0.0,
            "median": 0.0,
            "p90": 0.0,
            "p95": 0.0,
            "p99": 0.0,
            "max": 0,
            "variance": 0.0,
            "stddev": 0.0,
            "nonzero_mean": 0.0,
            "nonzero_p95": 0.0,
            "nonzero_max": 0,
            "percentile_method": "linear_interpolation_type7",
        }
    arr = np.asarray(counts, dtype=np.float64)
    nz = arr[arr > 0]
    var = float(np.var(arr, ddof=0))
    return {
        "count": int(arr.size),
        "zero_child_parents": int(np.sum(arr == 0)),
        "min": int(np.min(arr)),
        "mean": round(float(np.mean(arr)), 4),
        "median": round(float(np.percentile(arr, 50, method="linear")), 4),
        "p90": round(float(np.percentile(arr, 90, method="linear")), 4),
        "p95": round(float(np.percentile(arr, 95, method="linear")), 4),
        "p99": round(float(np.percentile(arr, 99, method="linear")), 4),
        "max": int(np.max(arr)),
        "variance": round(var, 4),
        "stddev": round(math.sqrt(var), 4),
        "nonzero_mean": round(float(np.mean(nz)), 4) if nz.size else 0.0,
        "nonzero_p95": round(float(np.percentile(nz, 95, method="linear")), 4) if nz.size else 0.0,
        "nonzero_max": int(np.max(nz)) if nz.size else 0,
        "percentile_method": "linear_interpolation_type7",
    }


def _byte_expr_for_column(col: dict[str, Any]) -> str:
    """SQL expression approximating logical byte payload of one column value (0 when NULL)."""
    cname = f"`{col['name']}`"
    dt = col["data_type"].lower()
    if dt in ("tinyint",):
        return f"CASE WHEN {cname} IS NULL THEN 0 ELSE 1 END"
    if dt in ("smallint", "year"):
        return f"CASE WHEN {cname} IS NULL THEN 0 ELSE 2 END"
    if dt in ("mediumint",):
        return f"CASE WHEN {cname} IS NULL THEN 0 ELSE 3 END"
    if dt in ("int", "float", "date"):
        return f"CASE WHEN {cname} IS NULL THEN 0 ELSE 4 END"
    if dt in ("bigint", "double", "datetime", "timestamp", "time"):
        return f"CASE WHEN {cname} IS NULL THEN 0 ELSE 8 END"
    if dt == "decimal":
        prec = col.get("numeric_precision") or 10
        est = max(1, (prec + 2) // 2)
        return f"CASE WHEN {cname} IS NULL THEN 0 ELSE {est} END"
    # Variable-length / text / char / blob / geometry / enum / set
    return f"COALESCE(OCTET_LENGTH({cname}), 0)"


def profile_table_row_sizes(conn: pymysql.Connection, database: str, catalog: dict[str, Any]) -> dict[str, Any]:
    """Measure SQL logical row payload bytes (NOT BSON size) for every base table."""
    profiles: dict[str, Any] = {}
    with conn.cursor() as cur:
        for tname, tmeta in catalog["tables"].items():
            rc = tmeta["exact_row_count"]
            if rc == 0:
                profiles[tname] = {
                    "exact_row_count": 0,
                    "avg_logical_payload_bytes": 0.0,
                    "max_logical_payload_bytes": 0,
                    "min_logical_payload_bytes": 0,
                    "varlen_column_stats": {},
                    "measurement_type": "EXACT_SQL",
                    "note": "Logical SQL payload estimate; NOT equivalent to BSON document size.",
                }
                continue
            sum_expr = " + ".join(_byte_expr_for_column(c) for c in tmeta["columns"])
            cur.execute(
                f"SELECT AVG(sz), MAX(sz), MIN(sz) FROM (SELECT ({sum_expr}) AS sz FROM `{database}`.`{tname}`) t"
            )
            avg_b, max_b, min_b = cur.fetchone()

            varlen_stats: dict[str, Any] = {}
            for c in tmeta["columns"]:
                if any(f in c["special_flags"] for f in ("TEXT", "BINARY_OR_BLOB", "SPATIAL")) or c["data_type"].lower() == "varchar":
                    cn = f"`{c['name']}`"
                    cur.execute(
                        f"SELECT AVG(OCTET_LENGTH({cn})), MAX(OCTET_LENGTH({cn})) FROM `{database}`.`{tname}`"
                    )
                    va, vm = cur.fetchone()
                    varlen_stats[c["name"]] = {
                        "avg_bytes": round(float(va or 0), 2),
                        "max_bytes": int(vm or 0),
                    }

            profiles[tname] = {
                "exact_row_count": rc,
                "avg_logical_payload_bytes": round(float(avg_b or 0), 2),
                "max_logical_payload_bytes": int(max_b or 0),
                "min_logical_payload_bytes": int(min_b or 0),
                "varlen_column_stats": varlen_stats,
                "measurement_type": "EXACT_SQL_LOGICAL_ESTIMATE",
                "note": "Logical SQL payload sum; physical InnoDB bytes are in catalog.json; NOT equivalent to BSON size.",
            }
    return profiles


def profile_relationships(
    conn: pymysql.Connection,
    database: str,
    catalog: dict[str, Any],
    table_sizes: dict[str, Any],
) -> list[dict[str, Any]]:
    """Compute exact SQL relationship-level fan-out and integrity metrics."""
    out: list[dict[str, Any]] = []
    with conn.cursor() as cur:
        for rel in catalog["relationships"]:
            ctbl = rel["child_table"]
            ptbl = rel["parent_table"]
            fk_cols = rel["fk_columns"]
            ref_cols = rel["referenced_columns"]

            parent_rows = catalog["tables"][ptbl]["exact_row_count"]
            child_rows = catalog["tables"][ctbl]["exact_row_count"]

            any_null_pred = " OR ".join(f"c.`{fc}` IS NULL" for fc in fk_cols)
            all_not_null_pred = " AND ".join(f"c.`{fc}` IS NOT NULL" for fc in fk_cols)
            join_cond = " AND ".join(f"p.`{rc}` = c.`{fc}`" for rc, fc in zip(ref_cols, fk_cols))
            parent_key_tuple = ", ".join(f"p.`{rc}`" for rc in ref_cols)
            child_key_tuple = ", ".join(f"c.`{fc}`" for fc in fk_cols)
            missing_parent_pred = " AND ".join(f"p.`{rc}` IS NULL" for rc in ref_cols)

            # Null or partially null references in child
            cur.execute(
                f"SELECT COUNT(*) FROM `{database}`.`{ctbl}` c WHERE {any_null_pred}"
            )
            null_or_partial_refs = int(cur.fetchone()[0])

            # Distinct non-null referenced tuples in child
            cur.execute(
                f"SELECT COUNT(*) FROM ("
                f"SELECT 1 FROM `{database}`.`{ctbl}` c WHERE {all_not_null_pred} "
                f"GROUP BY {child_key_tuple}) d"
            )
            distinct_ref_keys = int(cur.fetchone()[0])

            # Unmatched non-null references (orphans)
            cur.execute(
                f"SELECT COUNT(*) FROM `{database}`.`{ctbl}` c "
                f"LEFT JOIN `{database}`.`{ptbl}` p ON {join_cond} "
                f"WHERE ({all_not_null_pred}) AND ({missing_parent_pred})"
            )
            orphan_count = int(cur.fetchone()[0])

            # Exact parent fan-out list INCLUDING zero-child parents
            cur.execute(
                f"SELECT COUNT(c.`{fk_cols[0]}`) AS fanout "
                f"FROM `{database}`.`{ptbl}` p "
                f"LEFT JOIN `{database}`.`{ctbl}` c ON {join_cond} "
                f"GROUP BY {parent_key_tuple}"
            )
            fanouts = [int(r[0]) for r in cur.fetchall()]
            stats = compute_fanout_stats(fanouts)

            if parent_rows == 0 and child_rows == 0:
                obs_card = "EMPTY"
            elif stats["max"] <= 1:
                obs_card = "1:0..1 (observed)"
            else:
                obs_card = "1:N (observed)"

            c_sz = table_sizes[ctbl]
            out.append(
                {
                    "relationship_id": rel["relationship_id"],
                    "dataset": catalog["dataset"],
                    "database": database,
                    "constraint_name": rel["constraint_name"],
                    "parent_table": ptbl,
                    "child_table": ctbl,
                    "fk_columns": fk_cols,
                    "referenced_columns": ref_cols,
                    "is_composite": rel["is_composite"],
                    "is_nullable": rel["is_nullable"],
                    "is_self_reference": rel["is_self_reference"],
                    "declared_cardinality": rel["declared_cardinality_child_to_parent"],
                    "observed_cardinality": obs_card,
                    "parent_row_count": parent_rows,
                    "child_row_count": child_rows,
                    "distinct_referenced_parent_keys": distinct_ref_keys,
                    "null_or_partial_refs": null_or_partial_refs,
                    "orphan_count": orphan_count,
                    "zero_child_parents": stats["zero_child_parents"],
                    "min_fanout": stats["min"],
                    "mean_fanout": stats["mean"],
                    "median_fanout": stats["median"],
                    "p90_fanout": stats["p90"],
                    "p95_fanout": stats["p95"],
                    "p99_fanout": stats["p99"],
                    "max_fanout": stats["max"],
                    "fanout_variance": stats["variance"],
                    "fanout_stddev": stats["stddev"],
                    "nonzero_mean_fanout": stats["nonzero_mean"],
                    "nonzero_p95_fanout": stats["nonzero_p95"],
                    "nonzero_max_fanout": stats["nonzero_max"],
                    "percentile_method": stats["percentile_method"],
                    "child_avg_logical_payload_bytes": c_sz["avg_logical_payload_bytes"],
                    "child_max_logical_payload_bytes": c_sz["max_logical_payload_bytes"],
                    "measurement_type": "EXACT_SQL",
                }
            )
    return out
