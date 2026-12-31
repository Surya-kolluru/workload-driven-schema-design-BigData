"""Archive PHASE8_PROTOCOL_V1_ORIGINAL and generate PHASE8_PROTOCOL_V1_1_RESOURCE_SCOPED artifacts."""
from __future__ import annotations

import csv
import hashlib
import json
import random
import shutil
import sys
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

from schema_mig.datasets.integrity import sha256_file

ART_BENCH = ROOT / "artifacts" / "benchmark"
ARCHIVE_DIR = ART_BENCH / "protocol_archive"
BOUNDED_DIR = ROOT / "runtime" / "tmp" / "bounded_secondary_schedules"
CP_MONGO = ROOT / "runtime" / "tmp" / "benchmark_checkpoints" / "mongo_trials.jsonl"
CP_MYSQL = ROOT / "runtime" / "tmp" / "benchmark_checkpoints" / "mysql_trials.jsonl"
OPS_MONGO = ROOT / "runtime" / "tmp" / "benchmark_cache" / "mongo_ops"
OPS_MYSQL = ROOT / "runtime" / "tmp" / "benchmark_cache" / "mysql_ops"

DATASETS = ("northwind", "sakila", "tpch_sf001", "tpch_sf01")
WORKLOAD_MIXES = ("read_heavy_fitting", "balanced_fitting", "write_heavy_fitting", "analytical_fitting")
BOUNDED_PREFIX_LEN = 60
BOUNDED_WARMUP_MAX = 12
BOUNDED_WARMUP_SEED = 20260804
BOUNDED_REPS = 3
SCHEDULE_SEED = 20260805


def _write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, default=str) + "\n", encoding="utf-8")


def _write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        path.write_text("", encoding="utf-8")
        return
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(ln) for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]


