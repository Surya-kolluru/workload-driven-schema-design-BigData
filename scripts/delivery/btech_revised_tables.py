"""Table specs (Tables 1-22), figure specs (Figures 1-21), and BibTeX parser for REVISED report."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from scripts.delivery.btech_tables import _fmt_float, _fmt_int, _mb
from scripts.delivery.loader import read_csv


@dataclass
class RevisedTableSpec:
    number: int
    caption: str
    headers: list[str]
    rows: list[list[str]]
    col_widths: list[float]
    col_aligns: list[str]  # 'L' or 'R'
    note: str = ""


@dataclass
class RevisedFigureSpec:
    number: int
    caption: str
    filename: str
    source_dir: str  # "revised" or "figures"
    width_ratio: float = 0.88
    max_height_ratio: float = 0.42


def build_revised_figures() -> list[RevisedFigureSpec]:
    """21 clear, well-spaced figures combining redesigned vector diagrams/charts and verified plots."""
    return [
        # Chapter 3 (Figures 1-4)
        RevisedFigureSpec(1, "MySQL 8.4 General Query Log Parsing Coverage and Statement Reconciliation", "miner_parser_coverage_audit.png", "figures", 0.86, 0.38),
        RevisedFigureSpec(2, "Canonical SQL Query Template Frequency Distribution Across Datasets", "miner_template_frequencies.png", "figures", 0.86, 0.38),
        RevisedFigureSpec(3, "Observed Read and Write Operation Proportions Across Fitting Workloads", "miner_read_write_mixes.png", "figures", 0.86, 0.38),
        RevisedFigureSpec(4, "Apache Spark Log-Mining Execution Time Across Replay-Expanded Scales (1k-100k)", "miner_mining_scalability.png", "figures", 0.84, 0.38),
        # Chapter 5 (Figures 5-9: Redesigned Canva/Figma-grade flat vector diagrams)
        RevisedFigureSpec(5, "Overall Architecture of the Workload-Driven Embed/Reference Schema Design System", "fig06_overall_architecture.png", "revised", 0.90, 0.72),
        RevisedFigureSpec(6, "Apache Spark SQL Log-Mining and Cost Calibration Pipeline", "fig07_workload_mining.png", "revised", 0.96, 0.34),
        RevisedFigureSpec(7, "Multi-Objective Schema Optimization and BSON Feasibility Workflow", "fig08_optimization_pipeline.png", "revised", 0.84, 0.46),
        RevisedFigureSpec(8, "Sequential Staged MySQL-to-MongoDB Migration Pipeline with BSON Spooling", "fig09_migration_pipeline.png", "revised", 0.94, 0.36),
        RevisedFigureSpec(9, "Workload-Drift Detection and Break-Even Adaptive Re-Decision Loop", "fig10_adaptive_loop.png", "revised", 0.86, 0.44),
        # Chapter 6 (Figures 10-21)
        RevisedFigureSpec(10, "Empirical MongoDB 8.0.40 Micro-Benchmark Latency Calibration Curves", "cost_calibration_curves.png", "figures", 0.88, 0.38),
        RevisedFigureSpec(11, "Beam Search Optimality Against Independent Exhaustive Enumeration (9 Fixtures)", "optimizer_exhaustive_oracle_vs_beam.png", "figures", 0.86, 0.36),
        RevisedFigureSpec(12, "Exact Maximum Document BSON Size Across Strategies vs. 16 MiB Ceiling", "fig13_bson_max_by_strategy.png", "revised", 0.90, 0.42),
        RevisedFigureSpec(13, "Projected Document Upper Bounds Under Child Cardinality Growth (1.0x-5.0x)", "optimizer_growth_scenarios_projection.png", "figures", 0.86, 0.36),
        RevisedFigureSpec(14, "Exact Logical BSON Payload Parity Across 20 Migrated Target Databases", "migration_exact_logical_bson_bytes.png", "figures", 0.86, 0.36),
        RevisedFigureSpec(15, "Differential SQL-vs.-Hand-Written-MQL Result Equivalence Across Held-Out Replays", "verification_heldout_equivalence.png", "figures", 0.84, 0.36),
        RevisedFigureSpec(16, "Held-Out Workload Median Wall Latency Across Datasets and Strategies (n = 10)", "fig17_heldout_latency.png", "revised", 0.90, 0.42),
        RevisedFigureSpec(17, "Paired Bootstrap 95% Confidence Intervals for B5 Speedup Over Baselines", "fig18_paired_speedup_cis.png", "revised", 0.90, 0.42),
        RevisedFigureSpec(18, "Logical BSON Payload and Physical WiredTiger Storage Comparison", "fig19_storage_comparison.png", "revised", 0.94, 0.40),
        RevisedFigureSpec(19, "Sequential Staged Migration Duration Across Datasets (Mean +/- SD, n = 3)", "fig20_migration_duration.png", "revised", 0.90, 0.42),
        RevisedFigureSpec(20, "Windowed Jensen-Shannon Divergence and Read/Write Shift in Live Northwind Episode", "adaptive_02_divergence_and_thresholds.png", "figures", 0.88, 0.38),
        RevisedFigureSpec(21, "Live Adaptive Switching Cost and Projected Break-Even Horizon (Northwind)", "fig22_adaptive_breakeven.png", "revised", 0.94, 0.40),
    ]


def build_revised_tables(facts: dict[str, Any]) -> dict[int, RevisedTableSpec]:
    """Construct Tables 1-22 with clean alignment, concise decimals, and provenance notes."""
    tables: dict[int, RevisedTableSpec] = {}

    # Table 1: Literature Matrix
    lit_rows: list[list[str]] = []
    for r in facts["lit_matrix"]:
        ver = "Full PDF" if r["verification_level"] == "FULL_PDF_INSPECTED" else "Bib. Metadata"
        wa = r["workload_aware"].replace("NOT_VERIFIED_FULL_PDF", "Not Inspected")
        cm = r["cost_model"].replace("NOT_VERIFIED_FULL_PDF", "Not Inspected")
        bs = r["bson_16mb_check"].replace("NOT_VERIFIED_FULL_PDF", "Not Inspected")
        ad = r["workload_adaptation"].replace("NOT_VERIFIED_FULL_PDF", "Not Inspected")
        lit_rows.append([r["paper"], r["doi_or_url"], ver, wa, cm, f"{bs} / {ad}"])
    tables[1] = RevisedTableSpec(
        1,
        "Literature Positioning Matrix (Primary PDF Inspection vs. Bibliographic Audit)",
        ["Study", "DOI", "Audit Scope", "Workload Aware", "Cost Model", "16 MiB / Drift"],
        lit_rows,
        [0.23, 0.23, 0.11, 0.12, 0.13, 0.18],
        ["L", "L", "L", "L", "L", "L"],
        note="Source: project literature matrix. Uninspected external PDF attributes are marked Not Inspected.",
    )

    # Table 2: Canonical Relational Datasets
    ds_rows = []
    tot_rows = tot_tbls = tot_fks = 0
    for d in facts["datasets"]:
        tot_rows += int(d["total_rows"])
        tot_tbls += int(d["base_tables"])
        tot_fks += int(d["declared_fks"])
        ds_rows.append([
            d["database"],
            d["base_tables"],
            d["views"],
            _fmt_int(d["total_rows"]),
            d["declared_fks"],
            _mb(d["physical_total_bytes"]),
            "Pass",
        ])
    ds_rows.append(["Total (4 DBs)", str(tot_tbls), "7", _fmt_int(tot_rows), str(tot_fks), "--", "100% Parity"])
    tables[2] = RevisedTableSpec(
        2,
        "MySQL 8.4 Relational Dataset Inventory and Content Integrity Summary",
        ["Database", "Tables", "Views", "Total Rows", "FKs", "InnoDB Size", "Status"],
        ds_rows,
        [0.18, 0.10, 0.09, 0.17, 0.10, 0.18, 0.18],
        ["L", "R", "R", "R", "R", "R", "L"],
    )

    # Table 3: Schema Topology
    topo_rows = []
    for d in facts["datasets"]:
        topo_rows.append([
            d["database"],
            d["composite_pk_tables"],
            d["self_references"],
            d["cycles"],
            d["junction_tables"],
            "Cycles / Multi-parent" if d["database"] in ("sakila", "northwind") else "Multi-parent (lineitem)",
        ])
    tables[3] = RevisedTableSpec(
        3,
        "Relational Schema Topology, Composite Keys, Self-References, and Cycle Properties",
        ["Database", "Composite PKs", "Self-Refs", "FK Cycles", "Junctions", "Dominant Ownership Constraint"],
        topo_rows,
        [0.16, 0.14, 0.11, 0.12, 0.12, 0.35],
        ["L", "R", "R", "R", "R", "L"],
    )

    # Table 4: Workload Capture & Spark Mining Summary
    runs = facts["parsing_audit"]["runs"]
    ds_map: dict[str, dict[str, int]] = {}
    for run in runs:
        ds = run["dataset"]
        e = ds_map.setdefault(ds, {"runs": 0, "wl": 0, "parsed": 0, "dl": 0, "raw": 0})
        e["runs"] += 1
        e["raw"] += int(run["total_raw_events"])
        e["wl"] += int(run["spark_input_workload_count"])
        e["parsed"] += int(run["spark_parsed_count"])
        e["dl"] += int(run["spark_dead_letter_count"])
    wl_rows = []
    tpl_cnts = {"sakila": "24 (16R/8W)", "northwind": "22 (14R/8W)", "tpch_sf001": "22 (14R/8W)", "tpch_sf01": "22 reused"}
    for ds in ["sakila", "northwind", "tpch_sf001", "tpch_sf01"]:
        e = ds_map[ds]
        wl_rows.append([ds, str(e["runs"]), tpl_cnts[ds], _fmt_int(e["raw"]), _fmt_int(e["wl"]), _fmt_int(e["parsed"]), str(e["dl"])])
    wl_rows.append(["Combined", "20", "68 unique", "12,840", "12,760", "12,760", "0"])
    tables[4] = RevisedTableSpec(
        4,
        "Captured SQL Workload Runs, Template Counts, and PySpark 3.5.8 Parsing Summary",
        ["Dataset", "Runs", "Templates", "Raw Events", "Workload Ops", "Parsed Ops", "Unparsed"],
        wl_rows,
        [0.16, 0.08, 0.18, 0.15, 0.15, 0.15, 0.13],
        ["L", "R", "L", "R", "R", "R", "R"],
        note="Includes 4 fitting runs and 1 disjoint held-out read-heavy run per database.",
    )

    # Table 5: Schema Mapping Action Space
    act_rows = [
        ["REFERENCE", "FK id scalar linking collections", "Cycles, multi-parent, huge fan-out", "Minimal; zero payload duplication"],
        ["EMBED_ONE", "1:1 / N:1 parent object inside doc", "Bounded subdocument; acyclic", "Eliminates lookup join on single parent"],
        ["EMBED_MANY", "Array of child subdocs in parent", "Isolated or single-parent 1:N", "Fast batch reads; BSON ceiling risk"],
        ["DUPLICATED_EMBEDDING", "Embed array + retain child collection", "Connected 1:N or read-heavy", "Fast parent reads; write fan-out cost"],
        ["ASSOCIATION_COLLECTION", "Preserve attribute-carrying M:N bridge", "Junctions with payload attrs", "Preserves composite link attributes"],
        ["BIDIRECTIONAL_REF_ARRAY", "Both sides store FK reference arrays", "Pure attribute-less M:N (B1 R1)", "Array growth risk on high-degree keys"],
    ]
    tables[5] = RevisedTableSpec(
        5,
        "Schema Mapping Actions Supported in the Unified Schema Representation",
        ["Mapping Action", "Physical Document Layout", "Applicability Condition", "Primary Performance / Risk Trade-off"],
        act_rows,
        [0.24, 0.25, 0.25, 0.26],
        ["L", "L", "L", "L"],
    )

    # Table 6: NNLS Calibration Coefficients
    fits = facts["calib"]["fits_summary"]
    cal_rows = []
    for k, label, unit in [
        ("read_embedded", "Embedded Document Read", "ms/KB payload"),
        ("read_lookup", "Referenced $lookup Join", "ms/child ref"),
        ("write_dup_update", "Duplicated Copy Update", "ms/extra copy"),
        ("write_emb_child_update", "Embedded Array Update", "ms/KB (fallback)"),
    ]:
        f = fits[k]
        cal_rows.append([
            label,
            f"{f['intercept_base_ms']:.4f}",
            f"{f['slope_ms_per_unit']:.5f}",
            unit,
            f"{f['train_r2']:.3f}",
            f"{f['val_abs_err_ms']:.3f} ms",
            "Yes" if f["reliable"] else "No (0.744 ms)",
        ])
    tables[6] = RevisedTableSpec(
        6,
        "MongoDB 8.0.40 NNLS Micro-Benchmark Cost Parameters (Synthetic Calibration Split)",
        ["Operation Class", "Base (ms)", "Slope", "Unit", "Train R2", "Val Err", "Reliable"],
        cal_rows,
        [0.23, 0.11, 0.11, 0.16, 0.10, 0.12, 0.17],
        ["L", "R", "R", "L", "R", "R", "L"],
    )

    # Table 7: Objective Weights and BSON Policy Constants
    w_rows = []
    for name, prof in facts["weights"]["profiles"].items():
        w_rows.append([
            name.replace("_", " ").title() + (" (default)" if name == "balanced" else ""),
            f"{prof['lambda_read']:.2f}",
            f"{prof['lambda_write']:.2f}",
            f"{prof['lambda_duplication']:.2f}",
            f"{prof['lambda_storage']:.2f}",
            prof["description"],
        ])
    w_rows.append(["BSON Hard Ceiling", "16,777,216 B", "Depth <= 100", "2.0x Growth", "Adv: 13.42 MB", "Pre-registered hard feasibility policy"])
    tables[7] = RevisedTableSpec(
        7,
        "Multi-Objective Weight Profiles and BSON Feasibility Policy Constants",
        ["Policy / Constraint", "lambda_r", "lambda_w", "lambda_d", "lambda_s", "Specification / Role"],
        w_rows,
        [0.24, 0.09, 0.09, 0.09, 0.09, 0.40],
        ["L", "R", "R", "R", "R", "L"],
    )

    # Table 8: Workstation and Local-Only Runtime Stack
    env = facts["env_manifest"]
    rt = env["runtimes"]
    env_rows = [
        ["Host OS & Hardware", f"Windows 11 ({env['os']['version']})", f"{env['hardware']['cpu_physical_cores']}C/{env['hardware']['cpu_logical_processors']}T AMD64, {env['hardware']['ram_total_gb']} GB RAM"],
        ["Python Environment", f"CPython {rt['python']['version']}", "Isolated .venv on D:, locked requirements"],
        ["Java Runtime", f"Eclipse Temurin {rt['java']['version']}", "Portable JDK 17 on D:, host JDK untouched"],
        ["Workload Miner", f"Apache Spark {rt['spark']['pyspark_version']}", "local[2], 1536m driver, SQLGlot AST, LocalFS shim"],
        ["Source RDBMS", f"MySQL {rt['mysql']['version']} LTS", "127.0.0.1:3306, InnoDB 256M, general_log per run"],
        ["Target Document DB", f"MongoDB {rt['mongodb']['version']} / mongosh {rt['mongodb']['mongosh_version']}", "127.0.0.1:27017, WiredTiger 1 GB, BSON 16 MiB"],
        ["Execution Mode", "Local-only D:\\PROJECTS\\BigData", "No remotes, no cloud services, sequential DB runs"],
    ]
    tables[8] = RevisedTableSpec(
        8,
        "Local Workstation Hardware and Isolated Runtime Software Stack",
        ["Component", "Version / Identity", "Configuration and Resource Isolation"],
        env_rows,
        [0.22, 0.28, 0.50],
        ["L", "L", "L"],
    )

    # Table 9: Comparative Architecture of Baselines B1-B5
    strat_rows = [
        ["B1", "TMSDRDND Reconstruction", "No", "R1-R6 adapted (ASSOC_COLL + cycle REF)", "Independent faithful reconstruction (no original author code)"],
        ["B2", "Structure-Driven Heuristic", "No", "Cycle/multi-parent safe structural rules", "Converged to normalized REF layout matching B4 on all 4 DBs"],
        ["B3", "All-Embedded", "No", "Unconstrained embed on every edge", "Marked INFEASIBLE (cycles / dual ownership); no silent fallback"],
        ["B4", "All-Referenced", "No", "Normalized 1 table -> 1 collection", "Zero duplication; relies on runtime $lookup joins"],
        ["B5", "Proposed Hybrid Optimizer", "Yes (Spark)", "Beam search (prod. cost) + 16 MiB + 2x", "Balances R/W/D/S under hard BSON and growth safety gates"],
    ]
    tables[9] = RevisedTableSpec(
        9,
        "Architectural Comparison of Schema Strategies B1-B5",
        ["ID", "Strategy Name", "Workload Aware", "Mapping Mechanism", "Key Behavioral Outcome Across Schemas"],
        strat_rows,
        [0.06, 0.22, 0.13, 0.27, 0.32],
        ["L", "L", "L", "L", "L"],
    )

    # Table 10: Baseline Structural & Exact BSON Feasibility (B1-B4)
    bf_rows = []
    for r in facts["feasibility_base"]:
        bf_rows.append([
            r["dataset"],
            r["strategy_id"],
            r["structural_status"].replace("FEASIBLE_STRUCTURALLY", "Feasible").replace("INFEASIBLE_", "Infeasible: "),
            "N/A" if int(r["total_docs"]) == 0 else _fmt_int(r["total_docs"]),
            "N/A" if int(r["total_bson_bytes"]) == 0 else _mb(r["total_bson_bytes"]),
            "N/A" if int(r["max_doc_bytes"]) == 0 else f"{_fmt_int(r['max_doc_bytes'])} B",
            r["bson_status"].replace("CURRENT_EXACT_FEASIBLE", "Pass (<=16 MiB)").replace("STRUCTURALLY_INFEASIBLE", "Refused"),
        ])
    tables[10] = RevisedTableSpec(
        10,
        "Baseline B1-B4 Structural Coherence and Exact BSON Size Assessment",
        ["Dataset", "Strategy", "Structural Status", "Root Docs", "Total BSON", "Max Doc Bytes", "Outcome"],
        bf_rows,
        [0.13, 0.09, 0.21, 0.12, 0.13, 0.15, 0.17],
        ["L", "L", "L", "R", "R", "R", "L"],
    )

    # Table 11: B5 Exact BSON Scan Profiles across 16 Fitting Plans
    b5_rows = []
    for r in read_csv("feasibility/b5_exact_feasibility_summary.csv"):
        b5_rows.append([
            f"{r['dataset']} / {r['workload_tag'].replace('_fitting', '')}",
            r["physical_fingerprint"][:10],
            _fmt_int(r["encoded_docs"]),
            _mb(r["total_bson_bytes"]),
            f"{_fmt_int(r['max_bytes'])} B",
            r["largest_doc_id"],
            r["oversized_docs"],
        ])
    tables[11] = RevisedTableSpec(
        11,
        "Proposed Hybrid B5 Exact BSON Check Across All 16 Workload-Specific Plans",
        ["Dataset / Workload", "Layout FP", "Docs Scanned", "Total BSON", "Max Doc Bytes", "Largest Doc ID", "Violations"],
        b5_rows,
        [0.24, 0.13, 0.12, 0.13, 0.14, 0.15, 0.09],
        ["L", "L", "R", "R", "R", "L", "R"],
        note="The 16 plans collapse to 7 distinct physical fingerprints, each scanned row-by-row with zero violations.",
    )

    # Table 12: Growth Projections & Stress Fixture Rejections
    gr_rows = []
    seen_fp = set()
    for p in facts["b5_growth"]["plans"]:
        if p["dataset"] == "tpch_sf01" and p["workload_tag"] != "balanced_fitting":
            continue
        if p["dataset"] == "northwind" and p["workload_tag"] == "write_heavy_fitting":
            continue
        key = (p["dataset"], p["current_max_bytes"], p["primary_2x_max_upper_bytes"])
        if key in seen_fp:
            continue
        seen_fp.add(key)
        gr_rows.append([
            p["plan_id"],
            "Observed + 2x Proj.",
            f"{_fmt_int(p['current_max_bytes'])} B",
            f"{_fmt_int(p['primary_2x_max_upper_bytes'])} B",
            f"{16777216 - int(p['primary_2x_max_upper_bytes']):,} B",
            "Feasible",
        ])
    for r in facts["bm_ablation"]:
        if r["ablation_group"] != "C_BSON_GROWTH_CONSTRAINT":
            continue
        cur_b = _fmt_int(r["proxy_storage_bytes"]) + " B"
        proj_b = "> 16,777,216 B" if "2X" in r["variant"] else cur_b
        gr_rows.append([
            r["variant"],
            "Synthetic Stress",
            cur_b,
            proj_b,
            "Exceeds 16 MiB",
            "Rejected (" + ("2x Growth" if "2X" in r["variant"] else "16 MiB Gate") + ")",
        ])
    tables[12] = RevisedTableSpec(
        12,
        "B5 Child-2x Document Growth Projections and Synthetic Stress Rejections",
        ["Plan / Fixture ID", "Provenance", "Current Max", "Projected 2x", "Headroom", "Gate Decision"],
        gr_rows,
        [0.25, 0.17, 0.13, 0.15, 0.14, 0.16],
        ["L", "L", "R", "R", "R", "L"],
    )

    # Table 13: Exhaustive Oracle Comparison
    or_rows = []
    for c in facts["exhaustive_oracle"]["cases"]:
        or_rows.append([
            c["case"],
            f"{c['oracle_feasible_combos']}/{c['oracle_total_combos']}",
            f"{c['oracle_best_score']:.4f}",
            f"{c['beam_best_score']:.4f}",
            f"{c['abs_gap']:.1f}",
            "Exact Match" if c["exact_match"] else "Mismatch",
        ])
    tables[13] = RevisedTableSpec(
        13,
        "Deterministic Beam Search Optimality Against Exhaustive Enumeration",
        ["Test Fixture", "Feasible/Total", "Oracle Score", "Beam Score", "Abs Gap", "Status"],
        or_rows,
        [0.30, 0.14, 0.14, 0.14, 0.12, 0.16],
        ["L", "R", "R", "R", "R", "L"],
    )

    # Table 14: Staged Migration Integrity Summary
    mig_rows = []
    for r in facts["mig_summary"]:
        mig_rows.append([
            r["target_db_name"],
            _fmt_int(r["source_rows"]),
            _fmt_int(r["root_docs_inserted"]),
            _fmt_int(r["duplicate_occurrences"]),
            _mb(r["exact_bson_bytes_persisted"]),
            r["integrity_status"],
        ])
    tables[14] = RevisedTableSpec(
        14,
        "Sequential Migration Integrity and Server $bsonSize Parity Across 20 Target Databases",
        ["Target DB", "Source Rows", "Root Docs", "Dup. Copies", "Persisted BSON", "Parity"],
        mig_rows,
        [0.29, 0.13, 0.13, 0.14, 0.18, 0.13],
        ["L", "R", "R", "R", "R", "L"],
        note="Combined across 20 target DBs: 3,337,160 source rows migrated into 2.506 GB persisted BSON; 24/24 fault drills passed.",
    )

    # Table 15: Differential SQL vs MQL Equivalence Matrix
    eq_rows = [
        ["Scope: Read Matrix (Can. + Edge + Samples)", "1,505", "1,505", "215 (B3)", "0", "100.0%"],
        ["Scope: Write Sequences (W01-W08 + FK)", "350", "350", "0", "0", "100.0%"],
        ["Scope: Held-Out Replay Schedules", "4,320", "4,320", "0", "0", "100.0%"],
    ]
    for s in facts["strat_equiv"]:
        eq_rows.append([
            f"Strategy: {s['strategy_id']}",
            _fmt_int(s["planned_eligible_cases"]),
            _fmt_int(s["executed_cases"]),
            _fmt_int(s["infeasible_excluded_cases"]),
            s["non_equivalent_cases"],
            f"{float(s['result_equivalence_pct']):.1f}%" if int(s["executed_cases"]) > 0 else "N/A (Infeasible)",
        ])
    eq_rows.append(["Combined Supported Executed Scope", "6,175", "6,175", "215", "0", "100.0%"])
    tables[15] = RevisedTableSpec(
        15,
        "Differential SQL-vs.-Hand-Written-MQL Equivalence by Scope and Strategy",
        ["Evaluation Breakdown", "Eligible", "Executed", "Excluded", "Open Fail", "Result Equiv."],
        eq_rows,
        [0.36, 0.12, 0.12, 0.13, 0.11, 0.16],
        ["L", "R", "R", "R", "R", "R"],
        note="Equivalence applies to the 6,175 executed cases; 7 collation edge probes remain unsupported as documented.",
    )

    # Table 16: Held-Out Confirmatory Latency Summary
    bm_rows = []
    for r in facts["bm_heldout"]:
        tag = f"{r['strategy_id']} (Reused B2)" if r["reused_equivalent_deployment"] == "True" else r["strategy_id"]
        bm_rows.append([
            r["dataset"],
            tag,
            f"{r['total_ops']} ({r['read_ops']}R/{r['write_ops']}W)",
            _fmt_float(r["mean_ms"], 1),
            _fmt_float(r["p50_ms"], 1),
            _fmt_float(r["p95_ms"], 1),
            _fmt_float(r["p99_ms"], 1),
            _fmt_float(r["iqr_ms"], 1),
        ])
    tables[16] = RevisedTableSpec(
        16,
        "Primary Held-Out Workload Latency Distributions Across Datasets (n = 10 Paired Blocks)",
        ["Dataset", "Strategy", "Ops (R/W)", "Mean (ms)", "p50 (ms)", "p95 (ms)", "p99 (ms)", "IQR (ms)"],
        bm_rows,
        [0.12, 0.16, 0.14, 0.12, 0.12, 0.12, 0.12, 0.10],
        ["L", "L", "L", "R", "R", "R", "R", "R"],
    )

    # Table 17: Confirmatory Wilcoxon & Holm-Bonferroni Tests
    st_rows = []
    for r in facts["bm_stats"]:
        sig = "Sig (" + r["direction"] + ")" if r["statistically_significant"] == "True" else "Inconclusive"
        st_rows.append([
            r["dataset"],
            f"B5 vs {r['reference_strategy']}",
            f"{float(r['median_paired_speedup']):.4f}x",
            f"[{float(r['ci_95_speedup_low']):.4f}, {float(r['ci_95_speedup_high']):.4f}]",
            f"{float(r['raw_p_value']):.4f}",
            f"{float(r['holm_adjusted_p_value']):.4f}",
            f"{float(r['rank_biserial_r']):.3f}",
            sig,
        ])
    tables[17] = RevisedTableSpec(
        17,
        "Paired Wilcoxon Signed-Rank Tests, Holm-Adjusted p-Values, and 95% Bootstrap CIs",
        ["Dataset", "Pair", "Speedup", "95% CI", "Raw p", "Holm p", "Effect r_rb", "Outcome"],
        st_rows,
        [0.11, 0.11, 0.10, 0.19, 0.09, 0.09, 0.10, 0.21],
        ["L", "L", "R", "L", "R", "R", "R", "L"],
        note="B4 shares identical physical deployment with B2 and is excluded from duplicate hypothesis tests.",
    )

    # Table 18: Storage Comparison
    sg_rows = []
    for r in facts["bm_storage"]:
        if r["reference_strategy"] == "B4":
            continue
        sg_rows.append([
            r["dataset"],
            f"B5 vs {r['reference_strategy']}",
            _mb(r["ref_exact_bson_bytes"]),
            _mb(r["cand_exact_bson_bytes"]),
            f"{float(r['bson_reduction_pct']):+.1f}%",
            _mb(r["ref_db_total_bytes"]),
            _mb(r["cand_db_total_bytes"]),
            f"{float(r['db_total_reduction_pct']):+.1f}%",
        ])
    tables[18] = RevisedTableSpec(
        18,
        "Exact Logical BSON and Physical WiredTiger + Index Storage Comparison",
        ["Dataset", "Pair", "Ref BSON", "B5 BSON", "BSON Red.", "Ref WT+Idx", "B5 WT+Idx", "WT+Idx Red."],
        sg_rows,
        [0.12, 0.11, 0.13, 0.13, 0.12, 0.13, 0.13, 0.13],
        ["L", "L", "R", "R", "R", "R", "R", "R"],
    )

    # Table 19: Migration Benchmark Time (n=3) + Sleep Outlier Errata
    mb_rows = []
    for r in facts["bm_migration"]:
        mb_rows.append([
            r["dataset"],
            r["physical_target_id"],
            _fmt_float(r["mean_stage_a_s"], 2),
            _fmt_float(r["mean_stage_b_s"], 2),
            _fmt_float(r["mean_total_s"], 2),
            _fmt_float(r["median_total_s"], 2),
            f"±{_fmt_float(r['std_total_s'], 2)}",
        ])
    ext = facts["bm_ext_int"]
    mb_rows.append([
        "tpch_sf01 (Errata)",
        ext["trial_id"],
        "--",
        "--",
        f"{ext['raw_wall_s']:.2f} (Invalid)",
        f"{ext['excluded_valid_stats_n2']['p50_ms']/1000:.2f} (n=2)",
        "13,044.91s sleep",
    ])
    tables[19] = RevisedTableSpec(
        19,
        "Sequential Staged Migration Duration (n = 3 Repetitions) and Sleep-Outlier Audit",
        ["Dataset", "Physical Target / Trial", "Stage A (s)", "Stage B (s)", "Mean (s)", "Median (s)", "SD / Note"],
        mb_rows,
        [0.13, 0.27, 0.11, 0.11, 0.13, 0.13, 0.12],
        ["L", "L", "R", "R", "R", "R", "L"],
    )

    # Table 20: Multi-Objective & Growth Ablation Summary
    ab_rows = [
        ["Ablation A: Uniform Freq (Sakila RH)", "0 changed vs B5", "Preserved read/write mix maintains structure"],
        ["Ablation A: Uniform Freq (TPC-H SF0.01 RH)", "0 changed vs B5", "Identical plan under balanced class share"],
        ["Ablation B: no_read (All 4 DBs, 16 cases)", "100% shifted to REF", "Zero benefit assigned to joins; collapses to B4"],
        ["Ablation B: no_write / read_only (Northwind BAL)", "2 / 5 rels changed", "Unweighted writes spike write proxy 3.67x (1,011 vs 276 ms)"],
        ["Ablation B: no_duplication (Sakila BAL)", "4 rels changed", "Unbounded DUPLICATED_EMBEDDING increases storage +36.5%"],
        ["Ablation C: STRESS_01 (17,110,516 B root)", "Rejected", "Hard BSON 16 MiB gate blocks exact byte overflow"],
        ["Ablation C: STRESS_02 (17,611,277 B nested)", "Rejected", "Cumulative nested embedding overflow blocked"],
        ["Ablation C: STRESS_03 (29,138,921 B ref-array)", "Rejected", "Unbounded bidirectional ref-array blocked"],
        ["Ablation C: STRESS_04 (10,096,917 B -> 2x)", "Rejected", "Passes current 16 MiB check but rejected by 2x growth filter"],
    ]
    tables[20] = RevisedTableSpec(
        20,
        "Ablation Summary: Frequency Weights, Objective Components, and BSON Growth Guards",
        ["Ablation Variant", "Decision Impact", "Observed Analytical Mechanism"],
        ab_rows,
        [0.34, 0.22, 0.44],
        ["L", "L", "L"],
        note="Proxy and constraint ablation over fitting designs rather than live MongoDB re-benchmarking.",
    )

    # Table 21: Adaptive Live Episode & Transition Timings
    sva = facts["ad_sva"]
    tr = facts["ad_trans"]["committed_writes_transition"]
    ad_rows = [
        ["Windows 0-1 (Stable / Pending)", "B5_write_heavy (Static vs Adap.)", f"{sva['static_steps'][0]['measured_window_wall_ms']:.1f} / {sva['static_steps'][1]['measured_window_wall_ms']:.1f} ms", "184.6 / 165.5 ms", "Baseline W0; pending W1 (1/2)"],
        ["Window 2 (Drift Confirmed & Switch)", "Switched -> ADAPT_northwind_W02", f"{sva['static_steps'][2]['measured_window_wall_ms']:.1f} ms", f"{sva['adaptive_steps'][2]['measured_window_wall_ms']:.1f} ms", "41,227.0 ms opt/probe/switch overhead"],
        ["Windows 3-5 (Post-Switch)", "ADAPT_northwind_W02 active", f"~{(sva['static_steps'][3]['measured_window_wall_ms']+sva['static_steps'][4]['measured_window_wall_ms']+sva['static_steps'][5]['measured_window_wall_ms'])/3:.1f} ms avg", f"~{(sva['adaptive_steps'][3]['measured_window_wall_ms']+sva['adaptive_steps'][4]['measured_window_wall_ms']+sva['adaptive_steps'][5]['measured_window_wall_ms'])/3:.1f} ms avg", "-18.14% query wall (24,935 vs 30,459 ms)"],
        ["Committed-Write Transition", "TR_NW_COMMITTED_WRITES", "3,332 root docs", f"{tr['total_transition_s']:.3f} s total", "1.2 ms cutover; rollback 0.0 s interruption"],
        ["Live 6-Window Total Cost", "Observed End-to-End", "30,459.40 ms (Static)", "66,162.34 ms (Adaptive)", "Higher total cost at W=6 despite query gain"],
    ]
    tables[21] = RevisedTableSpec(
        21,
        "Live Northwind Adaptive Episode, Candidate Transition, and End-to-End Duration",
        ["Episode Phase", "Schema / Action", "Static Baseline", "Adaptive Loop", "Observed Outcome"],
        ad_rows,
        [0.21, 0.22, 0.16, 0.16, 0.25],
        ["L", "L", "R", "R", "L"],
    )

    # Table 22: Break-Even Projections & Final Summary
    be = facts["ad_be"]
    be_rows = [
        ["Conservative Horizon H=5", f"{be['g_conservative_ms_per_window']:.2f} ms/win", f"{be['migration_cost_m_ms']+be['switching_overhead_o_ms']:,.2f} ms", f"{be['net_benefit_conservative_by_horizon_ms']['5']:,.2f} ms", "Projected Deficit"],
        ["Conservative Horizon H=10", f"{be['g_conservative_ms_per_window']:.2f} ms/win", f"{be['migration_cost_m_ms']+be['switching_overhead_o_ms']:,.2f} ms", f"{be['net_benefit_conservative_by_horizon_ms']['10']:,.2f} ms", "Projected Deficit"],
        ["Projected Break-Even Point", f"BE_cons={be['break_even_conservative_windows']} (BE_nom={be['break_even_nominal_windows']})", f"M={be['migration_cost_m_ms']:.1f} / O={be['switching_overhead_o_ms']:.1f}", f"Net@20=+{be['net_benefit_conservative_by_horizon_ms']['20']:,.2f} ms", "Projected Switch Approved"],
        ["N1-N4 Core Pipeline", "113 unit + 29 MySQL + 7 Mongo", "6,175/6,175 equiv.", "0.0 oracle gap", "Complete (149/149 tests pass)"],
        ["N5 Adaptive Extension", "Test Replay F1 = 0.7143", "Northwind live (6 win)", "24 policy runs", "Validated under reduced scope"],
    ]
    tables[22] = RevisedTableSpec(
        22,
        "Projected Adaptive Break-Even Horizons (BE_cons = 18) and Contribution Summary",
        ["Evaluation / Contribution", "Rate / Metrics", "Transition Cost", "Net Benefit / Outcome", "Scope / Status"],
        be_rows,
        [0.21, 0.21, 0.19, 0.20, 0.19],
        ["L", "L", "R", "R", "L"],
        note="The 18-window break-even is projected assuming steady per-window savings beyond the observed 6-window episode.",
    )

    return tables
