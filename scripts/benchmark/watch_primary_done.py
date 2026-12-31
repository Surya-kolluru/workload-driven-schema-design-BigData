"""Wait quietly until mongo_trials.jsonl reaches 120 valid primary trials, then exit cleanly to wake the coordinator."""
from __future__ import annotations

import json
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CP = ROOT / "runtime" / "tmp" / "benchmark_checkpoints" / "mongo_trials.jsonl"
TARGET = 120


def count_primary() -> tuple[int, int, str]:
    if not CP.exists():
        return 0, 0, ""
    prim = 0
    tot = 0
    last = ""
    for ln in CP.read_text(encoding="utf-8").splitlines():
        if not ln.strip():
            continue
        obj = json.loads(ln)
        if obj.get("valid_trial"):
            tot += 1
            if obj.get("experiment_group") == "primary_heldout":
                prim += 1
            last = obj.get("trial_id", "")
    return prim, tot, last


def main() -> int:
    last_reported = -1
    while True:
        prim, tot, last = count_primary()
        if prim != last_reported and (prim % 5 == 0 or prim >= TARGET):
            print(f"WATCH_PROGRESS: primary={prim}/{TARGET} total={tot} last={last}", flush=True)
            last_reported = prim
        if prim >= TARGET or tot >= TARGET:
            # Give task-2516 5 seconds to flush its Parquet file cleanly before waking coordinator
            time.sleep(5)
            prim2, tot2, last2 = count_primary()
            print(f"PRIMARY_120_REACHED: primary={prim2}/{TARGET} total={tot2} last={last2}", flush=True)
            return 0
        time.sleep(30)


if __name__ == "__main__":
    raise SystemExit(main())
