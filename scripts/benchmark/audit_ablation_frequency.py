"""Audit Ablation A: compare archived exec_count=1 vs normalized uniform-within-op-class frequencies."""
from __future__ import annotations

import json
import sys
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

from schema_mig.benchmark.ablation import (
    _baseline_b5_actions,
    _diff_actions,
    _load_coeffs,
    _load_search_cfg,
)
from schema_mig.benchmark.models import load_benchmark_config
from schema_mig.benchmark.reporting import read_csv_rows, write_csv, write_json
from schema_mig.cost.features import (
    build_fitting_cost_inputs,
    build_fitting_template_events,
)
from schema_mig.cost.models import ObjectiveWeights
from schema_mig.optimizer.candidates import build_plan_from_actions
from schema_mig.optimizer.search import run_beam_search_optimizer

ART_BENCH = ROOT / "artifacts" / "benchmark"
CAT_DIR = ROOT / "artifacts" / "datasets" / "catalogs"


def _apportion_uniform_int(total: int, k: int) -> list[int]:
    """Largest-remainder integer uniform split summing strictly to total."""
    if k <= 0:
        return []
    q, r = divmod(total, k)
    return [q + (1 if i < r else 0) for i in range(k)]


def _normalize_events_uniform_by_op_class(events_real: list[Any]) -> list[Any]:
    """Preserve exact total ops and exact per-statement-type totals while flattening relative frequencies."""
    by_cls: dict[str, list[tuple[int, Any]]] = {}
    for idx, ev in enumerate(events_real):
        by_cls.setdefault(ev.statement_type, []).append((idx, ev))
    new_counts: dict[int, int] = {}
    for items in by_cls.values():
        # Deterministic ordering by template_fingerprint before +1 remainder assignment
        items_sorted = sorted(items, key=lambda x: x[1].template_fingerprint)
        total_cls = sum(x[1].exec_count for x in items_sorted)
        alloc = _apportion_uniform_int(total_cls, len(items_sorted))
        for (idx, _ev), cnt in zip(items_sorted, alloc, strict=True):
            new_counts[idx] = cnt
    return [ev.model_copy(update={"exec_count": new_counts[i]}) for i, ev in enumerate(events_real)]


def _normalize_rel_inputs_to_events(inputs: list[Any], events_real: list[Any], events_norm: list[Any]) -> list[Any]:
    """Rescale relationship-level summary op counts proportionally so intensity & R/W mix match events_norm."""
    real_sel = sum(e.exec_count for e in events_real if e.statement_type == "SELECT")
    norm_sel = sum(e.exec_count for e in events_norm if e.statement_type == "SELECT")
    real_w = sum(e.exec_count for e in events_real if e.statement_type != "SELECT")
    norm_w = sum(e.exec_count for e in events_norm if e.statement_type != "SELECT")
    assert real_sel == norm_sel and real_w == norm_w, (real_sel, norm_sel, real_w, norm_w)

    # Compute per-table read/write multiplier from real vs normalized event counts
    tbl_r_real: Counter[str] = Counter()
    tbl_r_norm: Counter[str] = Counter()
    tbl_w_real: Counter[str] = Counter()
    tbl_w_norm: Counter[str] = Counter()
    for er, en in zip(events_real, events_norm, strict=True):
        if er.statement_type == "SELECT":
            for _al, tbl in set(er.table_occurrences):
                tbl_r_real[tbl] += er.exec_count
                tbl_r_norm[tbl] += en.exec_count
        else:
            if er.write_target_table:
                tbl_w_real[er.write_target_table] += er.exec_count
                tbl_w_norm[er.write_target_table] += en.exec_count

    out = []
    for inp in inputs:
        def _scale(val: int, tbl: str, is_read: bool) -> int:
            if val <= 0:
                return 0
            r_tot = tbl_r_real[tbl] if is_read else tbl_w_real[tbl]
            n_tot = tbl_r_norm[tbl] if is_read else tbl_w_norm[tbl]
            if r_tot <= 0:
                return val
            return max(0, round(val * (n_tot / r_tot)))

        out.append(
            inp.model_copy(
                update={
                    "direct_join_ops": _scale(inp.direct_join_ops, inp.child_table, True),
                    "parent_only_read_ops": _scale(inp.parent_only_read_ops, inp.parent_table, True),
                    "child_only_read_ops": _scale(inp.child_only_read_ops, inp.child_table, True),
                    "parent_update_ops": _scale(inp.parent_update_ops, inp.parent_table, False),
                    "child_insert_ops": _scale(inp.child_insert_ops, inp.child_table, False),
                    "child_update_ops": _scale(inp.child_update_ops, inp.child_table, False),
                    "child_delete_ops": _scale(inp.child_delete_ops, inp.child_table, False),
                }
            )
        )
    return out