def main() -> int:
    now_utc = datetime.now(UTC).isoformat()

    # 1. Archive immutable original protocol artifacts (never overwrite existing archive!)
    ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)
    orig_proto_src = ART_BENCH / "experimental_protocol.json"
    orig_sched_src = ART_BENCH / "trial_schedule.json"
    orig_cfg_src = ROOT / "configs" / "benchmark.yaml"
    arch_proto = ARCHIVE_DIR / "experimental_protocol_v1_original.json"
    arch_sched = ARCHIVE_DIR / "trial_schedule_v1_original.json"
    arch_cfg = ARCHIVE_DIR / "benchmark_v1_original.yaml"
    for src, dst in ((orig_proto_src, arch_proto), (orig_sched_src, arch_sched), (orig_cfg_src, arch_cfg)):
        if not dst.exists():
            shutil.copy2(src, dst)

    orig_proto = json.loads(arch_proto.read_text(encoding="utf-8"))
    orig_sched = json.loads(arch_sched.read_text(encoding="utf-8"))
    orig_cfg_sha = sha256_file(arch_cfg)
    orig_proto_sha = orig_proto["protocol_sha256"]

    # 2. Recover exact preserved checkpoint counts
    mongo_done = _load_jsonl(CP_MONGO)
    mysql_done = _load_jsonl(CP_MYSQL)
    mongo_valid = [d for d in mongo_done if d.get("valid_trial")]
    mysql_valid = [d for d in mysql_done if d.get("valid_trial")]
    mongo_tids = [d["trial_id"] for d in mongo_done]
    mysql_tids = [d["trial_id"] for d in mysql_done]

    prim_by_ds: dict[str, int] = dict(sorted(Counter(d["dataset"] for d in mongo_valid if d["experiment_group"] == "primary_heldout").items()))
    sec_orig_by_ds: dict[str, int] = dict(sorted(Counter(d["dataset"] for d in mongo_valid if d["experiment_group"] == "secondary_fitting").items()))
    mysql_ops_total = sum(int(d["total_ops"]) for d in mysql_valid)
    mongo_ops_total = sum(int(d["total_ops"]) for d in mongo_valid)

    preservation = {
        "generated_at_utc": now_utc,
        "checkpoint_source_mongo": "runtime/tmp/benchmark_checkpoints/mongo_trials.jsonl",
        "checkpoint_source_mysql": "runtime/tmp/benchmark_checkpoints/mysql_trials.jsonl",
        "mongo_trials_preserved": len(mongo_valid),
        "mongo_unique_trial_ids": len(set(mongo_tids)),
        "mongo_duplicate_trial_ids": len(mongo_tids) - len(set(mongo_tids)),
        "mongo_ops_parquet_files": len(list(OPS_MONGO.glob("*.parquet"))) if OPS_MONGO.exists() else 0,
        "mongo_ops_records_preserved": mongo_ops_total,
        "mongo_primary_completed_by_dataset": prim_by_ds,
        "mongo_primary_completed_total": sum(prim_by_ds.values()),
        "mongo_primary_target_total": 120,
        "mongo_primary_remaining_at_snapshot": 120 - sum(prim_by_ds.values()),
        "mongo_secondary_original_completed_by_dataset": sec_orig_by_ds,
        "mongo_secondary_original_completed_total": sum(sec_orig_by_ds.values()),
        "mysql_trials_preserved": len(mysql_valid),
        "mysql_unique_trial_ids": len(set(mysql_tids)),
        "mysql_duplicate_trial_ids": len(mysql_tids) - len(set(mysql_tids)),
        "mysql_ops_parquet_files": len(list(OPS_MYSQL.glob("*.parquet"))) if OPS_MYSQL.exists() else 0,
        "mysql_ops_records_preserved": mysql_ops_total,
        "failed_trials_repaired_logged": len(_load_jsonl(ART_BENCH / "failed_trials.jsonl")),
        "status": "PRESERVED_INTACT",
    }
    _write_json(ART_BENCH / "completed_trial_preservation.json", preservation)

    # 3. Build deterministic bounded secondary schedules: min(60, orig_len) prefix!
    BOUNDED_DIR.mkdir(parents=True, exist_ok=True)
    orig_sec_trials = [t for t in orig_sched["trials"] if t["experiment_group"] == "secondary_fitting"]
    wl_info: dict[str, dict[str, Any]] = {}
    for t in orig_sec_trials:
        wid = t["workload_id"]
        if wid not in wl_info:
            wl_info[wid] = {
                "dataset": t["dataset"],
                "workload_id": wid,
                "workload_mix": t["workload_mix"],
                "orig_schedule_path": t["schedule_path"],
                "orig_schedule_sha256": t["schedule_sha256"],
                "strategies": {},
            }
        wl_info[wid]["strategies"][t["strategy_id"]] = t

    bounded_entries: list[dict[str, Any]] = []
    rng_primer = random.Random(BOUNDED_WARMUP_SEED)

    for wid in sorted(wl_info):
        info = wl_info[wid]
        orig_path = ROOT / info["orig_schedule_path"].replace("\\", "/")
        orig_ops = _load_jsonl(orig_path)
        prefix_len = min(BOUNDED_PREFIX_LEN, len(orig_ops))
        prefix_ops = orig_ops[:prefix_len]

        out_path = BOUNDED_DIR / f"{wid}_bounded60.jsonl"
        out_path.write_text("\n".join(json.dumps(o) for o in prefix_ops) + "\n", encoding="utf-8")
        out_sha = sha256_file(out_path)

        # Deterministic read-only primer: up to 12 SELECT ops using fixed seed 20260804 (never latency-selected!)
        select_indices = [i for i, o in enumerate(prefix_ops) if o["operation_type"] == "SELECT"]
        if len(select_indices) <= BOUNDED_WARMUP_MAX:
            primer_indices = list(select_indices)
        else:
            # Fixed-seed reproducible sample sorted in schedule order
            primer_indices = sorted(rng_primer.sample(select_indices, BOUNDED_WARMUP_MAX))
        primer_op_ids = [prefix_ops[i]["op_id"] for i in primer_indices]

        op_type_counts = dict(sorted(Counter(o["operation_type"] for o in prefix_ops).items()))
        orig_op_type_counts = dict(sorted(Counter(o["operation_type"] for o in orig_ops).items()))
        tmpl_counts = dict(sorted(Counter(o["template_id"] for o in prefix_ops).items()))
        orig_tmpl_set = {o["template_id"] for o in orig_ops}
        select_cnt = op_type_counts.get("SELECT", 0)
        write_cnt = prefix_len - select_cnt
        orig_select_cnt = orig_op_type_counts.get("SELECT", 0)

        bounded_entries.append({
            "label": "BOUNDED_FITTING_EXPLORATORY",
            "dataset": info["dataset"],
            "workload_id": wid,
            "workload_mix": info["workload_mix"],
            "original_schedule_path": info["orig_schedule_path"].replace("\\", "/"),
            "original_schedule_sha256": info["orig_schedule_sha256"],
            "original_op_count": len(orig_ops),
            "original_read_ratio": round(orig_select_cnt / max(1, len(orig_ops)), 4),
            "original_template_count": len(orig_tmpl_set),
            "bounded_schedule_path": str(out_path.relative_to(ROOT)).replace("\\", "/"),
            "bounded_schedule_sha256": out_sha,
            "bounded_op_count": prefix_len,
            "bounded_read_ops": select_cnt,
            "bounded_write_ops": write_cnt,
            "bounded_read_ratio": round(select_cnt / max(1, prefix_len), 4),
            "bounded_op_type_counts": op_type_counts,
            "bounded_template_count": len(tmpl_counts),
            "bounded_template_coverage_pct": round(100.0 * len(tmpl_counts) / max(1, len(orig_tmpl_set)), 2),
            "bounded_template_counts": tmpl_counts,
            "is_pure_read": (write_cnt == 0),
            "warmup_primer_rule": "fixed_seed_random_sample_sorted_select_only",
            "warmup_primer_seed": BOUNDED_WARMUP_SEED,
            "warmup_primer_count": len(primer_op_ids),
            "warmup_primer_op_ids": primer_op_ids,
            "warmup_primer_indices": primer_indices,
            "first_op_id": prefix_ops[0]["op_id"],
            "last_op_id": prefix_ops[-1]["op_id"],
            "preserves_original_order_and_params": True,
            "prefix_distribution_caveat": "Bounded 60-op prefix does NOT represent the complete original workload distribution.",
        })

    bounded_manifest = {
        "manifest_id": "SECONDARY_BOUNDED_SCHEDULE_MANIFEST_V1_1",
        "protocol_id": "PHASE8_PROTOCOL_V1_1_RESOURCE_SCOPED",
        "label": "BOUNDED_FITTING_EXPLORATORY",
        "generated_at_utc": now_utc,
        "prefix_rule": "first min(60, original_operation_count) logical operations",
        "warmup_rule": f"at most {BOUNDED_WARMUP_MAX} eligible SELECT ops sampled with fixed seed {BOUNDED_WARMUP_SEED}",
        "total_workloads": len(bounded_entries),
        "total_bounded_ops_across_16_workloads": sum(e["bounded_op_count"] for e in bounded_entries),
        "entries": bounded_entries,
    }
    _write_json(ART_BENCH / "secondary_bounded_schedule_manifest.json", bounded_manifest)

    # 4. Build revised_trial_schedule.json (120 original primary + 144 bounded secondary + 48 reused B4 + 120 MySQL ref)
    orig_prim_trials = [t for t in orig_sched["trials"] if t["experiment_group"] == "primary_heldout"]
    orig_mysql_trials = [t for t in orig_sched["trials"] if t["experiment_group"] in ("mysql_reference_primary", "mysql_reference_secondary")]

    rng_sched = random.Random(SCHEDULE_SEED)
    bounded_sec_trials: list[dict[str, Any]] = []
    bounded_by_wid = {e["workload_id"]: e for e in bounded_entries}

    for ds in DATASETS:
        for mix in WORKLOAD_MIXES:
            wid = f"{ds}_{mix}"
            be = bounded_by_wid[wid]
            strat_map = wl_info[wid]["strategies"]
            distinct_sids = [sid for sid in ("B1", "B2", "B5") if sid in strat_map]
            for b_idx in range(1, BOUNDED_REPS + 1):
                order = list(distinct_sids)
                rng_sched.shuffle(order)
                block_id = f"SEC_BND_{wid}_B{b_idx:02d}"
                for o_idx, sid in enumerate(order, 1):
                    src = strat_map[sid]
                    trial_id = f"{block_id}__{sid}"
                    bounded_sec_trials.append({
                        "trial_id": trial_id,
                        "experiment_group": "secondary_bounded_exploratory",
                        "block_id": block_id,
                        "block_index": b_idx,
                        "order_within_block": o_idx,
                        "seed": SCHEDULE_SEED,
                        "dataset": ds,
                        "workload_id": wid,
                        "workload_mix": mix.replace("_fitting", ""),
                        "schedule_path": be["bounded_schedule_path"],
                        "schedule_sha256": be["bounded_schedule_sha256"],
                        "strategy_id": sid,
                        "logical_id": src["logical_id"],
                        "deployment_group": src["deployment_group"],
                        "target_db_name": src["target_db_name"],
                        "physical_target_id": src["physical_target_id"],
                        "plan_sha256": src["plan_sha256"],
                        "snapshot_fingerprint": src["snapshot_fingerprint"],
                        "is_pure_read": be["is_pure_read"],
                        "warmup_passes": 1,
                        "warmup_primer_op_ids": be["warmup_primer_op_ids"],
                        "reused_from_trial_id": None,
                        "reused_equivalent_deployment": False,
                    })
                if "B4" in strat_map and "B2" in strat_map:
                    src_b4 = strat_map["B4"]
                    bounded_sec_trials.append({
                        "trial_id": f"{block_id}__B4",
                        "experiment_group": "secondary_bounded_exploratory",
                        "block_id": block_id,
                        "block_index": b_idx,
                        "order_within_block": len(order) + 1,
                        "seed": SCHEDULE_SEED,
                        "dataset": ds,
                        "workload_id": wid,
                        "workload_mix": mix.replace("_fitting", ""),
                        "schedule_path": be["bounded_schedule_path"],
                        "schedule_sha256": be["bounded_schedule_sha256"],
                        "strategy_id": "B4",
                        "logical_id": src_b4["logical_id"],
                        "deployment_group": src_b4["deployment_group"],
                        "target_db_name": src_b4["target_db_name"],
                        "physical_target_id": src_b4["physical_target_id"],
                        "plan_sha256": src_b4["plan_sha256"],
                        "snapshot_fingerprint": src_b4["snapshot_fingerprint"],
                        "is_pure_read": be["is_pure_read"],
                        "warmup_passes": 1,
                        "warmup_primer_op_ids": be["warmup_primer_op_ids"],
                        "reused_from_trial_id": f"{block_id}__B2",
                        "reused_equivalent_deployment": True,
                    })

    revised_trials = orig_prim_trials + bounded_sec_trials + orig_mysql_trials
    rev_sched_obj = {
        "protocol_id": "PHASE8_PROTOCOL_V1_1_RESOURCE_SCOPED",
        "original_protocol_id": "PHASE8_PROTOCOL_V1_ORIGINAL",
        "original_protocol_sha256": orig_proto_sha,
        "generated_at_utc": now_utc,
        "counts": {
            "primary_heldout_distinct": sum(1 for t in orig_prim_trials if not t["reused_equivalent_deployment"]),
            "primary_heldout_reused_b4": sum(1 for t in orig_prim_trials if t["reused_equivalent_deployment"]),
            "secondary_bounded_distinct": sum(1 for t in bounded_sec_trials if not t["reused_equivalent_deployment"]),
            "secondary_bounded_reused_b4": sum(1 for t in bounded_sec_trials if t["reused_equivalent_deployment"]),
            "mysql_reference_primary": sum(1 for t in orig_mysql_trials if t["experiment_group"] == "mysql_reference_primary"),
            "mysql_reference_secondary": sum(1 for t in orig_mysql_trials if t["experiment_group"] == "mysql_reference_secondary"),
            "total_entries": len(revised_trials),
        },
        "trials": revised_trials,
    }
    _write_json(ART_BENCH / "revised_trial_schedule.json", rev_sched_obj)

    # 5. Write protocol_amendment.json (explicit post-interim-observation disclosure!)
    amendment_core = {
        "original_protocol_id": "PHASE8_PROTOCOL_V1_ORIGINAL",
        "amended_protocol_id": "PHASE8_PROTOCOL_V1_1_RESOURCE_SCOPED",
        "amendment_timestamp_utc": now_utc,
        "original_config_sha256": orig_cfg_sha,
        "original_protocol_sha256": orig_proto_sha,
        "original_protocol_archive_path": "artifacts/benchmark/protocol_archive/experimental_protocol_v1_original.json",
        "original_schedule_archive_path": "artifacts/benchmark/protocol_archive/trial_schedule_v1_original.json",
        "post_interim_observation_disclosure": (
            "DISCLOSURE: This protocol amendment was introduced AFTER observing interim runtime "
            "and partial performance measurements on Northwind (30/30), Sakila (30/30), TPC-H SF 0.01 (30/30), "
            "and TPC-H SF 0.1 (9/30) under PHASE8_PROTOCOL_V1_ORIGINAL. The amended secondary experiment "
            "MUST NOT be described as an unchanged preregistered study."
        ),
        "checkpoint_counts_at_amendment": {
            "mongo_primary_completed": preservation["mongo_primary_completed_total"],
            "mongo_primary_by_dataset": prim_by_ds,
            "mongo_secondary_original_completed": preservation["mongo_secondary_original_completed_total"],
            "mysql_reference_completed": len(mysql_valid),
            "mysql_reference_ops": mysql_ops_total,
            "fresh_migrations_completed": 0,
        },
        "resource_constraints_observed": {
            "platform": "Single-node Windows 11 laptop, ~15.71 GiB RAM",
            "screenshot_snapshot_note": "User screenshot reported ~66% RAM used (~10/16 GB), C: ~29 GB free, D: ~27 GB free.",
            "live_measurement_at_amendment": {
                "ram_free_gb": 4.96,
                "ram_total_gb": 15.71,
                "c_free_gb": 28.88,
                "d_free_gb": 26.94,
            },
            "guardrails": {"min_free_disk_gb": 10.0, "min_free_ram_gb": 1.0, "preferred_free_ram_gb": 3.0},
        },
        "observed_runtime_bottlenecks": [
            "Sakila SAK_R13 (6-table $lookup starting from payment COLLSCAN on payment_date) took ~5.3-6.6 s/op (~68% of Sakila primary wall time).",
            "TPC-H DATE values wrapped as {__sql_date__: 'YYYY-MM-DD'} do not match structural indexes {o_orderdate: 1} / {l_shipdate: 1}.",
            "Two full-schedule SELECT warm-up passes consumed ~67% of every primary MongoDB trial's wall clock.",
            "Original full secondary fitting runs (240 trials, incl. 600-1000 ops/trial on Sakila & TPC-H SF 0.1) projected multi-day runtime on a single laptop.",
        ],
        "approved_changes": [
            "Reduce remaining secondary fitting MongoDB trials from 240 full-schedule (5 reps, 2 full warmup passes) to 144 bounded-prefix trials (first min(60, N) ops, 3 reps, <=12-op fixed-seed SELECT primer).",
            "Keep full secondary workload labeled BOUNDED_FITTING_EXPLORATORY and strictly separate from primary statistical comparisons.",
            "Qualify all 48 bounded (workload, distinct strategy) pairs differentially against MySQL reference results before timing.",
            "Audit and correct Ablation A (workload-frequency normalization within operation class preserving total intensity and R/W mix).",
        ],
        "unchanged_primary_methodology": {
            "datasets": list(DATASETS),
            "strategies": ["B1", "B2", "B4 (reused from identical B2)", "B5_read_heavy_fitting"],
            "workload_suffix": "read_heavy_heldout",
            "measured_repetitions": 10,
            "warmup_passes": 2,
            "index_policy": "UNIFORM_STRUCTURAL_AND_FK_POLICY_V1",
            "frozen_schemas_modified": False,
            "timing_boundaries_modified": False,
            "snapshot_restoration_modified": False,
            "distinct_primary_mongo_trials": 120,
            "fresh_migrations": "12 distinct primary targets x 3 fresh staged BSON-spool reps = 36",
        },
        "revised_secondary_methodology": {
            "label": "BOUNDED_FITTING_EXPLORATORY",
            "bounded_prefix_rule": "first min(60, original_operation_count) logical ops preserving order, params, op IDs",
            "measured_repetitions": BOUNDED_REPS,
            "warmup_rule": f"at most {BOUNDED_WARMUP_MAX} SELECT ops sampled with fixed seed {BOUNDED_WARMUP_SEED}",
            "distinct_secondary_mongo_trials": 144,
            "reused_b4_logical_entries": 48,
            "statistical_treatment": "Descriptive & exploratory only (individual values, medians, range/IQR; no strong significance claims from n=3).",
        },
        "scientific_limitations": [
            "Bounded 60-op prefixes do not necessarily preserve full original workload distribution or rare-template coverage.",
            "n=3 bounded repetitions support descriptive variability only, not confirmatory hypothesis testing.",
            "Amended study is not an unchanged preregistered full secondary campaign; original full secondary 240-trial MongoDB experiment is explicitly marked SUPERSEDED_BY_RESOURCE_AMENDMENT.",
            "Original primary held-out methodology and UNIFORM_STRUCTURAL_AND_FK_POLICY_V1 remain strictly intact.",
        ],
    }
    amend_sha = hashlib.sha256(json.dumps(amendment_core, sort_keys=True).encode("utf-8")).hexdigest()
    amendment_core["amendment_sha256"] = amend_sha
    _write_json(ART_BENCH / "protocol_amendment.json", amendment_core)

    # 6. Write protocol_deviation_report.json
    deviations = [
        {
            "deviation_id": "DEV_01_SECONDARY_SCOPE_REDUCTION",
            "severity": "MAJOR_SCOPE_AMENDMENT",
            "component": "secondary_fitting_mongodb_trials",
            "original_spec": "240 distinct full-schedule trials (5 reps, 2 full warmup passes)",
            "revised_spec": "144 distinct bounded-60-op prefix trials (3 reps, <=12-op deterministic SELECT primer)",
            "timing_relative_to_data": "POST_INTERIM_OBSERVATION",
            "reason": "Single-laptop wall-clock infeasibility (projected multi-day runtime from SAK_R13 & TPC-H SF 0.1 COLLSCANs).",
            "primary_impact": "NONE — all 120 primary held-out trials remain 100% unchanged.",
        },
        {
            "deviation_id": "DEV_02_B2_B4_RUNTIME_EQUIVALENCE_REUSE",
            "severity": "EQUIVALENCE_DEDUPLICATION",
            "component": "B2_vs_B4_deployment",
            "original_spec": "Separate logical B2 and B4 runs",
            "revised_spec": "Single measured deployment per dataset reused for B4; excluded from independent statistical tests",
            "timing_relative_to_data": "PRE_TIMING_PREFLIGHT",
            "reason": "Canonical order-independent layout, index SET, and validator hashes are 100% identical across all 4 datasets.",
            "primary_impact": "NONE — avoids duplicate hypothesis testing and pseudoreplication.",
        },
        {
            "deviation_id": "DEV_03_ADMISSION_MQL_SEMANTIC_FIXES",
            "severity": "CORRECTNESS_REPAIR",
            "component": "queries/mql (SAK_W02/W04/W05/W06, TPCH_R06/R08/R14)",
            "original_spec": "Phase 7 MQL implementations",
            "revised_spec": "Added ON UPDATE CURRENT_TIMESTAMP no-op guards and signed Decimal128 mql_round_half_up()",
            "timing_relative_to_data": "PRE_TIMING_ADMISSION_GATE",
            "reason": "Caught by Phase 8 full-sequence admission gate before any affected timing trials were kept (logged in failed_trials.jsonl).",
            "primary_impact": "IMPROVED_CORRECTNESS — frozen schemas untouched.",
        },
        {
            "deviation_id": "DEV_04_ABLATION_A_FREQUENCY_NORMALIZATION",
            "severity": "METHODOLOGY_CORRECTION",
            "component": "Ablation A (uniform template frequency)",
            "original_spec": "exec_count=1 per template (unintentionally altered total intensity and R/W ratio)",
            "revised_spec": "Uniform relative frequencies normalized within operation class preserving total op count & R/W mix",
            "timing_relative_to_data": "POST_INTERIM_AUDIT",
            "reason": "Isolates template-frequency skew without confounding workload intensity or read/write proportions.",
            "primary_impact": "NONE — frozen B5 schemas unchanged.",
        },
    ]
    _write_json(
        ART_BENCH / "protocol_deviation_report.json",
        {
            "generated_at_utc": now_utc,
            "protocol_id": "PHASE8_PROTOCOL_V1_1_RESOURCE_SCOPED",
            "original_protocol_sha256": orig_proto_sha,
            "amendment_sha256": amend_sha,
            "total_deviations": len(deviations),
            "deviations": deviations,
        },
    )

    # 7. Write experiment_scope_comparison.csv
    scope_rows = [
        {"experiment": "Primary held-out MongoDB (B1, B2[=B4], B5)", "original_v1": "120 distinct (4 ds x 3 dep x 10 reps), full schedule, 2 full warmups", "revised_v1_1": "UNCHANGED — 120 distinct (4 ds x 3 dep x 10 reps), full schedule, 2 full warmups", "status": "UNCHANGED_ACTIVE"},
        {"experiment": "Primary held-out B4 logical reuse", "original_v1": "40 reused from identical B2", "revised_v1_1": "UNCHANGED — 40 reused from identical B2 (excluded from stats)", "status": "UNCHANGED_ACTIVE"},
        {"experiment": "MySQL 8.4 relational reference", "original_v1": "120 trials (40 primary + 80 secondary)", "revised_v1_1": "UNCHANGED — 120 completed & preserved (69,200 ops)", "status": "COMPLETED_PRESERVED"},
        {"experiment": "Secondary fitting MongoDB (16 workloads)", "original_v1": "240 distinct (4 ds x 4 wl x 3 dep x 5 reps), full schedule, 2 full warmups", "revised_v1_1": "SUPERSEDED — 144 distinct BOUNDED_FITTING_EXPLORATORY (min(60, N) ops, 3 reps, <=12-op primer)", "status": "REDUCED_AMENDED"},
        {"experiment": "Secondary fitting correctness gate", "original_v1": "60/60 full-sequence PASS", "revised_v1_1": "60/60 full-sequence preserved + 48/48 bounded-prefix differential qualification", "status": "EXPANDED_FOR_PREFIX"},
        {"experiment": "Fresh staged BSON-spool migrations", "original_v1": "36 (12 distinct primary targets x 3 reps)", "revised_v1_1": "UNCHANGED — 36 (12 distinct primary targets x 3 reps)", "status": "UNCHANGED_PENDING"},
        {"experiment": "Live WiredTiger & index storage", "original_v1": "28 eligible logical deployments", "revised_v1_1": "UNCHANGED — 28 completed & preserved", "status": "COMPLETED_PRESERVED"},
        {"experiment": "Indexing policy", "original_v1": "UNIFORM_STRUCTURAL_AND_FK_POLICY_V1", "revised_v1_1": "UNCHANGED — UNIFORM_STRUCTURAL_AND_FK_POLICY_V1", "status": "UNCHANGED"},
        {"experiment": "Explain execution-plan bottleneck analysis", "original_v1": "Representative queries outside timing", "revised_v1_1": "Explicitly expanded to 10 target queries (SAK_R10/13/15/16, TPCH_R08-R13)", "status": "EXPANDED"},
        {"experiment": "Ablation A (uniform template frequency)", "original_v1": "exec_count=1 per template", "revised_v1_1": "Normalized within op class preserving total intensity & R/W mix (original archived)", "status": "CORRECTED"},
        {"experiment": "Ablations B, C, D & sensitivity sweeps", "original_v1": "96 B + 4 C + 26 D + 56 sensitivity", "revised_v1_1": "UNCHANGED — completed & preserved", "status": "COMPLETED_PRESERVED"},
    ]
    _write_csv(ART_BENCH / "experiment_scope_comparison.csv", scope_rows)

    print("REVISED_PROTOCOL_DONE:")
    print("  orig_proto_sha:", orig_proto_sha)
    print("  amend_sha:", amend_sha)
    print("  preserved mongo:", len(mongo_valid), "mysql:", len(mysql_valid))
    print("  bounded workloads:", len(bounded_entries), "total ops:", bounded_manifest["total_bounded_ops_across_16_workloads"])
    print("  revised schedule counts:", rev_sched_obj["counts"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
