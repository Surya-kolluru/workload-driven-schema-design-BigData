"""Deterministic global beam search & exhaustive small-fixture oracle (Phase 5)."""
from __future__ import annotations

import itertools
import time
from typing import Any

from schema_mig.bson_feasibility.growth import project_collection_growth_bound
from schema_mig.bson_feasibility.size_calculator import HARD_BSON_LIMIT_BYTES
from schema_mig.cost.models import (
    CostCoefficients,
    ObjectiveWeights,
    RelationshipCostInput,
)
from schema_mig.optimizer.candidates import (
    check_assignment_coherence,
    eligible_actions_for_relationship,
)
from schema_mig.optimizer.global_objective import (
    compute_b4_anchored_scales,
    score_global_schema,
)
from schema_mig.optimizer.models import (
    GlobalObjectiveBreakdown,
    RepairEvent,
    SchemaAction,
    SearchConfig,
    TemplateAccessEvent,
)
from schema_mig.optimizer.repair import repair_actions_for_collection_violation
from schema_mig.schema.graph import SchemaGraph


def _canonical_action_key(actions: dict[str, SchemaAction]) -> tuple[tuple[str, str], ...]:
    return tuple(sorted(actions.items()))


def _quick_growth_feasible(
    inputs: list[RelationshipCostInput],
    actions: dict[str, SchemaAction],
    coeffs: CostCoefficients,
    *,
    growth_factor: float,
    hard_limit: int,
) -> tuple[bool, str | None, str | None]:
    """Conservative analytical lower/upper bound check per physical root collection during search."""
    rel_map = {i.relationship_id: i for i in inputs}
    single_parent: dict[str, RelationshipCostInput] = {}
    for inp in inputs:
        if actions.get(inp.relationship_id, "REFERENCE") in ("EMBED_ONE", "EMBED_MANY"):
            single_parent[inp.child_table.lower()] = inp

    def _root_and_mult(tbl: str) -> tuple[str, int]:
        cur = tbl.lower()
        mult = 1
        seen: set[str] = set()
        while cur in single_parent and cur not in seen:
            seen.add(cur)
            pr = single_parent[cur]
            mult *= max(1, pr.max_fanout)
            cur = pr.parent_table.lower()
        return cur, mult

    by_root: dict[str, list[tuple[RelationshipCostInput, int]]] = {}
    for inp in inputs:
        act = actions.get(inp.relationship_id, "REFERENCE")
        if act in ("EMBED_ONE", "EMBED_MANY", "DUPLICATED_EMBEDDING"):
            root_t, anc_mult = _root_and_mult(inp.parent_table)
            by_root.setdefault(root_t, []).append((inp, anc_mult))

    for rt, rel_items in sorted(by_root.items()):
        r0 = next((i for i in inputs if i.parent_table.lower() == rt), rel_items[0][0])
        p_base = int(
            r0.parent_avg_payload_bytes
            + coeffs.assumed_bson_doc_overhead_bytes
            + coeffs.assumed_bson_field_overhead_bytes * r0.parent_col_count
        )
        est_total = p_base
        low_total = p_base
        for r, anc_mult in rel_items:
            c_b = max(
                1,
                int(
                    r.child_avg_payload_bytes
                    + coeffs.assumed_bson_doc_overhead_bytes
                    + coeffs.assumed_bson_field_overhead_bytes * r.child_col_count
                ),
            )
            eff_fo = r.max_fanout * anc_mult
            gr = project_collection_growth_bound(
                dataset=r.dataset,
                strategy_id="B5_SEARCH",
                collection_name=rt,
                scenario_name=f"search_{growth_factor}x",
                current_max_bytes=p_base + eff_fo * c_b,
                base_parent_bytes=p_base,
                current_max_fanout=eff_fo,
                child_min_bytes=max(1, int(c_b * 0.8)),
                child_mean_bytes=float(c_b),
                child_max_bytes=int(c_b * 1.25),
                growth_factor=growth_factor,
                has_embedding=True,
                hard_limit=hard_limit,
            )
            low_total += max(0, gr.projected_lower_bytes - p_base)
            est_total += max(0, gr.projected_est_bytes - p_base)
        if low_total > hard_limit or est_total > hard_limit:
            return False, rt, ("CURRENT_BSON_LIMIT_EXCEEDED" if growth_factor == 1.0 else "PRIMARY_GROWTH_INFEASIBLE")
    _ = rel_map
    return True, None, None


