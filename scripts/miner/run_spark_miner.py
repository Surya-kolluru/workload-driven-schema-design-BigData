"""Orchestrated Phase 3 Apache Spark SQL query-log mining & scalability runner.

Reads ACTUAL captured MySQL 8.4 general_log files from `data/workloads/raw_logs/`,
classifies every raw line (zero silent drops), runs PySpark `local[2]` + SQLGlot
mining across all datasets/mixes, reconciles counts against the independent
client-side execution ledger, writes all required Parquet/CSV/JSON artifacts,
and optionally runs replay-expanded scalability tests (1k / 10k / 100k clearly labeled).

Never reads expected template IDs from the ledger into the miner!
"""
from __future__ import annotations

import argparse
import csv
import json
import time
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import psutil
import pyarrow as pa
import pyarrow.parquet as pq
import sqlglot
import yaml

from schema_mig.datasets.db import PROJECT_ROOT
from schema_mig.datasets.integrity import sha256_file
from schema_mig.miner.log_reader import iter_mysql_general_log_events
from schema_mig.miner.profiler import build_profiles_from_mined_templates
from schema_mig.miner.spark_pipeline import create_spark_session, run_spark_mining_job
from schema_mig.miner.validator import reconcile_against_ledger, reconcile_parse_audit

CFG_PATH = PROJECT_ROOT / "configs" / "workloads.yaml"
CAT_DIR = PROJECT_ROOT / "artifacts" / "datasets" / "catalogs"
ART_WL_DIR = PROJECT_ROOT / "artifacts" / "workloads"
ART_MINER_DIR = PROJECT_ROOT / "artifacts" / "miner"
PROC_DIR = PROJECT_ROOT / "data" / "workloads" / "processed"


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def _write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        for r in rows:
            w.writerow(r)


def _load_ledger_stats() -> dict[str, dict[str, Any]]:
    """Read independent client-side execution ledger strictly for POST-MINING validation."""
    lp = ART_WL_DIR / "execution_ledger.parquet"
    if not lp.exists():
        return {}
    tbl = pq.read_table(lp)
    rows = tbl.to_pylist()
    by_run: dict[str, dict[str, Any]] = {}
    for r in rows:
        rid = r["run_id"]
        entry = by_run.setdefault(rid, {"total": 0, "ok": 0, "by_type": Counter()})
        entry["total"] += 1
        if r["status"] == "OK":
            entry["ok"] += 1
        entry["by_type"][r["operation_type"]] += 1
    return {
        rid: {"total": e["total"], "ok": e["ok"], "by_type": dict(e["by_type"])}
        for rid, e in by_run.items()
    }


def _export_workload_jsonl(log_path: Path, out_jsonl: Path, *, id_prefix: str) -> tuple[dict[str, int], int]:
    """Stream-classify raw MySQL general_log and write ONLY `workload` events JSONL for Spark."""
    out_jsonl.parent.mkdir(parents=True, exist_ok=True)
    counts: Counter[str] = Counter()
    wl_count = 0
    with out_jsonl.open("w", encoding="utf-8") as fh:
        for ev in iter_mysql_general_log_events(log_path, source_label=log_path.name, id_prefix=id_prefix):
            counts[ev.category] += 1
            if ev.category == "workload":
                wl_count += 1
                fh.write(json.dumps({
                    "event_id": ev.event_id,
                    "timestamp_utc": ev.timestamp_utc,
                    "source_file": ev.source_file,
                    "raw_sql": ev.argument,
                }) + "\n")
    return dict(counts), wl_count


