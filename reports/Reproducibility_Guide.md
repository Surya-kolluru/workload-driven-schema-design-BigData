# Reproducibility Guide — Workload-Driven Embed/Reference Schema Design

## 1. Environment & Storage Constraints
- **OS / Hardware Reference:** Windows 11 Home x64, `15.71 GB` RAM, runtime/data/spools stored on `<REPO_ROOT>/` (`>= 10 GB` free disk & `>= 1 GB` free RAM required).
- **Local Only:** Zero `.git`, zero cloud services, zero GitHub Actions.
- **Isolated Stack:** Python `3.12.11` (`.venv`), Temurin JDK `17.0.21.1+2` (`runtime\jdk17`), PySpark `3.5.8`, MySQL `8.4.13` LTS (`127.0.0.1:3306`), MongoDB `8.0.40` (`127.0.0.1:27017`).
- **Sequential Rule:** Never run MySQL 8.4, MongoDB 8.0, and Spark simultaneously on `16 GB` RAM; use `scripts\environment\start-*.ps1` and `stop-*.ps1` cleanly.

## 2. Verified Verification Commands (Fast / Executed)
```powershell
# 1. Fast unit suite (113 tests, ~13 s, no DB required)
.venv\Scripts\python.exe -m pytest tests/unit -q

# 2. Fail-closed MySQL 8.4 + Spark integration (29 tests, ~4 min)
$env:REQUIRE_MYSQL_INTEGRATION='1'
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/environment/start-mysql.ps1
.venv\Scripts\python.exe -m pytest tests/integration -k "not mongo" -v
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/environment/stop-mysql.ps1

# 3. Fail-closed MongoDB 8.0 integration (7 tests, ~87 s)
$env:REQUIRE_MONGO_INTEGRATION='1'
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/environment/start-mongodb.ps1
.venv\Scripts\python.exe -m pytest tests/integration -k "mongo" -v
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/environment/stop-mongodb.ps1

# 4. Audit Phase 8 & Phase 9 artifacts (read-only / provenance check)
.venv\Scripts\python.exe scripts/benchmark/run_phase8_qa.py
.venv\Scripts\python.exe scripts/adaptive/run_phase9_qa.py
```

## 3. Pipeline & Delivery Generation Commands
- **Adaptive Loop (Phase 9, ~4 min sequential):** `run_phase9.py --stage {mysql,spark,mongo}` + `generate_adaptive_plots.py`.
- **Phase 8 Errata & Plots (~20 s):** `analyze_v1_1.py` + `generate_plots_v1_1.py`.
- **Phase 10 Documentation & Exports Regeneration (~40 s, DB-free):** `.venv\Scripts\python.exe scripts\delivery\build_final_delivery.py`.
- **Expensive Long-Running Pipelines (Do NOT rerun casually; checkpoints preserved):** Phase 6 full 20-target migration (`~30 min`), Phase 7 differential matrix (`~20 min`), Phase 8 full benchmark (`multi-hour` under `V1.1`).
- **Future Work Commands (Not Yet Implemented):** `MILP` exact solver comparison, `SPRT` adaptive probe scheduler, and `TPC-H SF 1.0` cluster evaluation.

