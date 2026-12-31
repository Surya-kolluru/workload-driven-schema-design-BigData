# Contributing Guide — Workload-Driven Embed/Reference Schema Design

Thank you for contributing to the **22AIE312 - Big Data** course research repository (`Workload-Driven Embed/Reference Schema Design`).

## Team Roles & Feature Branches

This repository uses feature branches reviewed via pull requests before merging into `main`:

- **K Hiroshini (`hiroshini/workload-optimization`)**:
  - SQL workload analysis, Apache Spark query-log mining (`src/schema_mig/miner/`), relationship profiling (`src/schema_mig/catalog/`), multi-objective cost calibration (`src/schema_mig/cost/`), global schema optimization (`src/schema_mig/optimizer/`), BSON feasibility & growth checks (`src/schema_mig/bson_feasibility/`), and corresponding tests and documentation.
- **K K Suryesh (`suryesh/migration-verification`)**:
  - Sequential MySQL-to-MongoDB migration (`src/schema_mig/migration/`), hand-written MQL library (`queries/mql/`) and differential SQL-versus-MQL verification (`src/schema_mig/verification/`), controlled benchmarking (`src/schema_mig/benchmark/`), adaptive break-even re-decision (`src/schema_mig/adaptive/`), and corresponding tests and documentation.

*(Authorship integrity rule: Never backdate commits or commit changes under another contributor's Git identity.)*

## Planned Collaboration Workflow

1. Repository owner (`Surya-kolluru`) imports and verifies the sanitized baseline onto `main`.
2. Each collaborator clones the repository and configures their own local Git identity (`git config user.name`, `git config user.email`).
3. Hiroshini creates feature branch `hiroshini/workload-optimization` from `main`.
4. Suryesh creates feature branch `suryesh/migration-verification` from `main`.
5. Contributors make scoped, independently tested edits and commit under their own identities.
6. Contributors push their respective feature branches to `origin`.
7. Each contributor opens a GitHub Pull Request into `main`.
8. The peer contributor reviews code quality, security hygiene (zero secrets), and test outputs.
9. Approved Pull Requests merge into `main`.
10. Record the final `main` commit SHA in course submission documentation.

## Pre-PR Verification Checklist

Before opening any Pull Request, verify locally:

```powershell
# 1. Code style and lint check
.\.venv\Scripts\ruff.exe check src scripts tests queries

# 2. Fast offline unit tests (no live DB required)
.\.venv\Scripts\pytest.exe tests/unit -q

# 3. Verify no secrets, credentials, .env files, or runtime/ data are staged
git status
```

## Security & Scope Constraints

- Never commit `.env`, `runtime/secrets/`, `.venv/`, `data/`, `.parquet` dumps, or database passwords.
- Never replace MySQL 8 SQL vs. hand-written MQL evaluation queries with auto-generated MQL.
- Preserve strict distinction between `OBSERVED`, `SYNTHETIC`, and `ASSUMPTION`/`PROJECTED` claims in documentation.
