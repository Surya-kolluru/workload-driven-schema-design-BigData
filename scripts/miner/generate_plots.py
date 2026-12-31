"""Generate lightweight reproducible matplotlib plots strictly from Phase 3 artifacts."""
from __future__ import annotations

import csv
import json
from collections import defaultdict

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from schema_mig.datasets.db import PROJECT_ROOT

ART_MINER = PROJECT_ROOT / "artifacts" / "miner"
PLOTS_DIR = ART_MINER / "plots"


def main() -> int:
    PLOTS_DIR.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update({"font.size": 9, "figure.dpi": 140})

    # 1. Read/Write mix stacked bar chart across datasets (fitting splits)
    rw_rows = list(csv.DictReader((ART_MINER / "read_write_profiles.csv").open(encoding="utf-8")))
    fit_rows = [r for r in rw_rows if r["workload_tag"].endswith("_fitting")]
    if fit_rows:
        labels = [f"{r['dataset']}\n{r['workload_tag'].replace('_fitting','')}" for r in fit_rows]
        reads = [int(r["select_ops"]) for r in fit_rows]
        inserts = [int(r["insert_ops"]) for r in fit_rows]
        updates = [int(r["update_ops"]) for r in fit_rows]
        deletes = [int(r["delete_ops"]) for r in fit_rows]
        fig, ax = plt.subplots(figsize=(12, 4.8))
        x = range(len(labels))
        ax.bar(x, reads, label="SELECT")
        ax.bar(x, inserts, bottom=reads, label="INSERT")
        b2 = [a + b for a, b in zip(reads, inserts)]
        ax.bar(x, updates, bottom=b2, label="UPDATE")
        b3 = [a + b for a, b in zip(b2, updates)]
        ax.bar(x, deletes, bottom=b3, label="DELETE")
        ax.set_xticks(list(x))
        ax.set_xticklabels(labels, rotation=45, ha="right", fontsize=7.5)
        ax.set_ylabel("Captured SQL operations (count)")
        ax.set_title("Observed Read/Write Operation Mixes (MySQL 8.4 general_log, fitting splits)")
        ax.legend(ncol=4, loc="upper right", fontsize=8)
        fig.tight_layout()
        fig.savefig(PLOTS_DIR / "read_write_mixes.png")
        plt.close(fig)

    # 2. Top template frequencies (balanced fitting splits)
    freq_rows = list(csv.DictReader((ART_MINER / "query_frequency.csv").open(encoding="utf-8")))
    bal = defaultdict(list)
    for r in freq_rows:
        if r["workload_tag"] == "balanced_fitting":
            bal[r["dataset"]].append(r)
    if bal:
        ds_list = sorted(bal.keys())
        fig, axes = plt.subplots(2, 2, figsize=(11, 7.5))
        for ax, ds in zip(axes.flat, ds_list):
            top = sorted(bal[ds], key=lambda x: int(x["exec_count"]), reverse=True)[:10]
            names = [f"{r['template_fingerprint'][-6:]} ({r['statement_type']})" for r in top]
            vals = [int(r["exec_count"]) for r in top]
            ax.barh(names[::-1], vals[::-1])
            ax.set_title(f"{ds} — Top 10 Templates (balanced_fitting)")
            ax.set_xlabel("Captured executions")
        fig.suptitle("Spark-Mined Canonical Template Frequencies (OBSERVED_LOG)", fontsize=11)
        fig.tight_layout()
        fig.savefig(PLOTS_DIR / "template_frequencies.png")
        plt.close(fig)

    # 3. Relationship access profile (top 12 FKs per dataset across read_heavy_fitting)
    rel_rows = list(csv.DictReader((ART_MINER / "relationship_workload_profiles.csv").open(encoding="utf-8")))
    rh_rel = defaultdict(list)
    for r in rel_rows:
        if r["workload_tag"] == "read_heavy_fitting":
            rh_rel[r["dataset"]].append(r)
    if rh_rel:
        ds_list = sorted(rh_rel.keys())
        fig, axes = plt.subplots(2, 2, figsize=(12, 8.2))
        for ax, ds in zip(axes.flat, ds_list):
            top = sorted(rh_rel[ds], key=lambda x: int(x["total_access_ops"]), reverse=True)[:10]
            labels = [f"{r['parent_table']}<-{r['child_table']}" for r in top]
            r_ops = [int(r["read_join_ops"]) + int(r["self_join_ops"]) for r in top]
            w_ops = [int(r["write_exposure_ops"]) for r in top]
            y = range(len(labels))
            ax.barh(y, r_ops[::-1], label="Read/Self Join")
            ax.barh(y, w_ops[::-1], left=r_ops[::-1], label="Write Exposure")
            ax.set_yticks(list(y))
            ax.set_yticklabels(labels[::-1], fontsize=7.5)
            ax.set_title(f"{ds} — Relationship Access (read_heavy_fitting)")
            ax.set_xlabel("Operations")
            ax.legend(fontsize=7)
        fig.suptitle("Per-Relationship Read vs. Write Exposure (OBSERVED_LOG)", fontsize=11)
        fig.tight_layout()
        fig.savefig(PLOTS_DIR / "relationship_access.png")
        plt.close(fig)

    # 4. Parser coverage audit stacked bar
    audit = json.loads((ART_MINER / "parsing_audit.json").read_text(encoding="utf-8"))
    if audit.get("runs"):
        ar = audit["runs"]
        labels = [r["run_id"] for r in ar]
        parsed = [int(r["spark_parsed_count"]) for r in ar]
        dead = [int(r["spark_dead_letter_count"]) for r in ar]
        admin = [int(r["category_counts"]["admin"]) for r in ar]
        conn = [int(r["category_counts"]["connection"]) for r in ar]
        ign = [int(r["category_counts"]["ignored"]) for r in ar]
        fig, ax = plt.subplots(figsize=(12, 4.8))
        x = range(len(labels))
        ax.bar(x, parsed, label="Parsed workload")
        ax.bar(x, dead, bottom=parsed, label="Dead letter")
        b2 = [a + b for a, b in zip(parsed, dead)]
        ax.bar(x, admin, bottom=b2, label="Admin")
        b3 = [a + b for a, b in zip(b2, admin)]
        ax.bar(x, conn, bottom=b3, label="Connection")
        b4 = [a + b for a, b in zip(b3, conn)]
        ax.bar(x, ign, bottom=b4, label="Ignored")
        ax.set_xticks(list(x))
        ax.set_xticklabels(labels, rotation=55, ha="right", fontsize=6.5)
        ax.set_ylabel("Raw MySQL general_log events")
        ax.set_title("MySQL general_log Classification & Parse Audit (0 silent drops)")
        ax.legend(ncol=5, fontsize=7.5)
        fig.tight_layout()
        fig.savefig(PLOTS_DIR / "parser_coverage_audit.png")
        plt.close(fig)

    # 5. Scalability performance plot (replay-expanded synthetic logs)
    perf = json.loads((ART_MINER / "mining_performance.json").read_text(encoding="utf-8"))
    sc_ok = [r for r in perf.get("scalability_replay_expanded", []) if r.get("status") == "PASS"]
    if sc_ok:
        xs = [int(r["actual_records"]) for r in sc_ok]
        ys = [float(r["processing_sec"]) for r in sc_ok]
        rps = [float(r["records_per_sec"]) for r in sc_ok]
        fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10, 4.2))
        ax1.plot(xs, ys, marker="o")
        ax1.set_xscale("log")
        ax1.set_xlabel("Records (REPLAY_EXPANDED_SYNTHETIC_LOG)")
        ax1.set_ylabel("Spark processing time (s, excl. JVM startup)")
        ax1.set_title("Spark Mining Latency vs. Log Size")
        ax1.grid(True, alpha=0.3)

        ax2.plot(xs, rps, marker="s", color="tab:orange")
        ax2.set_xscale("log")
        ax2.set_xlabel("Records (REPLAY_EXPANDED_SYNTHETIC_LOG)")
        ax2.set_ylabel("Throughput (records/sec)")
        ax2.set_title("Spark Mining Throughput vs. Log Size")
        ax2.grid(True, alpha=0.3)
        fig.suptitle(f"Spark Scalability (JVM startup={perf.get('jvm_startup_sec')}s, driver={perf.get('driver_memory')})")
        fig.tight_layout()
        fig.savefig(PLOTS_DIR / "mining_scalability.png")
        plt.close(fig)

    print(f"Generated plots under {PLOTS_DIR}: {sorted(p.name for p in PLOTS_DIR.glob('*.png'))}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
