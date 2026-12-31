"""Aggregation of Spark-mined template stats into per-relationship & table profiles.

Includes EVERY declared FK from the Phase 2 catalog (including zero-access FKs)
and distinguishes:
- `direct_join_ops`: operations traversing the FK via explicit/implicit join
- `join_occurrence_ops`: total join traversal occurrences (counts multi-traversals)
- `co_access_ops`: operations touching BOTH parent and child tables (even without FK join)
- `parent_only_read_ops` / `child_only_read_ops`
- `parent_{insert,update,delete}_ops` / `child_{insert,update,delete}_ops`
- `fk_column_update_ops`: UPDATEs that actually modify an FK/referenced column
- `updated_column_freqs`: dict of `table.col -> update op count`
- Linked Phase 2 structural stats (`mean_fanout`, `p95_fanout`, `max_fanout`, payload bytes)
"""
from __future__ import annotations

import json
from typing import Any


def build_profiles_from_mined_templates(
    *,
    dataset: str,
    workload_tag: str,
    source_log_sha256: str,
    catalog: dict[str, Any],
    mined_templates: list[dict[str, Any]],
    total_workload_ops: int,
    parser_version: str,
    dataset_snapshot_fingerprint: str | None = None,
    phase2_rel_stats: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Produce deterministic relationship, table, join-edge, and R/W profiles."""
    p2 = phase2_rel_stats or {}

    tables_acc: dict[str, dict[str, Any]] = {}
    for tname in sorted(catalog.get("tables", {})):
        t_low = tname.lower()
        tables_acc[t_low] = {
            "dataset": dataset,
            "workload_tag": workload_tag,
            "table_name": t_low,
            "total_ops": 0,
            "select_ops": 0,
            "insert_ops": 0,
            "update_ops": 0,
            "delete_ops": 0,
            "template_count": 0,
            "read_ratio": 0.0,
            "write_ratio": 0.0,
            "provenance_tag": "OBSERVED_LOG",
        }

    rel_acc: dict[str, dict[str, Any]] = {}
    for rel in catalog.get("relationships", []):
        rid = rel["relationship_id"]
        rs = p2.get(rid, {})
        rel_acc[rid] = {
            "relationship_id": rid,
            "dataset": dataset,
            "dataset_snapshot_fingerprint": dataset_snapshot_fingerprint,
            "workload_tag": workload_tag,
            "parent_table": rel["parent_table"],
            "child_table": rel["child_table"],
            "fk_columns": ",".join(rel["fk_columns"]),
            "referenced_columns": ",".join(rel["referenced_columns"]),
            "is_composite": bool(rel["is_composite"]),
            "is_self_reference": bool(rel["is_self_reference"]),
            "is_nullable": bool(rel["is_nullable"]),
            # Operation-level access metrics (distinct counts per op)
            "total_access_ops": 0,
            "read_frequency": 0,
            "read_join_ops": 0,
            "direct_join_ops": 0,
            "join_occurrence_ops": 0,
            "self_join_ops": 0,
            "co_access_ops": 0,
            "parent_only_read_ops": 0,
            "child_only_read_ops": 0,
            "parent_insert_ops": 0,
            "parent_update_ops": 0,
            "parent_delete_ops": 0,
            "child_insert_ops": 0,
            "child_update_ops": 0,
            "child_delete_ops": 0,
            "write_insert_ops": 0,
            "write_update_ops": 0,
            "write_delete_ops": 0,
            "write_exposure_ops": 0,
            "fk_column_update_ops": 0,
            "updated_column_freqs": {},
            "template_count": 0,
            "access_share_of_workload": 0.0,
            "read_write_ratio": None,
            "read_write_ratio_label": "ZERO_ACCESS",
            "join_types_seen": set(),
            "template_fingerprints": set(),
            # Linked Phase 2 structural stats (null if unavailable)
            "mean_fanout": rs.get("mean_fanout"),
            "p95_fanout": rs.get("p95_fanout"),
            "max_fanout": rs.get("max_fanout"),
            "child_avg_logical_payload_bytes": rs.get("child_avg_logical_payload_bytes"),
            "source_log_sha256": source_log_sha256,
            "parser_version": parser_version,
            "counting_semantics": (
                "direct_join_ops counts distinct ops traversing this FK; join_occurrence_ops sums "
                "traversal occurrences; write_exposure_ops counts distinct parent/child DML ops "
                "touching either endpoint; fk_column_update_ops counts ONLY UPDATEs modifying FK/PK cols."
            ),
            "provenance_tag": "OBSERVED_LOG",
        }

    edge_acc: dict[tuple[str, str, str], dict[str, Any]] = {}
    rw_counts = {"SELECT": 0, "INSERT": 0, "UPDATE": 0, "DELETE": 0, "OTHER": 0}

    for tpl in mined_templates:
        cnt = int(tpl["exec_count"])
        st = str(tpl["statement_type"]).upper()
        fp = str(tpl["template_fingerprint"])
        rw_counts[st if st in rw_counts else "OTHER"] += cnt

        tables = [t.lower() for t in json.loads(tpl.get("tables_accessed_json") or "[]")]
        tables_set = set(tables)
        wt = (tpl.get("write_target_table") or "").lower()
        w_cols = [c.lower() for c in json.loads(tpl.get("write_target_columns_json") or "[]")]

        for t in tables:
            entry = tables_acc.setdefault(
                t,
                {
                    "dataset": dataset,
                    "workload_tag": workload_tag,
                    "table_name": t,
                    "total_ops": 0,
                    "select_ops": 0,
                    "insert_ops": 0,
                    "update_ops": 0,
                    "delete_ops": 0,
                    "template_count": 0,
                    "read_ratio": 0.0,
                    "write_ratio": 0.0,
                    "provenance_tag": "OBSERVED_LOG",
                },
            )
            entry["total_ops"] += cnt
            entry["template_count"] += 1
            if st == "SELECT":
                entry["select_ops"] += cnt
            elif st == "INSERT" and t == wt:
                entry["insert_ops"] += cnt
            elif st == "UPDATE" and t == wt:
                entry["update_ops"] += cnt
            elif st == "DELETE" and t == wt:
                entry["delete_ops"] += cnt

        # Co-access & parent-only / child-only reads across all catalog relationships
        for r in rel_acc.values():
            pt = r["parent_table"].lower()
            ct = r["child_table"].lower()
            has_p = pt in tables_set
            has_c = ct in tables_set
            if has_p and has_c and pt != ct:
                r["co_access_ops"] += cnt
            elif st == "SELECT":
                if has_p and not has_c:
                    r["parent_only_read_ops"] += cnt
                elif has_c and not has_p:
                    r["child_only_read_ops"] += cnt

        matches = json.loads(tpl.get("matched_relationships_json") or "[]")
        # Track distinct ops per (rid, role) so self-reference parent+child write doesn't double-count total_access_ops
        touched_read_rids: set[str] = set()
        touched_write_rids: set[str] = set()
        for m in matches:
            rid = m["relationship_id"]
            if rid not in rel_acc:
                continue
            r = rel_acc[rid]
            mk = m["match_kind"]
            wr = m.get("write_role", "none")
            occ = int(m.get("occurrence_count", 1))
            r["template_fingerprints"].add(fp)
            r["join_types_seen"].add(m.get("join_type", ""))

            if mk in ("read_join", "self_join"):
                if rid not in touched_read_rids:
                    touched_read_rids.add(rid)
                    r["read_join_ops"] += cnt
                    r["direct_join_ops"] += cnt
                    r["read_frequency"] += cnt
                    if mk == "self_join":
                        r["self_join_ops"] += cnt
                r["join_occurrence_ops"] += cnt * occ
                if r["parent_table"].lower() == r["child_table"].lower():
                    r["co_access_ops"] += cnt

                ek = (m["parent_table"].lower(), m["child_table"].lower(), rid)
                edge = edge_acc.setdefault(
                    ek,
                    {
                        "dataset": dataset,
                        "workload_tag": workload_tag,
                        "parent_table": m["parent_table"],
                        "child_table": m["child_table"],
                        "relationship_id": rid,
                        "join_ops": 0,
                        "join_occurrence_ops": 0,
                        "join_types": set(),
                        "template_count": 0,
                        "provenance_tag": "OBSERVED_LOG",
                    },
                )
                edge["join_ops"] += cnt
                edge["join_occurrence_ops"] += cnt * occ
                edge["join_types"].add(m.get("join_type", ""))
                edge["template_count"] += 1
            else:
                if rid not in touched_write_rids:
                    touched_write_rids.add(rid)
                    r["write_exposure_ops"] += cnt
                if wr == "child_insert":
                    r["child_insert_ops"] += cnt
                    r["write_insert_ops"] += cnt
                elif wr == "parent_update":
                    r["parent_update_ops"] += cnt
                    r["write_update_ops"] += cnt
                    for col in w_cols:
                        ck = f"{wt}.{col}"
                        r["updated_column_freqs"][ck] = r["updated_column_freqs"].get(ck, 0) + cnt
                elif wr == "child_update":
                    r["child_update_ops"] += cnt
                    r["write_update_ops"] += cnt
                    for col in w_cols:
                        ck = f"{wt}.{col}"
                        r["updated_column_freqs"][ck] = r["updated_column_freqs"].get(ck, 0) + cnt
                elif wr == "parent_delete":
                    r["parent_delete_ops"] += cnt
                    r["write_delete_ops"] += cnt
                elif wr == "child_delete":
                    r["child_delete_ops"] += cnt
                    r["write_delete_ops"] += cnt
                else:
                    # Fallback for legacy records without write_role
                    if st == "INSERT":
                        r["write_insert_ops"] += cnt
                    elif st == "UPDATE":
                        r["write_update_ops"] += cnt
                    elif st == "DELETE":
                        r["write_delete_ops"] += cnt

                if st == "UPDATE" and m.get("fk_column_modified"):
                    r["fk_column_update_ops"] += cnt

        for rid in (touched_read_rids | touched_write_rids):
            rel_acc[rid]["total_access_ops"] += cnt

    table_profiles: list[dict[str, Any]] = []
    for tname in sorted(tables_acc):
        e = tables_acc[tname]
        tot = e["total_ops"]
        w_ops = e["insert_ops"] + e["update_ops"] + e["delete_ops"]
        e["read_ratio"] = round(e["select_ops"] / tot, 4) if tot > 0 else 0.0
        e["write_ratio"] = round(w_ops / tot, 4) if tot > 0 else 0.0
        table_profiles.append(e)

    rel_profiles: list[dict[str, Any]] = []
    for rid in sorted(rel_acc):
        r = rel_acc[rid]
        r["template_count"] = len(r["template_fingerprints"])
        r["template_fingerprints"] = sorted(r["template_fingerprints"])
        r["join_types_seen"] = sorted(j for j in r["join_types_seen"] if j)
        r["access_share_of_workload"] = (
            round(r["total_access_ops"] / total_workload_ops, 4) if total_workload_ops > 0 else 0.0
        )
        read_total = r["read_join_ops"]
        write_total = r["write_exposure_ops"]
        if r["total_access_ops"] == 0:
            r["read_write_ratio"] = None
            r["read_write_ratio_label"] = "ZERO_ACCESS"
        elif write_total == 0:
            r["read_write_ratio"] = None
            r["read_write_ratio_label"] = "READ_ONLY"
        elif read_total == 0:
            r["read_write_ratio"] = 0.0
            r["read_write_ratio_label"] = "WRITE_ONLY"
        else:
            r["read_write_ratio"] = round(read_total / (read_total + write_total), 4)
            r["read_write_ratio_label"] = f"R:{read_total}/W:{write_total}"
        rel_profiles.append(r)

    join_edges: list[dict[str, Any]] = []
    for ek in sorted(edge_acc):
        e = edge_acc[ek]
        join_edges.append({
            **e,
            "join_types": ",".join(sorted(e["join_types"])),
        })

    reads_tot = rw_counts["SELECT"]
    writes_tot = rw_counts["INSERT"] + rw_counts["UPDATE"] + rw_counts["DELETE"] + rw_counts["OTHER"]
    denom = reads_tot + writes_tot
    rw_summary = {
        "dataset": dataset,
        "workload_tag": workload_tag,
        "total_ops": denom,
        "select_ops": rw_counts["SELECT"],
        "insert_ops": rw_counts["INSERT"],
        "update_ops": rw_counts["UPDATE"],
        "delete_ops": rw_counts["DELETE"],
        "other_ops": rw_counts["OTHER"],
        "read_ratio": round(reads_tot / denom, 4) if denom else 0.0,
        "write_ratio": round(writes_tot / denom, 4) if denom else 0.0,
        "provenance_tag": "OBSERVED_LOG",
    }

    return {
        "table_profiles": table_profiles,
        "relationship_profiles": rel_profiles,
        "join_edges": join_edges,
        "read_write_summary": rw_summary,
    }
