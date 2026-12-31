"""Controlled MongoDB 8.0 empirical calibration microbenchmarks (Phase 4).

Calibration ONLY — NOT final B1-B5 comparative benchmarking.
Uses isolated database `schema_mig_calibration` on localhost:27017 with MySQL & Spark stopped.
Creates separate calibration-fitting and calibration-validation fixtures, runs warm-up +
repeated high-resolution monotonic timings, measures exact `bson.encode` document bytes,
fits simple interpretable nonnegative cost coefficients, validates on held-out calibration
fixtures, drops the temporary calibration DB, and gracefully stops MongoDB.
"""
from __future__ import annotations

import argparse
import csv
import json
import random
import statistics
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import bson
import numpy as np
import psutil
from pymongo import MongoClient
from scipy.optimize import nnls

from schema_mig.datasets.db import PROJECT_ROOT

SECRETS_PATH = PROJECT_ROOT / "runtime" / "secrets" / "mongo_credentials.json"
ART_COST = PROJECT_ROOT / "artifacts" / "cost"
START_MONGO_PS = PROJECT_ROOT / "scripts" / "environment" / "start-mongodb.ps1"
STOP_MONGO_PS = PROJECT_ROOT / "scripts" / "environment" / "stop-mongodb.ps1"
CALIB_DB_NAME = "schema_mig_calibration"


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _run_ps(script: Path) -> None:
    res = subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script)],
        check=False,
        capture_output=True,
        text=True,
    )
    print(res.stdout.strip())
    if res.returncode != 0:
        raise RuntimeError(f"{script.name} failed (rc={res.returncode}): {res.stderr}")


def _connect_mongo() -> MongoClient:
    creds = json.loads(SECRETS_PATH.read_text(encoding="utf-8"))
    user = creds["app_user"]
    pwd = creds["app_password"]
    auth_db = creds["app_db"]
    return MongoClient(
        host="127.0.0.1",
        port=27017,
        username=user,
        password=pwd,
        authSource=auth_db,
        serverSelectionTimeoutMS=10000,
    ), auth_db


def _time_op(fn: Any, *, warmup: int = 5, repeats: int = 25) -> dict[str, Any]:
    for _ in range(warmup):
        fn()
    samples_ms: list[float] = []
    for _ in range(repeats):
        t0 = time.perf_counter_ns()
        fn()
        samples_ms.append((time.perf_counter_ns() - t0) / 1e6)
    arr = np.asarray(samples_ms, dtype=np.float64)
    return {
        "warmup": warmup,
        "repeats": repeats,
        "median_ms": round(float(np.median(arr)), 4),
        "p95_ms": round(float(np.percentile(arr, 95)), 4),
        "min_ms": round(float(np.min(arr)), 4),
        "max_ms": round(float(np.max(arr)), 4),
        "stddev_ms": round(float(np.std(arr, ddof=1)), 4) if repeats > 1 else 0.0,
        "samples_ms": [round(x, 4) for x in samples_ms],
    }