def run_beam_search_optimizer(
    catalog: dict[str, Any],
    inputs: list[RelationshipCostInput],
    coeffs: CostCoefficients,
    weights: ObjectiveWeights,
    config: SearchConfig,
    *,
    template_events: list[TemplateAccessEvent] | None = None,
    frozen_scales: dict[str, float] | None = None,
    normalization_context_id: str | None = None,
) -> dict[str, Any]:
    """Deterministic resource-bounded beam search starting from valid B4 reference plan."""
    t0 = time.perf_counter()
    graph = SchemaGraph(catalog)
    ds = inputs[0].dataset if inputs else str(catalog.get("dataset", "unknown"))
    wl = inputs[0].workload_tag if inputs else "default"
    norm_ctx = normalization_context_id or f"schema_global_fitting_{ds}_{wl}_v2_template"
    scales = (
        frozen_scales
        if frozen_scales is not None
        else compute_b4_anchored_scales(inputs, coeffs, template_events=template_events)
    )
    fanout_map = {i.relationship_id: i.mean_fanout for i in inputs}

    # Eligible action list per relationship (sorted deterministically)
    rel_actions: dict[str, list[SchemaAction]] = {}
    for rel in sorted(graph.relationships, key=lambda r: r["relationship_id"]):
        rel_actions[rel["relationship_id"]] = eligible_actions_for_relationship(
            graph,
            rel,
            allow_duplicated_embedding=config.allow_duplicated_embedding,
            allow_embed_one=config.allow_embed_one,
            allow_embed_many=config.allow_embed_many,
        )

    # Initial feasible state = reference-oriented B4 plan
    init_actions: dict[str, SchemaAction] = {
        rid: ("ASSOCIATION_COLLECTION" if "ASSOCIATION_COLLECTION" in opts else "REFERENCE")
        for rid, opts in rel_actions.items()
    }

    def _eval(acts: dict[str, SchemaAction]) -> tuple[GlobalObjectiveBreakdown, bool, str | None, str | None]:
        br = score_global_schema(
            inputs, acts, coeffs, weights, scales,
            strategy_id="B5", normalization_context_id=norm_ctx,
            template_events=template_events,
        )
        ok_cur, off_c, code_c = _quick_growth_feasible(inputs, acts, coeffs, growth_factor=1.0, hard_limit=config.hard_bson_limit_bytes)
        if not ok_cur:
            return br, False, off_c, code_c
        ok_gr, off_g, code_g = _quick_growth_feasible(inputs, acts, coeffs, growth_factor=config.primary_growth_factor, hard_limit=config.hard_bson_limit_bytes)
        if not ok_gr:
            return br, False, off_g, code_g
        return br, True, None, None

    visited: set[tuple[tuple[str, str], ...]] = {_canonical_action_key(init_actions)}
    init_br, init_ok, _, _ = _eval(init_actions)
    eval_log: list[dict[str, Any]] = [{
        "iteration": 0,
        "state_key": str(_canonical_action_key(init_actions)),
        "score": init_br.total_weighted_score,
        "raw_read_ms": init_br.raw_read_ms,
        "raw_write_ms": init_br.raw_write_ms,
        "raw_duplication_bytes": init_br.raw_duplication_bytes,
        "raw_storage_bytes": init_br.raw_storage_bytes,
        "feasible": init_ok,
        "actions": dict(init_actions),
    }]
    beam: list[tuple[float, int, tuple[tuple[str, str], ...], dict[str, SchemaAction], GlobalObjectiveBreakdown]] = [
        (init_br.total_weighted_score, len(graph.tables), _canonical_action_key(init_actions), init_actions, init_br)
    ]
    repairs: list[RepairEvent] = []
    trace: list[dict[str, Any]] = [{
        "iteration": 0,
        "beam_best_score": init_br.total_weighted_score,
        "evaluated_states": 1,
        "beam_size": 1,
    }]

    best_feasible = (init_br.total_weighted_score, init_actions, init_br)
    evaluated = 1
    stopped_reason = "CONVERGED"

    for it in range(1, config.max_iterations + 1):
        if time.perf_counter() - t0 >= config.time_limit_seconds:
            stopped_reason = "TIME_LIMIT"
            break
        if evaluated >= config.max_evaluated_states:
            stopped_reason = "STATE_BUDGET"
            break

        next_candidates: list[tuple[float, int, tuple[tuple[str, str], ...], dict[str, SchemaAction], GlobalObjectiveBreakdown]] = list(beam)
        expanded_any = False

        for _, _, _, cur_acts, _ in beam:
            for rid, opts in sorted(rel_actions.items()):
                for new_act in opts:
                    if new_act == cur_acts[rid]:
                        continue
                    nxt = dict(cur_acts)
                    nxt[rid] = new_act
                    ckey = _canonical_action_key(nxt)
                    if ckey in visited:
                        continue
                    visited.add(ckey)
                    coh_ok, _ = check_assignment_coherence(graph, nxt)
                    if not coh_ok:
                        continue
                    if evaluated >= config.max_evaluated_states:
                        stopped_reason = "STATE_BUDGET"
                        break
                    br, ok_f, off_col, fail_code = _eval(nxt)
                    evaluated += 1
                    expanded_any = True

                    # Attempt explicit repair if infeasible due to BSON/growth violation
                    if not ok_f and off_col and fail_code:
                        rep_acts, rev = repair_actions_for_collection_violation(
                            graph, nxt, off_col, fail_code, fanout_by_rel=fanout_map
                        )
                        if rev is not None:
                            repairs.append(rev)
                            rkey = _canonical_action_key(rep_acts)
                            if rkey not in visited and check_assignment_coherence(graph, rep_acts)[0]:
                                visited.add(rkey)
                                rbr, rok, _, _ = _eval(rep_acts)
                                evaluated += 1
                                if rok:
                                    eval_log.append({
                                        "iteration": it,
                                        "state_key": str(rkey),
                                        "score": rbr.total_weighted_score,
                                        "raw_read_ms": rbr.raw_read_ms,
                                        "raw_write_ms": rbr.raw_write_ms,
                                        "raw_duplication_bytes": rbr.raw_duplication_bytes,
                                        "raw_storage_bytes": rbr.raw_storage_bytes,
                                        "feasible": True,
                                        "actions": dict(rep_acts),
                                    })
                                    emb_cnt = sum(1 for a in rep_acts.values() if a in ("EMBED_ONE", "EMBED_MANY"))
                                    next_candidates.append((rbr.total_weighted_score, len(graph.tables) - emb_cnt, rkey, rep_acts, rbr))
                                    if rbr.total_weighted_score < best_feasible[0]:
                                        best_feasible = (rbr.total_weighted_score, rep_acts, rbr)
                        eval_log.append({
                            "iteration": it,
                            "state_key": str(ckey),
                            "score": br.total_weighted_score,
                            "raw_read_ms": br.raw_read_ms,
                            "raw_write_ms": br.raw_write_ms,
                            "raw_duplication_bytes": br.raw_duplication_bytes,
                            "raw_storage_bytes": br.raw_storage_bytes,
                            "feasible": False,
                            "actions": dict(nxt),
                        })
                        continue

                    eval_log.append({
                        "iteration": it,
                        "state_key": str(ckey),
                        "score": br.total_weighted_score,
                        "raw_read_ms": br.raw_read_ms,
                        "raw_write_ms": br.raw_write_ms,
                        "raw_duplication_bytes": br.raw_duplication_bytes,
                        "raw_storage_bytes": br.raw_storage_bytes,
                        "feasible": True,
                        "actions": dict(nxt),
                    })
                    emb_cnt = sum(1 for a in nxt.values() if a in ("EMBED_ONE", "EMBED_MANY"))
                    next_candidates.append((br.total_weighted_score, len(graph.tables) - emb_cnt, ckey, nxt, br))
                    if br.total_weighted_score < best_feasible[0]:
                        best_feasible = (br.total_weighted_score, nxt, br)

        # Deduplicate & retain top beam_width deterministically
        uniq: dict[tuple[tuple[str, str], ...], Any] = {}
        for item in next_candidates:
            uniq[item[2]] = item
        new_beam = sorted(uniq.values(), key=lambda x: (x[0], x[1], x[2]))[: config.beam_width]
        prev_keys = {x[2] for x in beam}
        beam = new_beam
        trace.append({
            "iteration": it,
            "beam_best_score": beam[0][0],
            "evaluated_states": evaluated,
            "beam_size": len(beam),
        })
        if not expanded_any or {x[2] for x in beam} == prev_keys:
            stopped_reason = "CONVERGED"
            break

    elapsed_s = round(time.perf_counter() - t0, 4)
    return {
        "dataset": ds,
        "workload_tag": wl,
        "normalization_context_id": norm_ctx,
        "frozen_scales": scales,
        "best_actions": best_feasible[1],
        "best_breakdown": best_feasible[2],
        "evaluated_states": evaluated,
        "runtime_seconds": elapsed_s,
        "stopped_reason": stopped_reason,
        "trace": trace,
        "repairs": [r.model_dump() for r in repairs],
        "eval_log": eval_log,
        "finalists": [x[3] for x in beam[: config.max_exact_finalists]],
        "method_label": "GLOBAL_SCHEMA_OPTIMIZATION_HEURISTIC_BEAM_SEARCH",
    }


