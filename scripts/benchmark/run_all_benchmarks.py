"""Sequential Phase 8 orchestrator (preflight -> ablations -> storage -> latency -> migration -> stats -> plots)."""
from __future__ import annotations

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PY = str(ROOT / ".venv" / "Scripts" / "python.exe")


def _run(rel_script: str, *extra: str) -> None:
    cmd = [PY, str(ROOT / rel_script), *extra]
    print("RUNNING:", " ".join(cmd))
    r = subprocess.run(cmd, check=False)
    if r.returncode != 0:
        raise RuntimeError(f"Step failed: {rel_script} (exit {r.returncode})")


def main() -> int:
    _run("scripts/benchmark/run_preflight.py")
    _run("scripts/benchmark/run_ablation_studies.py")
    _run("scripts/benchmark/run_storage_benchmarks.py")
    _run("scripts/benchmark/run_latency_benchmarks.py", "--stage", "mysql", "--resume")
    _run("scripts/benchmark/run_latency_benchmarks.py", "--stage", "mongo", "--resume")
    _run("scripts/benchmark/run_migration_benchmarks.py", "--resume")
    _run("scripts/benchmark/analyze_results.py")
    _run("scripts/benchmark/generate_plots.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
