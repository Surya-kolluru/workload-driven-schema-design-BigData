"""Deterministic randomized-complete-block trial scheduler (Phase 8 — Section 10)."""
from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any

from schema_mig.benchmark.models import (
    BenchmarkConfig,
    DeploymentEquivalenceEntry,
    ScheduledTrial,
)
from schema_mig.datasets.db import PROJECT_ROOT

ART_WL = PROJECT_ROOT / "artifacts" / "workloads"
ART_OPT = PROJECT_ROOT / "artifacts" / "optimizer"
ART_VER = PROJECT_ROOT / "artifacts" / "verification"


def _load_schedule_meta() -> dict[tuple[str, str], dict[str, Any]]:
    mf = json.loads((ART_WL / "workload_partition_manifest.json").read_text(encoding="utf-8"))
    out: dict[tuple[str, str], dict[str, Any]] = {}
    for p in mf["partitions"]:
        if p.get("executed"):
            tag = str(p["workload_id"]).removeprefix(f"{p['dataset']}_")
            sp = PROJECT_ROOT / str(p["schedule_path"]).replace("\\", "/")
            rows = [json.loads(ln) for ln in sp.read_text(encoding="utf-8").splitlines() if ln.strip()]
            is_pure_read = all(r["operation_type"] == "SELECT" for r in rows)
            out[(p["dataset"], tag)] = {
                **p,
                "schedule_path_norm": str(p["schedule_path"]).replace("\\", "/"),
                "is_pure_read": is_pure_read,
                "op_count": len(rows),
            }
    return out


def _plan_sha_map() -> dict[str, str]:
    frozen = json.loads((ART_VER / "frozen_plan_verification.json").read_text(encoding="utf-8"))
    out: dict[str, str] = dict(frozen["baseline_plan_hashes"])
    for c in frozen["b5_frozen_plan_checks"]:
        out[f"{c['dataset']}/B5_{c['fitting_workload']}"] = c["plan_sha256"]
    return out