def exhaustive_oracle_optimize(
    catalog: dict[str, Any],
    inputs: list[RelationshipCostInput],
    coeffs: CostCoefficients,
    weights: ObjectiveWeights,
    *,
    template_events: list[TemplateAccessEvent] | None = None,
    hard_limit_bytes: int = HARD_BSON_LIMIT_BYTES,
    primary_growth_factor: float = 2.0,
    allow_duplicated_embedding: bool = True,
) -> dict[str, Any]:
    """Exact exhaustive enumeration oracle for small deterministic schemas (verification ONLY)."""
    graph = SchemaGraph(catalog)
    scales = compute_b4_anchored_scales(inputs, coeffs, template_events=template_events)
    rids = sorted(r["relationship_id"] for r in graph.relationships)
    opt_lists = [
        eligible_actions_for_relationship(
            graph,
            next(r for r in graph.relationships if r["relationship_id"] == rid),
            allow_duplicated_embedding=allow_duplicated_embedding,
        )
        for rid in rids
    ]

    best: tuple[float, tuple[tuple[str, str], ...], dict[str, SchemaAction], GlobalObjectiveBreakdown] | None = None
    total_combos = 0
    feasible_combos = 0

    for combo in itertools.product(*opt_lists):
        total_combos += 1
        acts = dict(zip(rids, combo))
        coh_ok, _ = check_assignment_coherence(graph, acts)
        if not coh_ok:
            continue
        ok_cur, _, _ = _quick_growth_feasible(inputs, acts, coeffs, growth_factor=1.0, hard_limit=hard_limit_bytes)
        ok_gr, _, _ = _quick_growth_feasible(inputs, acts, coeffs, growth_factor=primary_growth_factor, hard_limit=hard_limit_bytes)
        if not (ok_cur and ok_gr):
            continue
        feasible_combos += 1
        br = score_global_schema(
            inputs, acts, coeffs, weights, scales,
            strategy_id="ORACLE", normalization_context_id="oracle_exact_v2_template",
            template_events=template_events,
        )
        cand = (br.total_weighted_score, _canonical_action_key(acts), acts, br)
        if best is None or (cand[0], cand[1]) < (best[0], best[1]):
            best = cand

    if best is None:
        return {"feasible": False, "total_combos": total_combos, "feasible_combos": 0, "best_score": None, "best_actions": None}
    return {
        "feasible": True,
        "total_combos": total_combos,
        "feasible_combos": feasible_combos,
        "best_score": best[0],
        "best_actions": best[2],
        "best_breakdown": best[3],
    }
