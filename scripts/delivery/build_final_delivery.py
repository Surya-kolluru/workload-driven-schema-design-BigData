"""Assemble, export, validate, and checksum final_delivery/ (Phase 10)."""
from __future__ import annotations

import csv
import hashlib
import json
import re
import shutil
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
import zipfile
import zlib
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts.delivery.academic_report import build_comprehensive_project_report
from scripts.delivery.btech_export import generate_btech_project_report
from scripts.delivery.diagrams import render_architecture_diagrams
from scripts.delivery.loader import load_all_verified_facts
from scripts.delivery.manuscript import (
    build_base_paper_comparison,
    build_limitations_and_future_work,
    build_research_manuscript,
)
from scripts.delivery.reports import (
    build_delivery_readme,
    build_executive_summary,
    build_experimental_results_report,
    build_phase_wise_report,
    build_reproducibility_guide,
    build_research_contribution_report,
    build_start_here,
    build_technical_architecture_report,
    build_testing_and_validation_report,
)

DELIVERY = ROOT / "final_delivery"
ART = ROOT / "artifacts"


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _copy_figures() -> int:
    fig_dir = DELIVERY / "figures"
    fig_dir.mkdir(parents=True, exist_ok=True)
    # Render crisp architecture blueprints locally into artifacts/delivery/diagrams first
    diag_dir = ART / "delivery" / "diagrams"
    render_architecture_diagrams(diag_dir)
    count = 0
    for f in sorted(diag_dir.iterdir()):
        if f.suffix.lower() in (".png", ".svg"):
            shutil.copy2(f, fig_dir / f.name)
            count += 1
    phases = ["miner", "cost", "optimizer", "migration", "verification", "benchmark", "adaptive"]
    for ph in phases:
        pdir = ART / ph / "plots"
        if not pdir.exists():
            continue
        for f in sorted(pdir.iterdir()):
            if f.suffix.lower() in (".png", ".svg"):
                dst = fig_dir / f"{ph}_{f.name}"
                shutil.copy2(f, dst)
                count += 1
    return count


def _copy_tables() -> int:
    tbl_dir = DELIVERY / "tables"
    tbl_dir.mkdir(parents=True, exist_ok=True)
    sources = [
        "datasets/dataset_summary.csv",
        "baselines/baseline_summary.csv",
        "feasibility/baseline_feasibility_summary.csv",
        "optimizer/final_schema_comparison.csv",
        "migration/migration_summary.csv",
        "verification/dataset_equivalence_summary.csv",
        "verification/strategy_equivalence_summary.csv",
        "benchmark/heldout_benchmark_summary.csv",
        "benchmark/fitting_benchmark_summary.csv",
        "benchmark/speedup_comparison.csv",
        "benchmark/statistical_comparisons.csv",
        "benchmark/storage_comparison.csv",
        "benchmark/migration_benchmark_summary.csv",
        "benchmark/scale_comparison.csv",
        "benchmark/cost_prediction_validation.csv",
        "benchmark/ablation_results.csv",
        "adaptive/decision_ablation_results.csv",
        "research/literature_matrix.csv",
    ]
    count = 0
    for rel in sources:
        src = ART / rel
        if src.exists():
            shutil.copy2(src, tbl_dir / src.name)
            count += 1
    return count