def build_trial_schedule(
    cfg: BenchmarkConfig,
    dep_entries: list[DeploymentEquivalenceEntry],
) -> list[ScheduledTrial]:
    """Generate fixed-seed randomized complete blocks for primary, secondary, and MySQL ref experiments."""
    rng = random.Random(int(cfg.seeds["trial_schedule_seed"]))
    sched_meta = _load_schedule_meta()
    plan_shas = _plan_sha_map()
    by_lid = {e.logical_id: e for e in dep_entries}

    ho_map_raw = json.loads((ART_OPT / "heldout_evaluation_mapping.json").read_text(encoding="utf-8"))["mappings"]
    ho_b5 = {m["dataset"]: m["selected_deployment_plan"] for m in ho_map_raw}

    trials: list[ScheduledTrial] = []

    # 1. Primary Held-Out MongoDB Experiment (10 blocks per dataset, 2 warmups)
    p_reps = int(cfg.primary_experiment["measured_repetitions"])
    p_warm = int(cfg.primary_experiment["warmup_passes"])
    for ds in cfg.primary_experiment["datasets"]:
        sm = sched_meta[(ds, str(cfg.primary_experiment["workload_suffix"]))]
        lids = [f"{ds}/B1", f"{ds}/B2", f"{ds}/B4", ho_b5[ds]]
        for b_idx in range(1, p_reps + 1):
            block_id = f"PRIM_{ds}_B{b_idx:02d}"
            # Identify distinct deployment representatives vs reused logical plans (e.g. B4 reusing B2)
            distinct_reps: list[DeploymentEquivalenceEntry] = []
            seen_g: dict[str, DeploymentEquivalenceEntry] = {}
            reused_pairs: list[tuple[DeploymentEquivalenceEntry, DeploymentEquivalenceEntry]] = []
            for lid in lids:
                ent = by_lid[lid]
                grp = str(ent.deployment_equivalence_group)
                if grp not in seen_g:
                    seen_g[grp] = ent
                    distinct_reps.append(ent)
                else:
                    reused_pairs.append((ent, seen_g[grp]))

            rng.shuffle(distinct_reps)
            rep_trial_id_map: dict[str, str] = {}
            for pos, ent in enumerate(distinct_reps, 1):
                tid = f"{block_id}__{ent.strategy_id}"
                rep_trial_id_map[str(ent.deployment_equivalence_group)] = tid
                trials.append(
                    ScheduledTrial(
                        trial_id=tid,
                        experiment_group="primary_heldout",
                        block_id=block_id,
                        block_index=b_idx,
                        order_within_block=pos,
                        seed=int(cfg.seeds["trial_schedule_seed"]),
                        dataset=ds,
                        workload_id=sm["workload_id"],
                        workload_mix=sm["workload_mix"],
                        schedule_path=sm["schedule_path_norm"],
                        schedule_sha256=sm["schedule_sha256"],
                        strategy_id=ent.strategy_id,
                        logical_id=ent.logical_id,
                        deployment_group=str(ent.deployment_equivalence_group),
                        target_db_name=str(ent.target_db_name),
                        physical_target_id=str(ent.physical_target_id),
                        plan_sha256=plan_shas[ent.logical_id],
                        snapshot_fingerprint=sm["snapshot_fingerprint"],
                        is_pure_read=bool(sm["is_pure_read"]),
                        warmup_passes=p_warm,
                        reused_from_trial_id=None,
                        reused_equivalent_deployment=False,
                    )
                )
            for pos_off, (ent, rep_ent) in enumerate(reused_pairs, len(distinct_reps) + 1):
                trials.append(
                    ScheduledTrial(
                        trial_id=f"{block_id}__{ent.strategy_id}",
                        experiment_group="primary_heldout",
                        block_id=block_id,
                        block_index=b_idx,
                        order_within_block=pos_off,
                        seed=int(cfg.seeds["trial_schedule_seed"]),
                        dataset=ds,
                        workload_id=sm["workload_id"],
                        workload_mix=sm["workload_mix"],
                        schedule_path=sm["schedule_path_norm"],
                        schedule_sha256=sm["schedule_sha256"],
                        strategy_id=ent.strategy_id,
                        logical_id=ent.logical_id,
                        deployment_group=str(ent.deployment_equivalence_group),
                        target_db_name=str(ent.target_db_name),
                        physical_target_id=str(ent.physical_target_id),
                        plan_sha256=plan_shas[ent.logical_id],
                        snapshot_fingerprint=sm["snapshot_fingerprint"],
                        is_pure_read=bool(sm["is_pure_read"]),
                        warmup_passes=0,
                        reused_from_trial_id=rep_trial_id_map[str(rep_ent.deployment_equivalence_group)],
                        reused_equivalent_deployment=True,
                    )
                )

    # 2. Secondary Fitting-Workload MongoDB Experiment (5 blocks per dataset×workload, 2 warmups)
    s_reps = int(cfg.secondary_experiment["measured_repetitions"])
    s_warm = int(cfg.secondary_experiment["warmup_passes"])
    for ds in cfg.secondary_experiment["datasets"]:
        for wtag in cfg.secondary_experiment["workloads"]:
            sm = sched_meta[(ds, wtag)]
            lids = [f"{ds}/B1", f"{ds}/B2", f"{ds}/B4", f"{ds}/B5_{wtag}"]
            for b_idx in range(1, s_reps + 1):
                block_id = f"SEC_{ds}_{wtag}_B{b_idx:02d}"
                distinct_reps = []
                seen_g = {}
                reused_pairs = []
                for lid in lids:
                    ent = by_lid[lid]
                    grp = str(ent.deployment_equivalence_group)
                    if grp not in seen_g:
                        seen_g[grp] = ent
                        distinct_reps.append(ent)
                    else:
                        reused_pairs.append((ent, seen_g[grp]))
                rng.shuffle(distinct_reps)
                rep_trial_id_map = {}
                for pos, ent in enumerate(distinct_reps, 1):
                    tid = f"{block_id}__{ent.strategy_id}"
                    rep_trial_id_map[str(ent.deployment_equivalence_group)] = tid
                    trials.append(
                        ScheduledTrial(
                            trial_id=tid,
                            experiment_group="secondary_fitting",
                            block_id=block_id,
                            block_index=b_idx,
                            order_within_block=pos,
                            seed=int(cfg.seeds["trial_schedule_seed"]),
                            dataset=ds,
                            workload_id=sm["workload_id"],
                            workload_mix=sm["workload_mix"],
                            schedule_path=sm["schedule_path_norm"],
                            schedule_sha256=sm["schedule_sha256"],
                            strategy_id=ent.strategy_id,
                            logical_id=ent.logical_id,
                            deployment_group=str(ent.deployment_equivalence_group),
                            target_db_name=str(ent.target_db_name),
                            physical_target_id=str(ent.physical_target_id),
                            plan_sha256=plan_shas[ent.logical_id],
                            snapshot_fingerprint=sm["snapshot_fingerprint"],
                            is_pure_read=bool(sm["is_pure_read"]),
                            warmup_passes=s_warm,
                            reused_from_trial_id=None,
                            reused_equivalent_deployment=False,
                        )
                    )
                for pos_off, (ent, rep_ent) in enumerate(reused_pairs, len(distinct_reps) + 1):
                    trials.append(
                        ScheduledTrial(
                            trial_id=f"{block_id}__{ent.strategy_id}",
                            experiment_group="secondary_fitting",
                            block_id=block_id,
                            block_index=b_idx,
                            order_within_block=pos_off,
                            seed=int(cfg.seeds["trial_schedule_seed"]),
                            dataset=ds,
                            workload_id=sm["workload_id"],
                            workload_mix=sm["workload_mix"],
                            schedule_path=sm["schedule_path_norm"],
                            schedule_sha256=sm["schedule_sha256"],
                            strategy_id=ent.strategy_id,
                            logical_id=ent.logical_id,
                            deployment_group=str(ent.deployment_equivalence_group),
                            target_db_name=str(ent.target_db_name),
                            physical_target_id=str(ent.physical_target_id),
                            plan_sha256=plan_shas[ent.logical_id],
                            snapshot_fingerprint=sm["snapshot_fingerprint"],
                            is_pure_read=bool(sm["is_pure_read"]),
                            warmup_passes=0,
                            reused_from_trial_id=rep_trial_id_map[str(rep_ent.deployment_equivalence_group)],
                            reused_equivalent_deployment=True,
                        )
                    )

    # 3. Separate MySQL Relational Reference Trials (10 primary, 5 secondary)
    if cfg.mysql_reference.get("enabled"):
        mr_p = int(cfg.mysql_reference["primary_repetitions"])
        mr_s = int(cfg.mysql_reference["secondary_repetitions"])
        mr_w = int(cfg.mysql_reference["warmup_passes"])
        for ds in cfg.primary_experiment["datasets"]:
            sm = sched_meta[(ds, str(cfg.primary_experiment["workload_suffix"]))]
            for b_idx in range(1, mr_p + 1):
                bid = f"MYSQL_PRIM_{ds}_B{b_idx:02d}"
                trials.append(
                    ScheduledTrial(
                        trial_id=f"{bid}__MYSQL",
                        experiment_group="mysql_reference_primary",
                        block_id=bid,
                        block_index=b_idx,
                        order_within_block=1,
                        seed=int(cfg.seeds["trial_schedule_seed"]),
                        dataset=ds,
                        workload_id=sm["workload_id"],
                        workload_mix=sm["workload_mix"],
                        schedule_path=sm["schedule_path_norm"],
                        schedule_sha256=sm["schedule_sha256"],
                        strategy_id="MYSQL_REF",
                        logical_id=f"{ds}/MYSQL_REF",
                        deployment_group=f"{ds}:mysql8.4",
                        target_db_name=f"{ds}_exp",
                        physical_target_id=f"{ds}_mysql84",
                        plan_sha256="MYSQL_RELATIONAL_REFERENCE",
                        snapshot_fingerprint=sm["snapshot_fingerprint"],
                        is_pure_read=bool(sm["is_pure_read"]),
                        warmup_passes=mr_w,
                    )
                )
        for ds in cfg.secondary_experiment["datasets"]:
            for wtag in cfg.secondary_experiment["workloads"]:
                sm = sched_meta[(ds, wtag)]
                for b_idx in range(1, mr_s + 1):
                    bid = f"MYSQL_SEC_{ds}_{wtag}_B{b_idx:02d}"
                    trials.append(
                        ScheduledTrial(
                            trial_id=f"{bid}__MYSQL",
                            experiment_group="mysql_reference_secondary",
                            block_id=bid,
                            block_index=b_idx,
                            order_within_block=1,
                            seed=int(cfg.seeds["trial_schedule_seed"]),
                            dataset=ds,
                            workload_id=sm["workload_id"],
                            workload_mix=sm["workload_mix"],
                            schedule_path=sm["schedule_path_norm"],
                            schedule_sha256=sm["schedule_sha256"],
                            strategy_id="MYSQL_REF",
                            logical_id=f"{ds}/MYSQL_REF",
                            deployment_group=f"{ds}:mysql8.4",
                            target_db_name=f"{ds}_exp",
                            physical_target_id=f"{ds}_mysql84",
                            plan_sha256="MYSQL_RELATIONAL_REFERENCE",
                            snapshot_fingerprint=sm["snapshot_fingerprint"],
                            is_pure_read=bool(sm["is_pure_read"]),
                            warmup_passes=mr_w,
                        )
                    )
    return trials


def verify_schedule_integrity(trials: list[ScheduledTrial]) -> dict[str, Any]:
    ids = [t.trial_id for t in trials]
    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate trial_id detected in trial schedule!")
    return {
        "total_scheduled_entries": len(trials),
        "primary_heldout_distinct": sum(1 for t in trials if t.experiment_group == "primary_heldout" and not t.reused_equivalent_deployment),
        "primary_heldout_reused": sum(1 for t in trials if t.experiment_group == "primary_heldout" and t.reused_equivalent_deployment),
        "secondary_fitting_distinct": sum(1 for t in trials if t.experiment_group == "secondary_fitting" and not t.reused_equivalent_deployment),
        "secondary_fitting_reused": sum(1 for t in trials if t.experiment_group == "secondary_fitting" and t.reused_equivalent_deployment),
        "mysql_reference_primary": sum(1 for t in trials if t.experiment_group == "mysql_reference_primary"),
        "mysql_reference_secondary": sum(1 for t in trials if t.experiment_group == "mysql_reference_secondary"),
    }


def _unused_path_hint() -> Path:
    return PROJECT_ROOT