def _build_replay_expanded_jsonl(src_jsonl: Path, out_jsonl: Path, target_count: int) -> int:
    """Create replay-expanded synthetic log file with unique event IDs for scalability testing."""
    lines = [ln for ln in src_jsonl.read_text(encoding="utf-8").splitlines() if ln.strip()]
    if not lines:
        return 0
    out_jsonl.parent.mkdir(parents=True, exist_ok=True)
    written = 0
    with out_jsonl.open("w", encoding="utf-8") as fh:
        while written < target_count:
            base = json.loads(lines[written % len(lines)])
            written += 1
            base["event_id"] = f"replay_{target_count}_{written:07d}"
            fh.write(json.dumps(base) + "\n")
    return written


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Phase 3 Apache Spark SQL log miner.")
    parser.add_argument("--skip-scalability", action="store_true")
    parser.add_argument("--max-scale", type=int, default=100000, help="Largest replay-expanded target count.")
    parser.add_argument("--scale-repeats", type=int, default=3, help="Repetitions per scale for 1k/10k (100k uses min(2, repeats)).")
    parser.add_argument("--driver-memory", default="1024m")
    args = parser.parse_args()

    cfg = yaml.safe_load(CFG_PATH.read_text(encoding="utf-8"))
    dl_thresh = float(cfg["spark"]["dead_letter_fail_threshold"])
    capture_manifest = json.loads((ART_WL_DIR / "log_capture_manifest.json").read_text(encoding="utf-8"))
    snap_manifest = json.loads((ART_WL_DIR / "snapshot_verification.json").read_text(encoding="utf-8"))
    p2_rel_data = json.loads((PROJECT_ROOT / "artifacts" / "datasets" / "relationship_profiles.json").read_text(encoding="utf-8"))
    p2_rel_by_ds: dict[str, dict[str, dict[str, Any]]] = {}
    for r in p2_rel_data["relationships"]:
        p2_rel_by_ds.setdefault(r["dataset"], {})[r["relationship_id"]] = r
    runs = capture_manifest["runs"]
    ledger_stats = _load_ledger_stats()
    parser_ver = f"sqlglot=={sqlglot.__version__}"

    vm = psutil.virtual_memory()
    print(f"PRE_SPARK_RAM total={vm.total/1e9:.2f}GB avail={vm.available/1e9:.2f}GB driver_memory={args.driver_memory}")

    # Step 1: Classify raw logs into immutable workload JSONLs (O(1) RAM streaming)
    prepared_runs: list[dict[str, Any]] = []
    for run in runs:
        raw_path = PROJECT_ROOT / run["raw_log_relpath"]
        run_id = run["run_id"]
        wl_jsonl = PROC_DIR / f"{run_id}_workload.jsonl"
        cat_counts, wl_n = _export_workload_jsonl(raw_path, wl_jsonl, id_prefix=run_id)
        prepared_runs.append({
            **run,
            "raw_log_sha256_verified": sha256_file(raw_path),
            "wl_jsonl": wl_jsonl,
            "category_counts": cat_counts,
            "wl_count": wl_n,
        })
    print(f"Classified {len(prepared_runs)} captured raw MySQL general_log files.")

    # Step 2: Start single SparkSession sequentially (separate JVM startup time!)
    t_jvm0 = time.perf_counter()
    spark = create_spark_session(
        app_name="schema-mig-phase3-miner",
        master=str(cfg["spark"]["master"]),
        driver_memory=args.driver_memory,
        shuffle_partitions=int(cfg["spark"]["shuffle_partitions"]),
    )
    jvm_startup_sec = round(time.perf_counter() - t_jvm0, 3)
    print(f"SparkSession ready (v{spark.version}, JVM startup={jvm_startup_sec}s)")

    all_tpl_rows: list[dict[str, Any]] = []
    all_freq_rows: list[dict[str, Any]] = []
    all_table_rows: list[dict[str, Any]] = []
    all_rel_rows: list[dict[str, Any]] = []
    all_edge_rows: list[dict[str, Any]] = []
    all_rw_rows: list[dict[str, Any]] = []
    all_unresolved: list[dict[str, Any]] = []
    all_dead_letters: list[dict[str, Any]] = []
    audit_runs: list[dict[str, Any]] = []
    validation_runs: list[dict[str, Any]] = []
    perf_runs: list[dict[str, Any]] = []

    try:
        for pr in prepared_runs:
            run_id = pr["run_id"]
            ds_key = pr["dataset"]
            wl_tag = f"{pr['workload_mix']}_{pr['split']}"
            cat_path = CAT_DIR / f"{ds_key}.json"
            cat = json.loads(cat_path.read_text(encoding="utf-8"))
            pq_out = PROC_DIR / "spark_outputs" / run_id

            res = run_spark_mining_job(
                spark,
                raw_workload_jsonl=pr["wl_jsonl"],
                catalog_json_path=cat_path,
                output_parquet_dir=pq_out,
                num_partitions=2,
            )

            # Audit reconciliation (zero silent drops)
            audit = reconcile_parse_audit(
                category_counts=pr["category_counts"],
                spark_input_workload_count=res["input_workload_count"],
                spark_parsed_count=res["parsed_count"],
                spark_dead_letter_count=res["dead_letter_count"],
                dead_letter_fail_threshold=dl_thresh,
            )
            audit_runs.append({"run_id": run_id, "dataset": ds_key, "workload_tag": wl_tag, **audit})

            # Independent ledger reconciliation
            ls = ledger_stats.get(run_id, {"total": 0, "ok": 0, "by_type": {}})
            mined_by_type: Counter[str] = Counter()
            for t in res["templates"]:
                mined_by_type[t["statement_type"]] += int(t["exec_count"])
            val = reconcile_against_ledger(
                ledger_total_ops=ls["total"],
                ledger_op_counts_by_type=ls["by_type"],
                mined_parsed_count=res["parsed_count"],
                mined_op_counts_by_type=dict(mined_by_type),
            )
            validation_runs.append({"run_id": run_id, "dataset": ds_key, "workload_tag": wl_tag, **val})

            # Build per-relationship & table profiles (incl. zero-access FKs + Phase 2 stats!)
            ds_snap_sha = snap_manifest.get("datasets", {}).get(ds_key, {}).get("pre_canonical_sha256")
            profs = build_profiles_from_mined_templates(
                dataset=ds_key,
                workload_tag=wl_tag,
                source_log_sha256=pr["raw_log_sha256_verified"],
                catalog=cat,
                mined_templates=res["templates"],
                total_workload_ops=res["parsed_count"],
                parser_version=parser_ver,
                dataset_snapshot_fingerprint=ds_snap_sha,
                phase2_rel_stats=p2_rel_by_ds.get(ds_key, {}),
            )
            all_table_rows.extend(profs["table_profiles"])
            all_rel_rows.extend(profs["relationship_profiles"])
            all_edge_rows.extend(profs["join_edges"])
            all_rw_rows.append(profs["read_write_summary"])

            for t in res["templates"]:
                row_meta = {
                    "dataset": ds_key,
                    "workload_tag": wl_tag,
                    "run_id": run_id,
                    "template_fingerprint": t["template_fingerprint"],
                    "statement_type": t["statement_type"],
                    "exec_count": int(t["exec_count"]),
                    "share_of_workload": round(int(t["exec_count"]) / res["parsed_count"], 5) if res["parsed_count"] else 0.0,
                    "join_count": int(t["join_count"]),
                    "tables_accessed_json": t["tables_accessed_json"],
                    "write_target_table": t["write_target_table"],
                    "aggregates_json": t["aggregates_json"],
                    "canonical_sql": t["canonical_sql"],
                    "source_log_sha256": pr["raw_log_sha256_verified"],
                    "parser_version": parser_ver,
                    "provenance_tag": "OBSERVED_LOG",
                }
                all_tpl_rows.append(row_meta)
                all_freq_rows.append({
                    "dataset": ds_key,
                    "workload_tag": wl_tag,
                    "template_fingerprint": t["template_fingerprint"],
                    "statement_type": t["statement_type"],
                    "exec_count": int(t["exec_count"]),
                    "share_of_workload": row_meta["share_of_workload"],
                    "provenance_tag": "OBSERVED_LOG",
                })

            # Collect dead letters & unresolved joins from Spark Parquet
            if res["dead_letters"]:
                for dl in res["dead_letters"]:
                    all_dead_letters.append({"run_id": run_id, "dataset": ds_key, **dl})

            pq_parsed = pq.read_table(res["parsed_parquet"], columns=["unresolved_joins_json"])
            for raw_uj in pq_parsed.column("unresolved_joins_json").to_pylist():
                if raw_uj and raw_uj != "[]":
                    for uj in json.loads(raw_uj):
                        all_unresolved.append({"run_id": run_id, "dataset": ds_key, **uj})

            perf_runs.append({
                "run_id": run_id,
                "dataset": ds_key,
                "workload_tag": wl_tag,
                "input_records": res["input_workload_count"],
                "parsed_records": res["parsed_count"],
                "dead_letters": res["dead_letter_count"],
                "templates_found": res["template_count"],
                "processing_sec": res["processing_sec"],
                "records_per_sec": round(res["input_workload_count"] / res["processing_sec"], 1) if res["processing_sec"] > 0 else 0.0,
                "provenance_tag": "OBSERVED_LOG",
            })
            print(
                f"  [{run_id}] in={res['input_workload_count']} parsed={res['parsed_count']} "
                f"dl={res['dead_letter_count']} tpls={res['template_count']} "
                f"audit={audit['status']} ledger={val['status']} sec={res['processing_sec']}"
            )

        # Step 3: Scalability evaluation with repetitions (replay-expanded synthetic logs, clearly labeled!)
        scalability_results: list[dict[str, Any]] = []
        if args.skip_scalability and (ART_MINER_DIR / "mining_performance.json").exists():
            prev_perf = json.loads((ART_MINER_DIR / "mining_performance.json").read_text(encoding="utf-8"))
            scalability_results = prev_perf.get("scalability_replay_expanded", [])
        elif not args.skip_scalability and prepared_runs:
            import statistics

            base_pr = next((p for p in prepared_runs if p["dataset"] == "sakila" and p["workload_mix"] == "balanced"), prepared_runs[0])
            base_cat = CAT_DIR / f"{base_pr['dataset']}.json"
            base_tpl_counts = {
                t["template_fingerprint"]: int(t["exec_count"])
                for t in all_tpl_rows
                if t["run_id"] == base_pr["run_id"]
            }
            targets = [int(x) for x in cfg["scalability"]["replay_targets"] if int(x) <= args.max_scale]
            for target_n in targets:
                vm_now = psutil.virtual_memory()
                if vm_now.available / (1024**3) < float(cfg["spark"]["min_free_ram_gb_hard_stop"]):
                    print(f"  [SCALE {target_n}] SKIPPED low RAM ({vm_now.available/(1024**3):.2f}GB free)")
                    scalability_results.append({
                        "target_records": target_n,
                        "status": "SKIPPED_LOW_RAM",
                        "avail_ram_gb": round(vm_now.available / (1024**3), 2),
                    })
                    continue
                rep_jsonl = PROC_DIR / f"replay_scale_{target_n}.jsonl"
                actual_n = _build_replay_expanded_jsonl(base_pr["wl_jsonl"], rep_jsonl, target_n)
                parts = 2 if target_n <= 10000 else 4
                n_reps = min(2, args.scale_repeats) if target_n >= 100000 else args.scale_repeats
                scale_factor = actual_n // sum(base_tpl_counts.values()) if base_tpl_counts else 0
                trial_times: list[float] = []
                trial_rps: list[float] = []
                trial_ram_after: list[float] = []
                counts_match_all = True
                last_sres: dict[str, Any] = {}
                for rep_i in range(1, n_reps + 1):
                    sres = run_spark_mining_job(
                        spark,
                        raw_workload_jsonl=rep_jsonl,
                        catalog_json_path=base_cat,
                        output_parquet_dir=PROC_DIR / "spark_outputs" / f"scale_{target_n}",
                        num_partitions=parts,
                    )
                    last_sres = sres
                    vm_a = psutil.virtual_memory()
                    trial_times.append(sres["processing_sec"])
                    trial_rps.append(round(actual_n / sres["processing_sec"], 1) if sres["processing_sec"] > 0 else 0.0)
                    trial_ram_after.append(round(vm_a.available / (1024**3), 2))
                    obs_tpl = {t["template_fingerprint"]: int(t["exec_count"]) for t in sres["templates"]}
                    exp_tpl = {k: v * scale_factor for k, v in base_tpl_counts.items()}
                    if obs_tpl != exp_tpl:
                        counts_match_all = False
                med_sec = round(float(statistics.median(trial_times)), 3)
                std_sec = round(float(statistics.stdev(trial_times)), 3) if len(trial_times) > 1 else 0.0
                scalability_results.append({
                    "target_records": target_n,
                    "actual_records": actual_n,
                    "parsed_records": last_sres["parsed_count"],
                    "dead_letters": last_sres["dead_letter_count"],
                    "templates_found": last_sres["template_count"],
                    "scaled_counts_exact_match": counts_match_all,
                    "partitions": parts,
                    "repetitions": n_reps,
                    "trial_processing_sec": trial_times,
                    "median_processing_sec": med_sec,
                    "min_processing_sec": min(trial_times),
                    "max_processing_sec": max(trial_times),
                    "stddev_processing_sec": std_sec,
                    "processing_sec": med_sec,
                    "records_per_sec": round(actual_n / med_sec, 1) if med_sec > 0 else 0.0,
                    "trial_records_per_sec": trial_rps,
                    "avail_ram_before_gb": round(vm_now.available / (1024**3), 2),
                    "avail_ram_after_trials_gb": trial_ram_after,
                    "status": "PASS" if (last_sres["parsed_count"] == actual_n and counts_match_all) else "FAIL",
                    "provenance_tag": str(cfg["scalability"]["provenance_label"]),
                })
                print(
                    f"  [SCALE {target_n}] reps={n_reps} median={med_sec}s std={std_sec}s "
                    f"rps={scalability_results[-1]['records_per_sec']} exact_scaled={counts_match_all}"
                )
    finally:
        spark.stop()

    # Step 4: Write consolidated deterministic artifacts under artifacts/miner/
    ART_MINER_DIR.mkdir(parents=True, exist_ok=True)
    _write_csv(ART_MINER_DIR / "query_templates.csv", all_tpl_rows)
    pq.write_table(pa.Table.from_pylist(all_tpl_rows), ART_MINER_DIR / "query_templates.parquet")
    _write_csv(ART_MINER_DIR / "query_frequency.csv", all_freq_rows)
    _write_csv(ART_MINER_DIR / "table_access_profiles.csv", all_table_rows)
    pq.write_table(pa.Table.from_pylist(all_edge_rows), ART_MINER_DIR / "join_edges.parquet")
    _write_csv(ART_MINER_DIR / "read_write_profiles.csv", all_rw_rows)

    # Relationship profiles (JSON, CSV, Parquet — flatten list/dict fields for CSV/Parquet)
    rel_flat = [
        {
            **r,
            "join_types_seen": ",".join(r["join_types_seen"]),
            "template_fingerprints": ",".join(r["template_fingerprints"]),
            "updated_column_freqs": json.dumps(r["updated_column_freqs"], sort_keys=True),
        }
        for r in all_rel_rows
    ]
    _write_json(ART_MINER_DIR / "relationship_workload_profiles.json", all_rel_rows)
    _write_csv(ART_MINER_DIR / "relationship_workload_profiles.csv", rel_flat)
    pq.write_table(pa.Table.from_pylist(rel_flat), ART_MINER_DIR / "relationship_workload_profiles.parquet")

    # Consolidated parsed_queries.parquet across all runs (compact schema)
    parsed_tables = []
    for pr in prepared_runs:
        pq_path = PROC_DIR / "spark_outputs" / pr["run_id"] / "parsed_queries.parquet"
        if pq_path.exists():
            parsed_tables.append(pq.read_table(pq_path))
    if parsed_tables:
        pq.write_table(pa.concat_tables(parsed_tables), ART_MINER_DIR / "parsed_queries.parquet")

    _write_json(ART_MINER_DIR / "unresolved_relationships.json", {
        "total_unresolved": len(all_unresolved),
        "records": all_unresolved[:200],
    })
    dl_path = ART_MINER_DIR / "dead_letter_records.jsonl"
    with dl_path.open("w", encoding="utf-8") as fh:
        for dl in all_dead_letters:
            fh.write(json.dumps(dl) + "\n")

    all_audits_pass = all(a["status"] == "PASS" for a in audit_runs)
    all_val_pass = all(v["status"] == "PASS" for v in validation_runs)

    _write_json(ART_MINER_DIR / "parsing_audit.json", {
        "generated_at_utc": _utc_now(),
        "status": "PASS" if all_audits_pass else "FAIL",
        "total_runs": len(audit_runs),
        "runs": audit_runs,
        "total_dead_letters": len(all_dead_letters),
        "total_unresolved_joins": len(all_unresolved),
    })
    _write_json(ART_MINER_DIR / "mining_validation.json", {
        "generated_at_utc": _utc_now(),
        "status": "PASS" if all_val_pass else "MISMATCH",
        "total_runs": len(validation_runs),
        "runs": validation_runs,
        "note": "Client execution ledger was NOT fed into the Spark miner; used strictly for independent post-mining reconciliation.",
    })
    _write_json(ART_MINER_DIR / "mining_performance.json", {
        "generated_at_utc": _utc_now(),
        "jvm_startup_sec": jvm_startup_sec,
        "driver_memory": args.driver_memory,
        "master": str(cfg["spark"]["master"]),
        "observed_runs": perf_runs,
        "scalability_replay_expanded": scalability_results,
    })

    print(
        f"\nMINER COMPLETE: runs={len(audit_runs)} audits_pass={all_audits_pass} "
        f"ledger_pass={all_val_pass} dead_letters={len(all_dead_letters)} unresolved={len(all_unresolved)}"
    )
    return 0 if (all_audits_pass and all_val_pass) else 1


if __name__ == "__main__":
    raise SystemExit(main())