def _write_manifests(facts: dict[str, Any], elapsed_min: float) -> None:
    mdir = DELIVERY / "manifests"
    mdir.mkdir(parents=True, exist_ok=True)

    claims = [
        ("C01", "Dataset Integrity", "All 4 canonical DBs verified source-to-MySQL (1,003,983 rows, 45 tables, 51 FKs)", "artifacts/datasets/content_verification.json; dataset_summary.csv", "OBSERVED", "VERIFIED"),
        ("C02", "N1 Spark Parsing", "20 workloads (12,760 ops) mined by Spark 3.5.8 + SQLGlot with 0 dead letters; 255 rel profiles", "artifacts/miner/parsing_audit.json; relationship_workload_profiles.json", "OBSERVED_PLUS_SYNTHETIC_LOG", "VERIFIED"),
        ("C03", "N2 Beam Optimizer", "Template-level 2.0.0 beam search matches 9/9 exhaustive oracle fixtures with 0.0 gap", "artifacts/optimizer/exhaustive_oracle_comparison.json; frozen_schema_manifest.json", "MODEL_VERIFIED", "VERIFIED"),
        ("C04", "N3 BSON 16 MiB Gate", "10 distinct B5 physical layouts exact bson.encode scanned (0 > 16,777,216 B); 16/16 child_2x feasible; 12/12 Phase 5 stress & 4/4 Ablation C rejections", "artifacts/feasibility/b5_exact_feasibility_summary.csv; stress_fixture_results.json; ablation_results.csv", "OBSERVED_PLUS_STRESS", "VERIFIED"),
        ("C05", "B3 Structural Infeasibility", "B3 refused on all 4 datasets (cycles / multi-parent ownership) without silent fallback", "artifacts/baselines/structural_infeasibility.json", "MODEL_VERIFIED", "VERIFIED"),
        ("C06", "Staged Migration Parity", "20 smig_* DBs (3.337M rows -> 2.506 GB exact BSON) match MongoDB $bsonSize 100% with 0 broken refs; 24/24 fault drills PASS", "artifacts/migration/destination_integrity_report.json; migration_summary.csv; failure_injection_report.json", "OBSERVED", "VERIFIED"),
        ("C07", "N4 Executed Equivalence", "100.0% RE across all 6,175 executed cases (1,505 reads, 350 writes, 4,320 held-out) via manual MQL; 215 B3 excluded; 7 SUP_NW_COLLATION preserved unsupported", "artifacts/verification/dataset_equivalence_summary.csv; strategy_equivalence_summary.csv; semantic_limitation_report.json", "OBSERVED_BOUNDED_SCOPE", "VERIFIED"),
        ("C08", "Primary Latency: tpch_sf001 Win", "B5 significantly faster on tpch_sf001 held-out (1.0262x vs B1[rec.] p_holm=0.0078; 1.0075x vs B2 p_holm=0.0195)", "artifacts/benchmark/statistical_comparisons.csv", "OBSERVED_PAIRED_WILCOXON_N10", "VERIFIED_SIGNIFICANT_WIN"),
        ("C09", "Primary Latency: Northwind Loss", "B5 significantly slower on northwind held-out (0.5286x vs B1[rec.] p_holm=0.0039; 0.9061x vs B2 p_holm=0.0039)", "artifacts/benchmark/statistical_comparisons.csv", "OBSERVED_PAIRED_WILCOXON_N10", "VERIFIED_NEGATIVE_RESULT"),
        ("C10", "Primary Latency: Inconclusive Pair", "sakila (p_holm=0.1680) and tpch_sf01 vs B1[rec.] (1.0996x paired, p_holm=0.1289) are statistically inconclusive", "artifacts/benchmark/statistical_comparisons.csv; research_findings.json", "OBSERVED_PAIRED_WILCOXON_N10", "VERIFIED_INCONCLUSIVE"),
        ("C11", "Storage & Migration vs Reconstructed B1", "B5 cuts BSON by 39.1%-58.8%, tpch_sf01 WT+Idx by 50.41%, and tpch_sf01 migration time by 62.2% vs independent B1 reconstruction (n=3 descriptive)", "artifacts/benchmark/storage_comparison.csv; migration_benchmark_summary.csv", "OBSERVED", "VERIFIED"),
        ("C12", "Sleep Outlier Isolation", "SEC_BND_tpch_sf01_analytical_fitting_B02__B1 had 13,044.91 s OS sleep gaps (valid_trial=False, n=2 vs n=3 reported)", "artifacts/benchmark/external_interruption_report.json", "OBSERVED", "VERIFIED_ERRATA"),
        ("C13", "N5 Drift & Projected Break-Even", f"Causal <=W2 candidate (test F1={facts['ad_drift']['test_evaluation_result']['f1_score']}); query wall -18.14% over 6 windows while end-to-end 66.16s>30.46s; BE_cons={facts['ad_be']['break_even_conservative_windows']} is PROJECTED (not observed; measured M=2.86s post-switch, pre-switch est 18-19w)", "artifacts/adaptive/breakeven_results.json; static_vs_adaptive_results.json", "OBSERVED_PLUS_PROJECTION", "VERIFIED_MINIMUM_SCOPE"),
        ("C14", "Base-Paper & Literature Audit", "14 verified bibliography entries (1 full-PDF audited base paper TMSDRDND p.23 no code; 13 bibliographic-only external studies)", "artifacts/research/base_paper_manifest.json; literature_matrix.csv; references.bib", "PRIMARY_PDF_PLUS_BIB", "VERIFIED"),
    ]
    with (mdir / "claim_evidence_matrix.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["claim_id", "topic", "claim_summary", "artifact_evidence", "provenance", "status"])
        w.writerows(claims)

    contribs = [
        ("N1", "Spark SQL Log Mining", "src/schema_mig/miner/", "parsing_audit.json; spark_window_profiles.json", "0 dead letters (20 batch + 6 adaptive windows)", "COMPLETE_VERIFIED"),
        ("N2", "Multi-Objective Cost & Beam Search", "src/schema_mig/cost/; optimizer/", "calibration_coefficients.json; exhaustive_oracle_comparison.json", "0.0 gap across 9/9 oracle fixtures", "COMPLETE_VERIFIED"),
        ("N3", "Hard BSON 16 MiB & Growth Filter", "src/schema_mig/bson_feasibility/", "b5_exact_feasibility_summary.csv; b5_growth_verification.json", "16/16 feasible <= 16,777,216 B; 4/4 stress blocked", "COMPLETE_VERIFIED"),
        ("N4", "Differential SQL vs. Hand-Written MQL", "queries/mql/; src/schema_mig/verification/", "dataset_equivalence_summary.csv; strategy_equivalence_summary.csv", "100.0% RE on 6,175 executed cases (7 collab probes unsupported)", "COMPLETE_VERIFIED"),
        ("N5", "Workload Drift & Break-Even Re-Decision", "src/schema_mig/adaptive/", "drift_detection_results.json; breakeven_results.json; schema_transition_timings.json", "Live NW causal W2 drift; BE=18 projected (<=20); 6-w end-to-end higher", "VERIFIED_MINIMUM_SCOPE"),
    ]
    with (mdir / "contribution_status_matrix.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["contribution_id", "title", "modules", "primary_artifacts", "verified_evidence", "final_status"])
        w.writerows(contribs)

    comp = {
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "project": "Workload-Driven Embed/Reference Schema Design",
        "elapsed_monotonic_minutes_from_session_start": round(elapsed_min, 2),
        "phases_completed": ["0", "1", "2", "3", "4", "5", "6", "7", "8_V1_1_ERRATA", "9_MINIMUM_SCOPE", "10_PACKAGING"],
        "test_summary": facts["ad_tests"],
        "phase8_status": "PASS",
        "phase9_status": "PHASE9_VERIFIED_MINIMUM_SCOPE",
        "local_only_verified": not (ROOT / ".git").exists(),
    }
    (mdir / "final_completion_status.json").write_text(json.dumps(comp, indent=2) + "\n", encoding="utf-8")


def _export_pandoc(md_path: Path, out_path: Path) -> None:
    cmd = [
        "pandoc",
        str(md_path),
        "-o",
        str(out_path),
        "--from=markdown+tex_math_dollars+pipe_tables+fenced_code_blocks+backtick_code_blocks",
        f"--resource-path={DELIVERY / 'reports'};{DELIVERY / 'figures'}",
        "--toc",
    ]
    if out_path.suffix.lower() == ".pdf":
        cmd.extend([
            "--pdf-engine=xelatex",
            "--pdf-engine-opt=-interaction=nonstopmode",
            "-V", "mainfont=Cambria",
            "-V", "sansfont=Calibri",
            "-V", "monofont=Consolas",
            "-V", "mathfont=Cambria Math",
            "-V", "geometry:margin=0.85in",
            "-V", "fontsize=10.5pt",
        ])
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=180, check=False)
    if res.returncode != 0:
        raise RuntimeError(f"pandoc failed for {out_path.name}: {res.stderr or res.stdout}")
    for line in (res.stderr or "").splitlines():
        if any(k in line.lower() for k in ("could not fetch resource", "missing character", "file not found")):
            print(f"[PANDOC_WARN {out_path.name}] {line}")


def _validate_exports(exports: list[Path]) -> dict[str, Any]:
    results: dict[str, Any] = {}
    for p in exports:
        if not p.exists() or p.stat().st_size == 0:
            raise RuntimeError(f"Missing or empty export: {p}")
        if p.suffix.lower() == ".docx":
            with zipfile.ZipFile(p, "r") as zf:
                xml_bytes = zf.read("word/document.xml")
                ET.fromstring(xml_bytes)
                results[p.name] = {"bytes": p.stat().st_size, "xml_bytes": len(xml_bytes), "status": "VALID_DOCX"}
        elif p.suffix.lower() == ".pdf":
            raw = p.read_bytes()
            if not raw.startswith(b"%PDF-") or b"%%EOF" not in raw[-128:]:
                raise RuntimeError(f"Invalid PDF structure in {p}")
            pages = len(re.findall(rb"/Type\s*/Page\b", raw))
            for m in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", raw, re.DOTALL):
                try:
                    dec = zlib.decompress(m.group(1))
                    pages += len(re.findall(rb"/Type\s*/Page\b", dec))
                except zlib.error:
                    pass
            if pages <= 0:
                raise RuntimeError(f"Zero pages detected in {p}")
            results[p.name] = {"bytes": len(raw), "pages": pages, "status": "VALID_PDF"}
    return results


def main() -> int:
    facts = load_all_verified_facts()
    clk = json.loads((ROOT / "runtime" / "tmp" / "phase9_10_clock.json").read_text(encoding="utf-8"))
    elapsed_min = (time.monotonic() - float(clk["t0_monotonic"])) / 60.0

    if DELIVERY.exists():
        shutil.rmtree(DELIVERY)
    rep_dir = DELIVERY / "reports"
    exp_dir = DELIVERY / "exports"
    ref_dir = DELIVERY / "references"
    rep_dir.mkdir(parents=True, exist_ok=True)
    exp_dir.mkdir(parents=True, exist_ok=True)
    ref_dir.mkdir(parents=True, exist_ok=True)

    fig_count = _copy_figures()
    tbl_count = _copy_tables()
    shutil.copy2(ART / "research" / "references.bib", ref_dir / "references.bib")

    reports_map = {
        "Research_Manuscript.md": build_research_manuscript(facts),
        "Complete_Project_Report.md": build_comprehensive_project_report(facts),
        "Executive_Summary.md": build_executive_summary(facts),
        "Experimental_Results_Report.md": build_experimental_results_report(facts),
        "Research_Contribution_Report.md": build_research_contribution_report(facts),
        "Phase_Wise_Implementation_Report.md": build_phase_wise_report(facts),
        "Technical_Architecture_Report.md": build_technical_architecture_report(),
        "Testing_and_Validation_Report.md": build_testing_and_validation_report(facts),
        "Base_Paper_Comparison.md": build_base_paper_comparison(facts),
        "Limitations_and_Future_Work.md": build_limitations_and_future_work(facts),
        "Reproducibility_Guide.md": build_reproducibility_guide(),
    }
    for name, body in reports_map.items():
        (rep_dir / name).write_text(body + "\n", encoding="utf-8")
    (DELIVERY / "README.md").write_text(build_delivery_readme() + "\n", encoding="utf-8")
    (DELIVERY / "START_HERE.md").write_text(build_start_here(facts) + "\n", encoding="utf-8")

    _write_manifests(facts, elapsed_min)

    btech_info = generate_btech_project_report()

    export_specs = [
        (rep_dir / "Complete_Project_Report.md", exp_dir / "Complete_Project_Report.docx"),
        (rep_dir / "Complete_Project_Report.md", exp_dir / "Complete_Project_Report.pdf"),
        (rep_dir / "Research_Manuscript.md", exp_dir / "Research_Manuscript.docx"),
        (rep_dir / "Research_Manuscript.md", exp_dir / "Research_Manuscript.pdf"),
        (rep_dir / "Experimental_Results_Report.md", exp_dir / "Experimental_Results_Report.docx"),
        (rep_dir / "Technical_Architecture_Report.md", exp_dir / "Technical_Architecture_Report.pdf"),
        (rep_dir / "Testing_and_Validation_Report.md", exp_dir / "Testing_and_Validation_Report.pdf"),
    ]
    for src_md, out_file in export_specs:
        _export_pandoc(src_md, out_file)

    all_exports = [dst for _src, dst in export_specs] + [
        Path(btech_info["docx_path"]),
        Path(btech_info["pdf_path"]),
    ]
    exp_validation = _validate_exports(all_exports)

    # Build final SHA-256 manifest AFTER all exports and manifests exist
    manifest_entries: dict[str, dict[str, Any]] = {}
    for p in sorted(DELIVERY.rglob("*")):
        if p.is_file() and p.name != "final_artifact_manifest.json":
            rel = str(p.relative_to(DELIVERY)).replace("\\", "/")
            manifest_entries[rel] = {"bytes": p.stat().st_size, "sha256": _sha256(p)}

    (DELIVERY / "manifests" / "final_artifact_manifest.json").write_text(
        json.dumps({
            "generated_at_utc": datetime.now(UTC).isoformat(),
            "file_count": len(manifest_entries),
            "figures_copied": fig_count,
            "tables_copied": tbl_count,
            "exports_validated": exp_validation,
            "files": manifest_entries,
        }, indent=2) + "\n",
        encoding="utf-8",
    )

    print(
        f"FINAL_DELIVERY_COMPLETE: reports={len(reports_map)} exports={len(exp_validation)} "
        f"figures={fig_count} tables={tbl_count} manifest_files={len(manifest_entries)} "
        f"elapsed_min={elapsed_min:.2f}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