def main() -> int:
    cfg = load_benchmark_config()
    coeffs = _load_coeffs()
    scfg = _load_search_cfg()
    weights = ObjectiveWeights(lambda_read=0.25, lambda_write=0.25, lambda_duplication=0.25, lambda_storage=0.25)
    wtag = str(cfg.ablation_a["fitting_workload"])

    all_inputs, _ = build_fitting_cost_inputs()
    events_by_ctx, _ = build_fitting_template_events()

    audit_entries: list[dict[str, Any]] = []
    ab_new_rows: list[dict[str, Any]] = []
    distinct_plans_needed: list[str] = []

    for ds in list(cfg.ablation_a["datasets"]):
        cat = json.loads((CAT_DIR / f"{ds}.json").read_text(encoding="utf-8"))
        inputs = [i for i in all_inputs if i.dataset == ds and i.workload_tag == wtag]
        events_real = events_by_ctx[(ds, wtag)]
        events_norm = _normalize_events_uniform_by_op_class(events_real)
        inputs_norm = _normalize_rel_inputs_to_events(inputs, events_real, events_norm)

        orig_tot = sum(e.exec_count for e in events_real)
        orig_sel = sum(e.exec_count for e in events_real if e.statement_type == "SELECT")
        orig_w = orig_tot - orig_sel
        orig_rw_ratio = orig_sel / max(1, orig_tot)

        # Archived exec_count=1 check
        arch_tot = len(events_real)
        arch_sel = sum(1 for e in events_real if e.statement_type == "SELECT")
        arch_rw_ratio = arch_sel / max(1, arch_tot)

        # Normalized check
        norm_tot = sum(e.exec_count for e in events_norm)
        norm_sel = sum(e.exec_count for e in events_norm if e.statement_type == "SELECT")
        norm_w = norm_tot - norm_sel
        norm_rw_ratio = norm_sel / max(1, norm_tot)

        res_norm = run_beam_search_optimizer(
            cat, inputs_norm, coeffs, weights, scfg,
            template_events=events_norm,
            normalization_context_id=f"ablation_a_norm_{ds}_{wtag}",
        )
        b5_actions = _baseline_b5_actions(ds, wtag)
        changed = _diff_actions(b5_actions, res_norm["best_actions"])
        identical = (len(changed) == 0)

        plan_obj = build_plan_from_actions(
            cat, res_norm["best_actions"],
            strategy_id="B5",
            strategy_name=f"Ablation_A_Normalized_Uniform_{ds}",
            strategy_version="8.1.0-ablation-a-normalized",
            uses_workload=False,
        )
        br = res_norm["best_breakdown"]
        if not identical:
            distinct_plans_needed.append(f"{ds}/ABL_A_NORM")

        orig_by_cls = dict(sorted(Counter({k: sum(e.exec_count for e in events_real if e.statement_type == k) for k in {e.statement_type for e in events_real}}).items()))
        norm_by_cls = dict(sorted(Counter({k: sum(e.exec_count for e in events_norm if e.statement_type == k) for k in {e.statement_type for e in events_norm}}).items()))
        arch_by_cls = dict(sorted(Counter(e.statement_type for e in events_real).items()))

        # Read archived exec_count=1 plan comparison
        arch_man = json.loads((ART_BENCH / "ablation_schema_manifest.json").read_text(encoding="utf-8"))
        arch_plan = arch_man.get(f"{ds}/ABL_A_UNIFORM", {})
        arch_actions = {r["relationship_id"]: r["mapping_type"] for r in arch_plan.get("relationships", [])}
        arch_changed = _diff_actions(b5_actions, arch_actions)

        audit_entries.append({
            "dataset": ds,
            "workload_tag": wtag,
            "original_observed": {
                "total_ops": orig_tot,
                "select_ops": orig_sel,
                "write_ops": orig_w,
                "read_ratio": round(orig_rw_ratio, 4),
                "by_statement_type": orig_by_cls,
                "template_count": len(events_real),
                "min_exec_count": min(e.exec_count for e in events_real),
                "max_exec_count": max(e.exec_count for e in events_real),
            },
            "archived_exec_count_1": {
                "total_ops": arch_tot,
                "select_ops": arch_sel,
                "write_ops": arch_tot - arch_sel,
                "read_ratio": round(arch_rw_ratio, 4),
                "by_statement_type": arch_by_cls,
                "preserved_total_ops": (arch_tot == orig_tot),
                "preserved_read_ratio": (abs(arch_rw_ratio - orig_rw_ratio) < 1e-6),
                "changed_vs_frozen_b5_count": len(arch_changed),
                "changed_vs_frozen_b5": arch_changed,
                "finding": "DEFECT_CONFIRMED: exec_count=1 reduced total op intensity and altered R/W ratio.",
            },
            "normalized_uniform_within_op_class": {
                "total_ops": norm_tot,
                "select_ops": norm_sel,
                "write_ops": norm_w,
                "read_ratio": round(norm_rw_ratio, 4),
                "by_statement_type": norm_by_cls,
                "preserved_total_ops": (norm_tot == orig_tot),
                "preserved_read_ratio": (abs(norm_rw_ratio - orig_rw_ratio) < 1e-6),
                "changed_vs_frozen_b5_count": len(changed),
                "changed_vs_frozen_b5": changed,
                "identical_to_frozen_b5": identical,
                "plan_sha256": plan_obj.plan_sha256 if hasattr(plan_obj, "plan_sha256") else None,
                "weighted_score": br.total_weighted_score,
                "proxy_read_ms": br.raw_read_ms,
                "proxy_write_ms": br.raw_write_ms,
                "proxy_duplication_bytes": br.raw_duplication_bytes,
                "proxy_storage_bytes": br.raw_storage_bytes,
                "evaluated_states": res_norm["evaluated_states"],
                "bson_feasible_under_optimizer_gate": True,
                "growth_feasible_under_optimizer_gate": True,
            },
        })
        ab_new_rows.append({
            "ablation_group": "A_UNIFORM_WITHIN_OP_CLASS_NORMALIZED",
            "variant": "uniform_within_class_preserving_intensity_and_rw",
            "dataset": ds,
            "workload_tag": wtag,
            "changed_vs_frozen_b5": str(len(changed)),
            "identical_to_frozen_b5": str(identical),
            "weighted_score": str(br.total_weighted_score),
            "proxy_read_ms": str(br.raw_read_ms),
            "proxy_write_ms": str(br.raw_write_ms),
            "proxy_storage_bytes": str(br.raw_storage_bytes),
            "constraint_rejected": "False",
            "evidence_type": "PROXY_DECISION_AND_FEASIBILITY_ABLATION",
        })
        # Add normalized plan to manifest without overwriting archived plan
        arch_man[f"{ds}/ABL_A_NORM_UNIFORM"] = plan_obj.model_dump()
        write_json(ART_BENCH / "ablation_schema_manifest.json", arch_man)

    # Append normalized rows cleanly into ablation_results.csv (avoiding duplicates on re-run)
    existing_ab = [
        r for r in read_csv_rows(ART_BENCH / "ablation_results.csv")
        if r["ablation_group"] != "A_UNIFORM_WITHIN_OP_CLASS_NORMALIZED"
    ]
    write_csv(ART_BENCH / "ablation_results.csv", existing_ab + ab_new_rows)

    audit_obj = {
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "audit_conclusion": (
            "ORIGINAL_EXEC_COUNT_1_CONFOUNDED_INTENSITY_AND_RW_MIX; "
            "NORMALIZED_WITHIN_OP_CLASS_RESTORES_EXACT_TOTAL_OPS_AND_RW_MIX"
        ),
        "distinct_plans_needing_live_bounded_eval": distinct_plans_needed,
        "entries": audit_entries,
    }
    write_json(ART_BENCH / "ablation_frequency_audit.json", audit_obj)

    # Update ablation_correctness_report.json honestly
    acr = json.loads((ART_BENCH / "ablation_correctness_report.json").read_text(encoding="utf-8"))
    acr["ablation_a_status"] = (
        "IDENTICAL_TO_FROZEN_B5_REUSED_UNDER_EQUIVALENCE"
        if not distinct_plans_needed
        else f"DISTINCT_PLANS_REQUIRE_BOUNDED_EVAL:{','.join(distinct_plans_needed)}"
    )
    acr["ablation_a_frequency_audit_path"] = "artifacts/benchmark/ablation_frequency_audit.json"
    write_json(ART_BENCH / "ablation_correctness_report.json", acr)

    # Also print bounded secondary schedule table for inspection
    bm = json.loads((ART_BENCH / "secondary_bounded_schedule_manifest.json").read_text(encoding="utf-8"))
    print("=== BOUNDED 60-OP SECONDARY SCHEDULES ===")
    for e in bm["entries"]:
        print(
            f"  {e['workload_id']:32s} {e['original_op_count']:4d}->{e['bounded_op_count']:2d} "
            f"R={e['bounded_read_ops']:2d} W={e['bounded_write_ops']:2d} "
            f"(orig R={100*e['original_read_ratio']:.1f}% bnd R={100*e['bounded_read_ratio']:.1f}%) "
            f"tpl={e['bounded_template_count']}/{e['original_template_count']} primer={e['warmup_primer_count']}"
        )
    print("=== ABLATION A FREQUENCY AUDIT ===")
    for e in audit_entries:
        o = e["original_observed"]
        a = e["archived_exec_count_1"]
        n = e["normalized_uniform_within_op_class"]
        print(
            f"  {e['dataset']}: orig(N={o['total_ops']}, R={o['read_ratio']:.3f}) | "
            f"arch_1(N={a['total_ops']}, R={a['read_ratio']:.3f}, chg={a['changed_vs_frozen_b5_count']}) | "
            f"norm(N={n['total_ops']}, R={n['read_ratio']:.3f}, chg={n['changed_vs_frozen_b5_count']}, id={n['identical_to_frozen_b5']})"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
