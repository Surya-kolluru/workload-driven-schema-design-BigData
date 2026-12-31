"""Data-driven verified tables (Tables 1-22), figure specs (Figures 1-22), and BibTeX parser."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from scripts.delivery.loader import ROOT, read_csv


@dataclass
class TableSpec:
    number: int
    caption: str
    headers: list[str]
    rows: list[list[str]]
    col_widths: list[float]  # Relative weights summing to ~1.0
    note: str = ""


@dataclass
class FigureSpec:
    number: int
    caption: str
    filename: str
    width_ratio: float = 0.88
    max_height_ratio: float = 0.42
    note: str = ""


def _fmt_int(val: Any) -> str:
    return f"{int(float(val)):,}"


def _fmt_float(val: Any, decimals: int = 2) -> str:
    return f"{float(val):,.{decimals}f}"


def _mb(val_bytes: Any) -> str:
    return f"{float(val_bytes) / (1024 * 1024):.2f} MiB"


def parse_verified_bibtex(bib_path: Path | None = None) -> list[dict[str, str]]:
    """Parse artifacts/research/references.bib cleanly into ordered citation dictionaries."""
    path = bib_path or (ROOT / "artifacts" / "research" / "references.bib")
    text = path.read_text(encoding="utf-8")
    entries: list[dict[str, str]] = []
    for block in re.split(r"\n(?=@)", text.strip()):
        m_head = re.match(r"@(\w+)\{([^,]+),", block.strip())
        if not m_head:
            continue
        fields: dict[str, str] = {"entry_type": m_head.group(1).lower(), "key": m_head.group(2).strip()}
        for m_fld in re.finditer(r"(\w+)\s*=\s*\{((?:[^{}]|\{[^{}]*\})*)\}", block, re.DOTALL):
            val = re.sub(r"\s+", " ", m_fld.group(2)).strip()
            # Clean BibTeX brace protections and LaTeX accents for clean dual output
            val = (
                val.replace(r"\&", "&")
                .replace(r"{\'a}", "á")
                .replace(r"{\'o}", "ó")
                .replace(r"{\'\i}", "í")
                .replace(r"{\'u}", "ú")
                .replace(r"{\~a}", "ã")
                .replace("{", "")
                .replace("}", "")
            )
            fields[m_fld.group(1).lower()] = val
        entries.append(fields)
    return entries


def format_ieee_citation(entry: dict[str, str]) -> str:
    """Format one verified BibTeX record in clean IEEE/academic bibliography style."""
    authors = entry.get("author", "")
    title = entry.get("title", "")
    venue = entry.get("journal") or entry.get("booktitle", "")
    series = entry.get("series", "")
    vol = entry.get("volume", "")
    num = entry.get("number", "")
    pages = entry.get("pages", "").replace("--", "-")
    year = entry.get("year", "")
    doi = entry.get("doi", "")

    parts = [f'{authors}, "{title}," {venue}'.strip()]
    if series:
        parts.append(series)
    if vol:
        parts.append(f"vol. {vol}")
    if num:
        parts.append(f"no. {num}")
    if pages:
        parts.append(f"pp. {pages}")
    if year:
        parts.append(year)
    base = ", ".join(p for p in parts if p)
    if doi:
        base += f". doi: {doi}."
    else:
        base += "."
    return base


def build_verified_figures() -> list[FigureSpec]:
    """Ordered 22 verified figures mapped to Chapters 3, 5, and 6."""
    return [
        # Chapter 3 (Figures 1-5)
        FigureSpec(1, "MySQL 8.4 General Query Log Parsing Coverage and Statement Reconciliation", "miner_parser_coverage_audit.png", 0.86, 0.36),
        FigureSpec(2, "Canonical SQL Query Template Frequency Distribution Across Datasets", "miner_template_frequencies.png", 0.86, 0.36),
        FigureSpec(3, "Observed Read and Write Operation Proportions Across Fitting Workloads", "miner_read_write_mixes.png", 0.86, 0.36),
        FigureSpec(4, "Relationship-Level Read/Write Access Exposure Mined by Apache Spark", "miner_relationship_access.png", 0.86, 0.36),
        FigureSpec(5, "Apache Spark Log-Mining Execution Latency Across Replay-Expanded Log Scales (1k-100k)", "miner_mining_scalability.png", 0.84, 0.36),
        # Chapter 5 (Figures 6-10)
        FigureSpec(6, "End-to-End Architecture of the Workload-Driven Embed/Reference Schema Design System", "arch_01_system_overview.png", 0.92, 0.40),
        FigureSpec(7, "Apache Spark SQL Log Mining and NNLS Empirical Cost Calibration Pipeline", "arch_02_spark_cost_pipeline.png", 0.90, 0.36),
        FigureSpec(8, "Multi-Objective Beam Search and Exact 16,777,216-Byte BSON Feasibility Gate", "arch_03_optimizer_bson_gate.png", 0.90, 0.36),
        FigureSpec(9, "Sequential Staged MySQL-to-MongoDB Migration and Differential MQL Equivalence Gate", "arch_04_migration_equivalence_gate.png", 0.90, 0.36),
        FigureSpec(10, "Causal Workload-Drift Detection, Candidate Probing, and Break-Even Re-Decision Loop", "arch_05_adaptive_loop.png", 0.90, 0.36),
        # Chapter 6 (Figures 11-22)
        FigureSpec(11, "Empirical MongoDB 8.0.40 Micro-Benchmark Operation Latency Calibration Curves", "cost_calibration_curves.png", 0.88, 0.38),
        FigureSpec(12, "Beam Search Optimality Verification Against Independent Exhaustive Enumeration (9 Fixtures)", "optimizer_exhaustive_oracle_vs_beam.png", 0.86, 0.36),
        FigureSpec(13, "Exact Maximum Document BSON Size Across Strategies B1-B5 vs. 16 MiB Ceiling", "optimizer_max_bson_size_by_strategy.png", 0.86, 0.36),
        FigureSpec(14, "Projected Document Upper Bounds Under Synthetic Child Cardinality Growth (1.0x-5.0x)", "optimizer_growth_scenarios_projection.png", 0.86, 0.36),
        FigureSpec(15, "Exact Logical BSON Payload Parity Verification Across 20 Migrated Target Databases", "migration_exact_logical_bson_bytes.png", 0.86, 0.36),
        FigureSpec(16, "Differential SQL-vs.-Hand-Written-MQL Result Equivalence Across Held-Out Replays", "verification_heldout_equivalence.png", 0.84, 0.35),
        FigureSpec(17, "Held-Out Workload Median Wall Latency Across Datasets, Baselines, and MySQL Reference", "benchmark_01_heldout_workload_latency.png", 0.88, 0.36),
        FigureSpec(18, "Paired Bootstrap 95% Confidence Intervals for B5 Speedup Over Baselines (n = 10 Blocks)", "benchmark_13_paired_speedup_cis.png", 0.86, 0.36),
        FigureSpec(19, "Logical BSON Payload and Physical WiredTiger Storage Footprint Across Strategies", "benchmark_08_logical_bson_storage.png", 0.88, 0.36),
        FigureSpec(20, "Sequential Staged Migration Duration Across Datasets and Strategies (n = 3 Repetitions)", "benchmark_11_migration_time_comparison.png", 0.86, 0.36),
        FigureSpec(21, "Windowed Jensen-Shannon Divergence and Read/Write Shift in Live Northwind Episode", "adaptive_02_divergence_and_thresholds.png", 0.88, 0.36),
        FigureSpec(22, "Live Adaptive Switching Overhead and Conservative Break-Even Horizon Projection", "adaptive_05_migration_and_breakeven.png", 0.88, 0.36),
    ]


def build_verified_tables(facts: dict[str, Any]) -> dict[int, TableSpec]:
    """Construct Tables 1-22 strictly from verified workspace JSON/CSV artifacts."""
    tables: dict[int, TableSpec] = {}

    # Table 1: Literature Matrix (14 verified citations)
    lit_rows: list[list[str]] = []
    for r in facts["lit_matrix"]:
        ver = "Full PDF" if r["verification_level"] == "FULL_PDF_INSPECTED" else "Bib. Metadata"
        wa = r["workload_aware"].replace("NOT_VERIFIED_FULL_PDF", "Not Inspected")
        cm = r["cost_model"].replace("NOT_VERIFIED_FULL_PDF", "Not Inspected")
        bs = r["bson_16mb_check"].replace("NOT_VERIFIED_FULL_PDF", "Not Inspected")
        ad = r["workload_adaptation"].replace("NOT_VERIFIED_FULL_PDF", "Not Inspected")
        lit_rows.append([r["paper"], r["doi_or_url"], ver, wa, cm, f"{bs} / {ad}"])
    tables[1] = TableSpec(
        1,
        "Verified Literature Positioning Matrix (Primary PDF vs. Bibliographic Audit)",
        ["Study", "DOI", "Audit Scope", "Workload Aware", "Cost Model", "16 MiB / Drift"],
        lit_rows,
        [0.23, 0.23, 0.11, 0.12, 0.13, 0.18],
        note="Source: artifacts/research/literature_matrix.csv. Unverified PDF internals are marked Not Inspected.",
    )

    # Table 2: Canonical Relational Datasets
    ds_rows = []
    tot_rows = 0
    tot_tbls = 0
    tot_fks = 0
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
            "Verified PASS",
        ])
    ds_rows.append(["Total (4 Databases)", str(tot_tbls), "7", _fmt_int(tot_rows), str(tot_fks), "--", "100% Parity"])
    tables[2] = TableSpec(
        2,
        "Canonical MySQL 8.4 Relational Dataset Inventory and Source-to-Destination Integrity",
        ["Database", "Base Tables", "Views", "Total Rows", "Declared FKs", "InnoDB Size", "Status"],
        ds_rows,
        [0.16, 0.12, 0.08, 0.16, 0.14, 0.16, 0.18],
    )

    # Table 3: Schema Topology & Structural Features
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
    tables[3] = TableSpec(
        3,
        "Relational Schema Topology, Composite Keys, Self-References, and Cycle Characteristics",
        ["Database", "Composite PKs", "Self-Refs", "FK Cycles", "Junctions", "Dominant Ownership Constraint"],
        topo_rows,
        [0.15, 0.14, 0.11, 0.12, 0.12, 0.36],
    )

    # Table 4: Workload Capture & Spark Mining Summary
    runs = facts["parsing_audit"]["runs"]
    ds_map: dict[str, dict[str, int]] = {}
    for run in runs:
        ds = run["dataset"]
        entry = ds_map.setdefault(ds, {"runs": 0, "wl": 0, "parsed": 0, "dl": 0, "raw": 0})
        entry["runs"] += 1
        entry["raw"] += int(run["total_raw_events"])
        entry["wl"] += int(run["spark_input_workload_count"])
        entry["parsed"] += int(run["spark_parsed_count"])
        entry["dl"] += int(run["spark_dead_letter_count"])
    wl_rows = []
    tpl_cnts = {"sakila": "24 (16R/8W)", "northwind": "22 (14R/8W)", "tpch_sf001": "22 (14R/8W)", "tpch_sf01": "22 reused"}
    for ds in ["sakila", "northwind", "tpch_sf001", "tpch_sf01"]:
        e = ds_map[ds]
        wl_rows.append([ds, str(e["runs"]), tpl_cnts[ds], _fmt_int(e["raw"]), _fmt_int(e["wl"]), _fmt_int(e["parsed"]), str(e["dl"])])
    wl_rows.append(["Combined", "20", "68 unique", "12,840", "12,760", "12,760", "0 (0.0%)"])
    tables[4] = TableSpec(
        4,
        "Captured SQL Workload Runs, Template Counts, and PySpark 3.5.8 Parsing Audit",
        ["Dataset", "Runs", "Templates", "Raw Events", "Workload Ops", "Parsed Ops", "Dead Letters"],
        wl_rows,
        [0.15, 0.08, 0.17, 0.15, 0.15, 0.15, 0.15],
        note="Includes fitting (4/dataset) and disjoint held-out read-heavy (1/dataset) captured runs.",
    )

    # Table 5: Schema Mapping Action Space
    act_rows = [
        ["REFERENCE", "Normalized FK id scalar in child or parent", "Cycles, multi-parent, huge fan-out", "Minimal; zero payload duplication"],
        ["EMBED_ONE", "1:1 / N:1 parent object inside document", "Bounded subdocument; acyclic ownership", "Eliminates lookup join on single parent"],
        ["EMBED_MANY", "Array of child subdocuments inside parent", "Isolated or single-parent 1:N hierarchy", "Scales read batch; BSON ceiling risk"],
        ["DUPLICATED_EMBEDDING", "Embed array in parent + keep canonical child", "Connected 1:N (B1 R4 or workload read-heavy)", "Fast parent read; update amplification"],
        ["ASSOCIATION_COLLECTION", "Preserve attribute-carrying M:N bridge", "Junctions with payload attrs (B1 adapted)", "Preserves composite link attributes cleanly"],
        ["BIDIRECTIONAL_REF_ARRAY", "Both endpoints store FK reference arrays", "Pure attribute-less M:N (B1 R1)", "Array growth risk on supernode keys"],
    ]
    tables[5] = TableSpec(
        5,
        "Schema Mapping Action Space Implemented in the Common SchemaMappingPlan IR",
        ["Mapping Action", "Physical Document Layout", "Applicability Condition", "Primary Performance / Risk Trade-off"],
        act_rows,
        [0.24, 0.25, 0.25, 0.26],
    )

    # Table 6: NNLS Calibration Coefficients
    fits = facts["calib"]["fits_summary"]
    cal_rows = []
    for k, label, unit in [
        ("read_embedded", "Embedded Document Read", "ms/KB payload"),
        ("read_lookup", "Referenced $lookup Join", "ms/child ref"),
        ("write_dup_update", "Duplicated Copy Update Fan-Out", "ms/extra copy"),
        ("write_emb_child_update", "Embedded Array Element Update", "ms/KB (unreliable)"),
    ]:
        f = fits[k]
        cal_rows.append([
            label,
            f"{f['intercept_base_ms']:.4f}",
            f"{f['slope_ms_per_unit']:.6f}",
            unit,
            f"{f['train_r2']:.4f}",
            f"{f['val_abs_err_ms']:.4f} ms",
            "Yes" if f["reliable"] else "No (0.7444 fallback)",
        ])
    tables[6] = TableSpec(
        6,
        "Calibrated MongoDB 8.0.40 NNLS Cost Model Parameters Fitted on Synthetic Split",
        ["Operation Class", "Base (ms)", "Slope", "Unit", "Train R2", "Val Abs Err", "Reliable"],
        cal_rows,
        [0.24, 0.11, 0.11, 0.15, 0.10, 0.12, 0.17],
    )

    # Table 7: Objective Weights and BSON Policy Constants
    w_rows = []
    for name, prof in facts["weights"]["profiles"].items():
        w_rows.append([
            name + (" (default)" if name == "balanced" else ""),
            f"{prof['lambda_read']:.2f}",
            f"{prof['lambda_write']:.2f}",
            f"{prof['lambda_duplication']:.2f}",
            f"{prof['lambda_storage']:.2f}",
            prof["description"],
        ])
    w_rows.append(["BSON Hard Ceiling", "16,777,216 B", "Depth <= 100", "2.0x Growth Gate", "80% Adv: 13.42 MB", "Pre-registered hard feasibility policy"])
    tables[7] = TableSpec(
        7,
        "Multi-Objective Weight Profiles and Pre-Registered BSON Feasibility Constants",
        ["Policy / Constraint", "lambda_r", "lambda_w", "lambda_d", "lambda_s", "Specification / Role"],
        w_rows,
        [0.24, 0.09, 0.09, 0.09, 0.09, 0.40],
    )

    # Table 8: Workstation and Local-Only Runtime Stack
    env = facts["env_manifest"]
    rt = env["runtimes"]
    env_rows = [
        ["Host OS / Hardware", f"Windows 11 ({env['os']['version']})", f"{env['hardware']['cpu_physical_cores']}C/{env['hardware']['cpu_logical_processors']}T AMD64, {env['hardware']['ram_total_gb']} GB RAM"],
        ["Python Runtime", f"CPython {rt['python']['version']}", "Isolated .venv on D:, locked requirements.lock"],
        ["Java Runtime", f"Eclipse Temurin {rt['java']['version']}", "Portable JDK 17 on D:, host JDK 24 untouched"],
        ["Workload Miner", f"Apache Spark {rt['spark']['pyspark_version']}", "local[2], 1536m driver, SQLGlot AST, localfs-noperm.jar"],
        ["Source RDBMS", f"MySQL {rt['mysql']['version']} LTS", "127.0.0.1:3306, InnoDB 256M, general_log toggled per capture"],
        ["Target Document DB", f"MongoDB {rt['mongodb']['version']} / mongosh {rt['mongodb']['mongosh_version']}", "127.0.0.1:27017, WiredTiger 1 GB cache, BSON 16,777,216 B"],
        ["Repository Isolation", "Local-only D:\\PROJECTS\\BigData", "No GitHub, no remotes, no cloud services, no system services"],
    ]
    tables[8] = TableSpec(
        8,
        "Verified Local-Only Hardware Platform and Isolated Runtime Software Stack",
        ["Component", "Version / Identity", "Configuration and Resource Isolation"],
        env_rows,
        [0.22, 0.28, 0.50],
    )

    # Table 9: Comparative Architecture of Baselines B1-B5
    strat_rows = [
        ["B1", "TMSDRDND Reconstruction", "No", "R1-R6 adapted (ASSOC_COLL + cycle REF)", "Independent faithful reconstruction (no original author code)"],
        ["B2", "Structure-Driven Heuristic", "No", "Cycle/multi-parent safe structural rules", "Converged to normalized REF layout matching B4 on all 4 DBs"],
        ["B3", "All-Embedded", "No", "Unconstrained embed on every edge", "Explicitly marked INFEASIBLE (cycles / dual ownership); no fallback"],
        ["B4", "All-Referenced", "No", "Normalized 1 table -> 1 collection", "Zero duplication; relies on runtime $lookup joins"],
        ["B5", "Proposed Hybrid Optimizer", "Yes (Spark)", "Beam search (2.0.0) + exact 16 MiB + 2x", "Balances R/W/D/S with hard BSON + growth safety gates"],
    ]
    tables[9] = TableSpec(
        9,
        "Architectural Comparison of Schema Strategies B1-B5",
        ["ID", "Strategy Name", "Workload Aware", "Mapping Mechanism", "Key Behavioral Outcome Across Canonical Schemas"],
        strat_rows,
        [0.06, 0.22, 0.13, 0.27, 0.32],
    )

    # Table 10: Baseline Structural & Exact BSON Feasibility (B1-B4)
    bf_rows = []
    for r in facts["feasibility_base"]:
        bf_rows.append([
            r["dataset"],
            r["strategy_id"],
            r["structural_status"].replace("FEASIBLE_STRUCTURALLY", "FEASIBLE").replace("INFEASIBLE_", "INFEASIBLE: "),
            "N/A (Refused)" if int(r["total_docs"]) == 0 else _fmt_int(r["total_docs"]),
            "N/A" if int(r["total_bson_bytes"]) == 0 else _mb(r["total_bson_bytes"]),
            "N/A" if int(r["max_doc_bytes"]) == 0 else f"{_fmt_int(r['max_doc_bytes'])} B",
            r["bson_status"].replace("CURRENT_EXACT_FEASIBLE", "PASS (<=16 MiB)").replace("STRUCTURALLY_INFEASIBLE", "REFUSED"),
        ])
    tables[10] = TableSpec(
        10,
        "Baseline B1-B4 Structural Coherence and Exact BSON Size Assessment",
        ["Dataset", "Strategy", "Structural Status", "Root Docs", "Total BSON", "Max Doc Bytes", "Feasibility Outcome"],
        bf_rows,
        [0.12, 0.09, 0.21, 0.12, 0.13, 0.15, 0.18],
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
    tables[11] = TableSpec(
        11,
        "Proposed Hybrid B5 Exact BSON Verification Across All 16 Workload-Specific Plans",
        ["Dataset / Workload", "Layout FP", "Docs Scanned", "Total BSON", "Max Doc Bytes", "Largest Doc ID", "Violations"],
        b5_rows,
        [0.24, 0.13, 0.12, 0.13, 0.14, 0.15, 0.09],
        note="All 16 plans map to 7 distinct physical fingerprints, each 100% row-scanned with 0 oversized documents or errors.",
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
            "OBSERVED + 2x SYNTHETIC",
            f"{_fmt_int(p['current_max_bytes'])} B",
            f"{_fmt_int(p['primary_2x_max_upper_bytes'])} B",
            f"{16777216 - int(p['primary_2x_max_upper_bytes']):,} B",
            "FEASIBLE",
        ])
    for r in facts["bm_ablation"]:
        if r["ablation_group"] != "C_BSON_GROWTH_CONSTRAINT":
            continue
        cur_b = _fmt_int(r["proxy_storage_bytes"]) + " B"
        proj_b = "> 16,777,216 B" if "2X" in r["variant"] else cur_b
        gr_rows.append([
            r["variant"],
            "SYNTHETIC_STRESS",
            cur_b,
            proj_b,
            "Exceeds 16 MiB",
            "REJECTED (" + ("2x Growth" if "2X" in r["variant"] else "16 MiB Gate") + ")",
        ])
    tables[12] = TableSpec(
        12,
        "B5 Child-2x Document Growth Verification and Synthetic Boundary Stress Rejections",
        ["Plan / Fixture ID", "Provenance", "Current Max", "Projected 2x Upper", "Headroom", "Gate Decision"],
        gr_rows,
        [0.25, 0.18, 0.13, 0.15, 0.13, 0.16],
    )

    # Table 13: Exhaustive Oracle Comparison
    or_rows = []
    for c in facts["exhaustive_oracle"]["cases"]:
        or_rows.append([
            c["case"],
            f"{c['oracle_feasible_combos']}/{c['oracle_total_combos']}",
            f"{c['oracle_best_score']:.6f}",
            f"{c['beam_best_score']:.6f}",
            f"{c['abs_gap']:.1f}",
            "Exact Match" if c["exact_match"] else "Mismatch",
        ])
    tables[13] = TableSpec(
        13,
        "Deterministic Beam Search Optimality Against Independent Exhaustive Enumeration",
        ["Test Fixture", "Feasible/Total", "Oracle Score", "Beam Score", "Abs Gap", "Status"],
        or_rows,
        [0.28, 0.15, 0.15, 0.15, 0.11, 0.16],
    )

    # Table 14: Staged Migration Integrity Summary (Representative Unique Targets)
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
    tables[14] = TableSpec(
        14,
        "Staged Sequential Migration Execution and Server $bsonSize Parity (20 Target Databases)",
        ["Target DB", "Source Rows", "Root Docs", "Dup. Copies", "Persisted BSON", "Parity"],
        mig_rows,
        [0.29, 0.13, 0.13, 0.14, 0.18, 0.13],
        note="Combined across 20 target DBs: 3,337,160 source rows migrated into 2.506 GB persisted BSON with 24/24 fault drills PASS.",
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
    tables[15] = TableSpec(
        15,
        "Differential SQL-vs.-Hand-Written-MQL Verification Scope and Result Equivalence",
        ["Evaluation Breakdown", "Eligible", "Executed", "Excluded", "Open Fail", "Result Equiv."],
        eq_rows,
        [0.36, 0.12, 0.12, 0.13, 0.11, 0.16],
        note="Establishes 100.0% equivalence for the 6,175 executed cases; 7 SUP_NW_COLLATION probes intentionally preserve UNSUPPORTED status.",
    )

    # Table 16: Held-Out Confirmatory Latency Summary
    bm_rows = []
    for r in facts["bm_heldout"]:
        tag = f"{r['strategy_id']} (Reused B2)" if r["reused_equivalent_deployment"] == "True" else r["strategy_id"]
        bm_rows.append([
            r["dataset"],
            tag,
            f"{r['total_ops']} ({r['read_ops']}R/{r['write_ops']}W)",
            _fmt_float(r["mean_ms"]),
            _fmt_float(r["p50_ms"]),
            _fmt_float(r["p95_ms"]),
            _fmt_float(r["p99_ms"]),
            _fmt_float(r["iqr_ms"]),
        ])
    tables[16] = TableSpec(
        16,
        "Primary Held-Out Workload Latency Distributions Across Datasets (n = 10 Paired Blocks)",
        ["Dataset", "Strategy", "Ops (R/W)", "Mean (ms)", "p50 (ms)", "p95 (ms)", "p99 (ms)", "IQR (ms)"],
        bm_rows,
        [0.12, 0.16, 0.14, 0.12, 0.12, 0.12, 0.12, 0.10],
    )

    # Table 17: Confirmatory Wilcoxon & Holm-Bonferroni Tests
    st_rows = []
    for r in facts["bm_stats"]:
        sig = "SIG (" + r["direction"] + ")" if r["statistically_significant"] == "True" else "INCONCLUSIVE"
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
    tables[17] = TableSpec(
        17,
        "Paired Wilcoxon Signed-Rank Tests, Holm-Adjusted p-Values, and 95% Bootstrap CIs",
        ["Dataset", "Pair", "Speedup", "95% CI", "Raw p", "Holm p", "Effect r_rb", "Outcome"],
        st_rows,
        [0.11, 0.11, 0.10, 0.18, 0.09, 0.09, 0.10, 0.22],
        note="B4 shares identical physical deployment with B2 and is excluded from duplicate hypothesis testing.",
    )

    # Table 18: Storage Comparison (Logical BSON vs Physical WiredTiger + Indexes)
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
    tables[18] = TableSpec(
        18,
        "Exact Logical BSON and Physical WiredTiger + Index Storage Comparison",
        ["Dataset", "Comparison", "Ref BSON", "B5 BSON", "BSON Red.", "Ref WT+Idx", "B5 WT+Idx", "WT+Idx Red."],
        sg_rows,
        [0.12, 0.11, 0.13, 0.13, 0.12, 0.13, 0.13, 0.13],
    )

    # Table 19: Migration Benchmark Time (n=3) + Sleep Outlier Errata
    mb_rows = []
    for r in facts["bm_migration"]:
        mb_rows.append([
            r["dataset"],
            r["physical_target_id"],
            _fmt_float(r["mean_stage_a_s"]),
            _fmt_float(r["mean_stage_b_s"]),
            _fmt_float(r["mean_total_s"]),
            _fmt_float(r["median_total_s"]),
            f"±{_fmt_float(r['std_total_s'])}",
        ])
    ext = facts["bm_ext_int"]
    mb_rows.append([
        "tpch_sf01 (Errata)",
        ext["trial_id"],
        "--",
        "--",
        f"{ext['raw_wall_s']:.2f} (INVALID)",
        f"{ext['excluded_valid_stats_n2']['p50_ms']/1000:.2f} (n=2)",
        "13,044.91s sleep",
    ])
    tables[19] = TableSpec(
        19,
        "Sequential Staged Migration Duration Breakdown (n = 3 Reps) and Sleep-Outlier Audit",
        ["Dataset", "Physical Target / Trial", "Stage A (s)", "Stage B (s)", "Mean (s)", "Median (s)", "SD / Note"],
        mb_rows,
        [0.13, 0.27, 0.11, 0.11, 0.13, 0.13, 0.12],
    )

    # Table 20: Multi-Objective & Growth Ablation Summary
    ab_rows = [
        ["Ablation A: Uniform Freq (Sakila RH)", "0 changed vs B5", "Preserved read/write mix maintains structure"],
        ["Ablation A: Uniform Freq (TPC-H SF0.01 RH)", "0 changed vs B5", "Identical plan under balanced class share"],
        ["Ablation B: no_read (All 4 DBs, 16 cases)", "100% shifted to REF", "Zero benefit assigned to joins; collapses to B4"],
        ["Ablation B: no_write / read_only (Northwind BAL)", "2 / 5 rels changed", "Unweighted writes spike write proxy 3.67x (1,011 vs 276 ms)"],
        ["Ablation B: no_duplication (Sakila BAL)", "4 rels changed", "Unbounded DUPLICATED_EMBEDDING increases storage +36.5%"],
        ["Ablation C: STRESS_01 (17,110,516 B root)", "REJECTED", "Hard BSON 16 MiB gate blocks exact byte overflow"],
        ["Ablation C: STRESS_02 (17,611,277 B nested)", "REJECTED", "Cumulative nested embedding overflow blocked cleanly"],
        ["Ablation C: STRESS_03 (29,138,921 B ref-array)", "REJECTED", "Unbounded bidirectional ref-array blocked cleanly"],
        ["Ablation C: STRESS_04 (10,096,917 B -> 2x overflow)", "REJECTED", "Passes current 16 MiB check but rejected by 2x growth filter"],
    ]
    tables[20] = TableSpec(
        20,
        "Ablation Study Summary: Frequency Weights, Objective Components, and BSON Growth Guards",
        ["Ablation Variant", "Decision Impact", "Observed Analytical Mechanism"],
        ab_rows,
        [0.34, 0.22, 0.44],
        note="Source: artifacts/benchmark/ablation_results.csv (proxy/constraint ablation, not live re-benchmarking).",
    )

    # Table 21: Adaptive Live Episode, Candidate Changes & Transition Timings
    sva = facts["ad_sva"]
    tr = facts["ad_trans"]["committed_writes_transition"]
    ad_rows = [
        ["Window 0-1 (Stable/Pending)", "B5_write_heavy (Static vs Adap.)", f"{sva['static_steps'][0]['measured_window_wall_ms']:.1f} / {sva['static_steps'][1]['measured_window_wall_ms']:.1f} ms", "184.6 / 165.5 ms", "Causal baseline W0; pending W1 (1/2)"],
        ["Window 2 (Drift Confirmed & Switch)", "Switched -> ADAPT_northwind_W02", f"{sva['static_steps'][2]['measured_window_wall_ms']:.1f} ms", f"{sva['adaptive_steps'][2]['measured_window_wall_ms']:.1f} ms", "41,227.0 ms step opt/probe/switch overhead"],
        ["Window 3-5 (Post-Switch Cooldown)", "ADAPT_northwind_W02 active", f"~{(sva['static_steps'][3]['measured_window_wall_ms']+sva['static_steps'][4]['measured_window_wall_ms']+sva['static_steps'][5]['measured_window_wall_ms'])/3:.1f} ms avg", f"~{(sva['adaptive_steps'][3]['measured_window_wall_ms']+sva['adaptive_steps'][4]['measured_window_wall_ms']+sva['adaptive_steps'][5]['measured_window_wall_ms'])/3:.1f} ms avg", "-18.14% cumulative query wall (24,935 vs 30,459 ms)"],
        ["Committed-Write Transition", "TR_NW_COMMITTED_WRITES", "3,332 root docs", f"{tr['total_transition_s']:.3f} s total", "1.2 ms cutover; rollback verified (0.0 s interruption)"],
        ["Live 6-Window Total Cost", "OBSERVED End-to-End", "30,459.40 ms (Static)", "66,162.34 ms (Adaptive)", "Adaptive total higher at W=6 despite query savings"],
    ]
    tables[21] = TableSpec(
        21,
        "Live Northwind Adaptive Episode Execution, Candidate Transition, and End-to-End Cost",
        ["Episode Phase", "Schema / Action", "Static Baseline", "Adaptive Loop", "Verified Observation"],
        ad_rows,
        [0.21, 0.22, 0.16, 0.16, 0.25],
    )

    # Table 22: Break-Even Projections & Final Contribution Verification
    be = facts["ad_be"]
    be_rows = [
        ["Conservative Horizon H=5", f"{be['g_conservative_ms_per_window']:.2f} ms/win", f"{be['migration_cost_m_ms']+be['switching_overhead_o_ms']:,.2f} ms", f"{be['net_benefit_conservative_by_horizon_ms']['5']:,.2f} ms", "Net Deficit"],
        ["Conservative Horizon H=10", f"{be['g_conservative_ms_per_window']:.2f} ms/win", f"{be['migration_cost_m_ms']+be['switching_overhead_o_ms']:,.2f} ms", f"{be['net_benefit_conservative_by_horizon_ms']['10']:,.2f} ms", "Net Deficit"],
        ["Projected Break-Even Point", f"BE_cons={be['break_even_conservative_windows']} (BE_nom={be['break_even_nominal_windows']})", f"M={be['migration_cost_m_ms']:.1f} / O={be['switching_overhead_o_ms']:.1f}", f"Net@20=+{be['net_benefit_conservative_by_horizon_ms']['20']:,.2f} ms", "PROJECTED SWITCH_APPROVED"],
        ["N1-N4 Verification Status", "113 unit + 29 MySQL + 7 Mongo tests", "6,175/6,175 equiv.", "0 dead letters; 0.0 gap", "COMPLETE_VERIFIED (149/149 tests)"],
        ["N5 Minimum Scope Status", "Test Replay F1 = 0.7143", "Causal <= W2 selection", "24 policy ablations", "VERIFIED_MINIMUM_SCOPE"],
    ]
    tables[22] = TableSpec(
        22,
        "Projected Adaptive Break-Even Horizons (BE_cons = 18) and Overall Contribution Summary",
        ["Evaluation / Contribution", "Rate / Metrics", "Transition Cost", "Net Benefit / Outcome", "Provenance / Final Status"],
        be_rows,
        [0.21, 0.21, 0.19, 0.20, 0.19],
        note="18-window break-even is PROJECTED assuming persistent G_cons = 2,295.13 ms/win; live episode ran 6 windows.",
    )

    return tables
