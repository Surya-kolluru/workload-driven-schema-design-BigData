# Benchmark Reproducibility Guide (Phase 8)

All Phase 8 scripts execute sequentially on `<REPO_ROOT>/` with zero remote services, zero global environment changes, and durable JSONL checkpoints enabling safe resumption.

## Exact Reproduction Sequence

```powershell
$env:PYTHONPATH = "./src:."

# 1. Freeze protocol, verify Phase 5-7 admission & deployment equivalence, build trial schedule
.venv\Scripts\python.exe scripts\benchmark\run_preflight.py

# 2. Run Ablations A-D & fitting-only sensitivity sweeps (DB-free)
.venv\Scripts\python.exe scripts\benchmark\run_ablation_studies.py

# 3. Collect live MongoDB WiredTiger & index storage stats across all 20 canonical targets
.venv\Scripts\python.exe scripts\benchmark\run_storage_benchmarks.py

# 4. Run MySQL 8.4 admission reference + 120 relational reference trials (general_log=OFF)
.venv\Scripts\python.exe scripts\benchmark\run_latency_benchmarks.py --stage mysql --resume

# 5. Qualify all 60 full fitting/held-out sequences + complete all 120 distinct primary held-out MongoDB trials
.venv\Scripts\python.exe scripts\benchmark\run_latency_benchmarks.py --stage mongo --resume

# 5b. Archive V1 protocol & build V1.1 resource-scoped amendment + bounded 60-op schedules
.venv\Scripts\python.exe scripts\benchmark\prepare_revised_protocol.py

# 5c. Audit Ablation A frequency normalization (within op class, preserving intensity & R/W mix)
.venv\Scripts\python.exe scripts\benchmark\audit_ablation_frequency.py

# 5d. Qualify all 48 bounded 60-op prefixes + run 144 BOUNDED_FITTING_EXPLORATORY MongoDB trials
.venv\Scripts\python.exe scripts\benchmark\run_bounded_secondary.py --stage mysql --resume
.venv\Scripts\python.exe scripts\benchmark\run_bounded_secondary.py --stage mongo --resume

# 5e. Collect read-only explain("executionStats") observations outside timed trials
.venv\Scripts\python.exe scripts\benchmark\run_bottleneck_explain.py

# 6. Run 3x fresh staged BSON-spool migrations across 12 distinct primary targets (36 migrations)
.venv\Scripts\python.exe scripts\benchmark\run_migration_benchmarks.py --resume

# 7. Run V1.1 consolidation, statistical analysis, bounded cost-model validation & TPC-H scale comparison
.venv\Scripts\python.exe scripts\benchmark\analyze_v1_1.py

# 8. Generate 20 publication-quality figures (PNG + SVG)
.venv\Scripts\python.exe scripts\benchmark\generate_plots_v1_1.py

# 9. Independent V1.1 QA & provenance audit
.venv\Scripts\python.exe scripts\benchmark\run_phase8_qa.py
```

## Checkpointing & Recovery

- Trial checkpoints live under `runtime/tmp/benchmark_checkpoints/{mysql_trials,mongo_trials,migration_reps}.jsonl`.
- Operation-level raw Parquet chunks live under `runtime/tmp/benchmark_cache/{mysql_ops,mongo_ops}/`.
- Re-running with `--resume` preserves all valid completed trials without duplicating records or rerunning successful blocks.