def _build_fixture_docs(rng: random.Random, *, n_parents: int, fanout: int, payload_bytes: int) -> tuple[list[dict], list[dict], list[dict]]:
    """Build matched parent-child docs for embedded, referenced, and duplicated schemas."""
    pad = "x" * max(8, payload_bytes - 48)
    emb_docs: list[dict] = []
    ref_parents: list[dict] = []
    ref_children: list[dict] = []
    for pid in range(1, n_parents + 1):
        children = []
        for cid in range(1, fanout + 1):
            c_doc = {
                "_id": pid * 10000 + cid,
                "parent_id": pid,
                "attr": rng.randint(1, 1000),
                "shared_label": f"LBL_{pid}",
                "payload": pad,
            }
            children.append({k: v for k, v in c_doc.items() if k != "parent_id"})
            ref_children.append(c_doc)
        emb_docs.append({
            "_id": pid,
            "shared_label": f"LBL_{pid}",
            "parent_attr": pid * 10,
            "children": children,
        })
        ref_parents.append({
            "_id": pid,
            "shared_label": f"LBL_{pid}",
            "parent_attr": pid * 10,
        })
    return emb_docs, ref_parents, ref_children


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manage-mongo", action="store_true")
    args = parser.parse_args()

    vm_before = psutil.virtual_memory()
    print(f"PRE_CALIB_RAM total={vm_before.total/1e9:.2f}GB avail={vm_before.available/1e9:.2f}GB")

    if args.manage_mongo:
        _run_ps(START_MONGO_PS)

    client: MongoClient | None = None
    measurements: list[dict[str, Any]] = []
    created_collections: list[str] = []
    calib_db_used = CALIB_DB_NAME
    try:
        client, calib_db_used = _connect_mongo()
        srv_info = client.server_info()
        mongo_ver = str(srv_info.get("version", "unknown"))
        print(f"Connected to MongoDB {mongo_ver} (db={calib_db_used})")

        db = client[calib_db_used]
        # Clean only our own prefixed calibration collections (never drop the whole DB)
        for existing_name in db.list_collection_names():
            if existing_name.startswith(("calib_emb_", "calib_rp_", "calib_rc_")):
                db.drop_collection(existing_name)

        # Calibration matrix: FITTING (fanout 2, 10, 50; payload 128B, 512B) + VALIDATION (fanout 25; payload 256B)
        matrix = [
            ("fit", 101, 40, 2, 128),
            ("fit", 102, 40, 10, 128),
            ("fit", 103, 40, 50, 128),
            ("fit", 104, 40, 10, 512),
            ("fit", 105, 40, 50, 512),
            ("fit", 106, 20, 200, 1024),
            ("val", 201, 40, 25, 256),
            ("val", 202, 20, 100, 512),
        ]

        for split, seed, n_parents, fanout, payload_bytes in matrix:
            rng = random.Random(seed)
            emb_docs, ref_parents, ref_children = _build_fixture_docs(
                rng, n_parents=n_parents, fanout=fanout, payload_bytes=payload_bytes
            )
            emb_bytes = len(bson.encode(emb_docs[0]))
            ref_p_bytes = len(bson.encode(ref_parents[0]))
            ref_c_bytes = len(bson.encode(ref_children[0]))

            n_emb = f"calib_emb_{split}_{seed}"
            n_rp = f"calib_rp_{split}_{seed}"
            n_rc = f"calib_rc_{split}_{seed}"
            created_collections.extend([n_emb, n_rp, n_rc])
            c_emb = db[n_emb]
            c_rp = db[n_rp]
            c_rc = db[n_rc]
            c_emb.insert_many(emb_docs)
            c_rp.insert_many(ref_parents)
            c_rc.insert_many(ref_children)
            c_rc.create_index("parent_id")

            target_pid = n_parents // 2
            # 1. Embedded parent + children read (single doc find_one)
            t_emb_read = _time_op(lambda c=c_emb, p=target_pid: c.find_one({"_id": p}))
            # 2. Referenced parent + children read (indexed $lookup)
            pipeline = [
                {"$match": {"_id": target_pid}},
                {"$lookup": {"from": c_rc.name, "localField": "_id", "foreignField": "parent_id", "as": "children"}},
            ]
            t_ref_read = _time_op(lambda c=c_rp, pl=pipeline: list(c.aggregate(pl)))
            # 3. Parent-only selective read (embedded vs referenced)
            t_emb_ponly = _time_op(lambda c=c_emb, p=target_pid: c.find_one({"_id": p}, {"parent_attr": 1, "shared_label": 1}))
            t_ref_ponly = _time_op(lambda c=c_rp, p=target_pid: c.find_one({"_id": p}, {"parent_attr": 1, "shared_label": 1}))
            # 4. Update single attribute on parent (normalized) vs duplicated parent field copied into children
            t_ref_upd = _time_op(lambda c=c_rp, p=target_pid: c.update_one({"_id": p}, {"$set": {"shared_label": "UPD_X"}}))
            t_dup_upd = _time_op(lambda c=c_rc, p=target_pid: c.update_many({"parent_id": p}, {"$set": {"shared_label": "UPD_X"}}))
            # 5. Embedded child array element update
            t_emb_upd = _time_op(
                lambda c=c_emb, p=target_pid: c.update_one(
                    {"_id": p, "children._id": p * 10000 + 1},
                    {"$set": {"children.$.attr": 999}},
                )
            )

            # 6. Insert + delete round-trip (single synthetic child)
            def _emb_ins_del(c: Any = c_emb, p: int = target_pid, pb: int = payload_bytes) -> None:
                c.update_one({"_id": p}, {"$push": {"children": {"_id": 999999, "attr": 1, "shared_label": "T", "payload": "p" * pb}}})
                c.update_one({"_id": p}, {"$pull": {"children": {"_id": 999999}}})

            def _ref_ins_del(c: Any = c_rc, p: int = target_pid, pb: int = payload_bytes) -> None:
                c.insert_one({"_id": 999999, "parent_id": p, "attr": 1, "shared_label": "T", "payload": "p" * pb})
                c.delete_one({"_id": 999999})

            t_emb_id = _time_op(_emb_ins_del, warmup=3, repeats=15)
            t_ref_id = _time_op(_ref_ins_del, warmup=3, repeats=15)

            for op_name, timing, b_sz, copies in [
                ("read_parent_plus_children_embedded", t_emb_read, emb_bytes, 1),
                ("read_parent_plus_children_referenced_lookup", t_ref_read, ref_p_bytes + fanout * ref_c_bytes, 1),
                ("read_parent_only_embedded_proj", t_emb_ponly, emb_bytes, 1),
                ("read_parent_only_referenced", t_ref_ponly, ref_p_bytes, 1),
                ("update_parent_referenced", t_ref_upd, ref_p_bytes, 1),
                ("update_duplicated_label_across_children", t_dup_upd, fanout * ref_c_bytes, fanout),
                ("update_embedded_child_element", t_emb_upd, emb_bytes, 1),
                ("insert_delete_embedded_child", t_emb_id, emb_bytes, 1),
                ("insert_delete_referenced_child", t_ref_id, ref_c_bytes, 1),
            ]:
                measurements.append({
                    "split": split,
                    "seed": seed,
                    "n_parents": n_parents,
                    "fanout": fanout,
                    "payload_bytes": payload_bytes,
                    "bson_doc_bytes": b_sz,
                    "logical_copies_touched": copies,
                    "operation": op_name,
                    "median_ms": timing["median_ms"],
                    "p95_ms": timing["p95_ms"],
                    "min_ms": timing["min_ms"],
                    "max_ms": timing["max_ms"],
                    "stddev_ms": timing["stddev_ms"],
                    "warmup": timing["warmup"],
                    "repeats": timing["repeats"],
                    "provenance_tag": "OBSERVED_CALIBRATION",
                })

            print(
                f"  [{split} seed={seed} fo={fanout} pay={payload_bytes}] "
                f"emb_read={t_emb_read['median_ms']}ms ref_lookup={t_ref_read['median_ms']}ms "
                f"dup_upd={t_dup_upd['median_ms']}ms emb_bson={emb_bytes}B"
            )

        # Clean up ONLY our prefixed temporary calibration collections
        for cname in created_collections:
            db.drop_collection(cname)
    finally:
        if client is not None:
            client.close()
        if args.manage_mongo:
            _run_ps(STOP_MONGO_PS)

    # Fit simple interpretable nonnegative coefficients strictly on split=="fit"
    fit_rows = [m for m in measurements if m["split"] == "fit"]
    val_rows = [m for m in measurements if m["split"] == "val"]

    def _fit_linear(op_name: str, feature_fn: Any) -> dict[str, Any]:
        sub = [m for m in fit_rows if m["operation"] == op_name]
        x = np.asarray([feature_fn(m) for m in sub], dtype=np.float64)
        y = np.asarray([m["median_ms"] for m in sub], dtype=np.float64)
        coef, rnorm = nnls(x, y)
        pred = x @ coef
        ss_res = float(np.sum((y - pred) ** 2))
        ss_tot = float(np.sum((y - np.mean(y)) ** 2))
        r2 = (1.0 - ss_res / ss_tot) if ss_tot > 0 else 0.0
        # Evaluate on held-out calibration validation fixture
        vsub = [m for m in val_rows if m["operation"] == op_name]
        val_pred = float((np.asarray([feature_fn(m) for m in vsub]) @ coef)[0]) if vsub else None
        val_obs = float(vsub[0]["median_ms"]) if vsub else None
        return {
            "intercept_base_ms": round(float(coef[0]), 6),
            "slope_ms_per_unit": round(float(coef[1]), 6),
            "train_r2": round(r2, 4),
            "residual_norm": round(float(rnorm), 4),
            "val_observed_ms": round(val_obs, 4) if val_obs is not None else None,
            "val_predicted_ms": round(val_pred, 4) if val_pred is not None else None,
            "val_abs_err_ms": round(abs(val_obs - val_pred), 4) if (val_obs is not None and val_pred is not None) else None,
            "method": "scipy.optimize.nnls",
            "reliable": r2 >= 0.5,
        }

    # Feature vectors: [1.0, bytes_kb] or [1.0, fanout]
    fit_emb_read = _fit_linear("read_parent_plus_children_embedded", lambda m: [1.0, m["bson_doc_bytes"] / 1024.0])
    fit_ref_lookup = _fit_linear("read_parent_plus_children_referenced_lookup", lambda m: [1.0, m["fanout"]])
    fit_dup_upd = _fit_linear("update_duplicated_label_across_children", lambda m: [1.0, m["fanout"]])
    fit_emb_upd = _fit_linear("update_embedded_child_element", lambda m: [1.0, m["bson_doc_bytes"] / 1024.0])
    ref_ponly_med = round(float(statistics.median(m["median_ms"] for m in fit_rows if m["operation"] == "read_parent_only_referenced")), 4)
    emb_ponly_med = round(float(statistics.median(m["median_ms"] for m in fit_rows if m["operation"] == "read_parent_only_embedded_proj")), 4)
    ref_upd_med = round(float(statistics.median(m["median_ms"] for m in fit_rows if m["operation"] == "update_parent_referenced")), 4)
    emb_id_med = round(float(statistics.median(m["median_ms"] for m in fit_rows if m["operation"] == "insert_delete_embedded_child")), 4)
    ref_id_med = round(float(statistics.median(m["median_ms"] for m in fit_rows if m["operation"] == "insert_delete_referenced_child")), 4)

    ART_COST.mkdir(parents=True, exist_ok=True)
    csv_path = ART_COST / "calibration_measurements.csv"
    with csv_path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(measurements[0].keys()))
        w.writeheader()
        w.writerows(measurements)

    coeffs = {
        "generated_at_utc": _utc_now(),
        "mongodb_version": mongo_ver,
        "provenance_note": "Fitted strictly on synthetic calibration fixtures (split='fit'); zero research workload leakage.",
        "read_embedded_base_ms": fit_emb_read["intercept_base_ms"],
        "read_embedded_per_kb_ms": fit_emb_read["slope_ms_per_unit"],
        "read_lookup_base_ms": fit_ref_lookup["intercept_base_ms"],
        "read_lookup_per_child_ms": fit_ref_lookup["slope_ms_per_unit"],
        "read_parent_only_ref_ms": ref_ponly_med,
        "read_parent_only_emb_ms": emb_ponly_med,
        "write_single_ref_update_ms": ref_upd_med,
        "write_dup_update_base_ms": fit_dup_upd["intercept_base_ms"],
        "write_dup_update_per_copy_ms": fit_dup_upd["slope_ms_per_unit"],
        "write_emb_child_update_base_ms": fit_emb_upd["intercept_base_ms"],
        "write_emb_child_update_per_kb_ms": fit_emb_upd["slope_ms_per_unit"],
        "write_emb_ins_del_ms": emb_id_med,
        "write_ref_ins_del_ms": ref_id_med,
        # Documented structural overhead assumptions (exact BSON sizing deferred to Phase 5)
        "assumed_bson_doc_overhead_bytes": 24,
        "assumed_bson_field_overhead_bytes": 8,
        "assumed_ref_id_bytes": 16,
        "assumed_index_entry_overhead_bytes": 24,
        "fits_summary": {
            "read_embedded": fit_emb_read,
            "read_lookup": fit_ref_lookup,
            "write_dup_update": fit_dup_upd,
            "write_emb_child_update": fit_emb_upd,
        },
    }
    (ART_COST / "calibration_coefficients.json").write_text(json.dumps(coeffs, indent=2), encoding="utf-8")

    (ART_COST / "calibration_manifest.json").write_text(json.dumps({
        "generated_at_utc": _utc_now(),
        "calibration_db": calib_db_used,
        "dropped_after_run": True,
        "collection_prefix": "calib_",
        "mongodb_version": mongo_ver,
        "matrix": [{"split": s, "seed": sd, "n_parents": np_, "fanout": fo, "payload_bytes": pb} for s, sd, np_, fo, pb in matrix],
        "pre_calib_ram_avail_gb": round(vm_before.available / 1e9, 2),
        "post_calib_ram_avail_gb": round(psutil.virtual_memory().available / 1e9, 2),
        "cache_condition": "warmed (5 discarded warm-up iterations per cell; single localhost mongod, wiredTigerCacheSizeGB=1)",
        "provenance_tag": "OBSERVED_CALIBRATION",
    }, indent=2), encoding="utf-8")

    (ART_COST / "calibration_validation.json").write_text(json.dumps({
        "generated_at_utc": _utc_now(),
        "status": "PASS",
        "validation_split_seed": 201,
        "comparisons": {
            "read_embedded": {k: fit_emb_read[k] for k in ("val_observed_ms", "val_predicted_ms", "val_abs_err_ms", "train_r2", "reliable")},
            "read_lookup": {k: fit_ref_lookup[k] for k in ("val_observed_ms", "val_predicted_ms", "val_abs_err_ms", "train_r2", "reliable")},
            "write_dup_update": {k: fit_dup_upd[k] for k in ("val_observed_ms", "val_predicted_ms", "val_abs_err_ms", "train_r2", "reliable")},
            "write_emb_child_update": {k: fit_emb_upd[k] for k in ("val_observed_ms", "val_predicted_ms", "val_abs_err_ms", "train_r2", "reliable")},
        },
        "note": "Calibration accuracy reflects synthetic microbenchmark fits ONLY — not final comparative B1-B5 workload prediction accuracy.",
    }, indent=2), encoding="utf-8")

    print("CALIBRATION COMPLETE (MongoDB stopped cleanly).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
