# Migration Reproducibility & Restoration Commands

All scripts run in `<REPO_ROOT>/` using `.venv\Scripts\python.exe` with `PYTHONPATH=./src` and keep Spark stopped and MySQL/MongoDB sequential.

## Commands

```powershell
$env:PYTHONPATH = "./src"

# 1. Inspect logical matrix & distinct physical/deployment targets
.venv\Scripts\python.exe -c "from schema_mig.migration import build_migration_matrix; _, tgts, st = build_migration_matrix(); print(st); print([(t.physical_target_id, t.target_db_name, t.covered_logical_ids) for t in tgts])"

# 2. Execute a single eligible migration cleanly (MySQL Stage A -> MongoDB Stage B)
.venv\Scripts\python.exe scripts\migration\run_migration.py --logical-id northwind/B1

# 3. Independently verify an existing persisted MongoDB target against MySQL source digests
.venv\Scripts\python.exe scripts\migration\verify_migration.py --logical-id northwind/B1

# 4. Deterministically reset or restore a project-owned target (ownership check enforced)
.venv\Scripts\python.exe scripts\migration\restore_migration.py --logical-id northwind/B1

# 5. Execute all eligible distinct targets + artifacts + 10 plots
.venv\Scripts\python.exe scripts\migration\run_all_migrations.py

# 6. Execute 24-case failure-injection suite & Phase 6 independent QA gate
.venv\Scripts\python.exe scripts\migration\run_failure_injection_suite.py
.venv\Scripts\python.exe scripts\migration\run_phase6_qa.py
```
