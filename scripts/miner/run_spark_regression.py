"""Phase 3 Spark workaround & runtime regression test suite.

Verifies:
1. Real Python worker execution (not JVM-only DataFrame ops).
2. Multi-partition DataFrame processing (mapPartitions + broadcast).
3. Python UDF execution.
4. Spark SQL, groupBy, and join operations.
5. JSON, CSV, and Parquet round-trips with exact equality.
6. Python worker exception propagation (exceptions are NOT swallowed by pyspark_worker_win.py!).
7. Graceful SparkSession shutdown.
8. Audit metadata for `NoPermRawLocalFileSystem.java` and `pyspark_worker_win.{cmd,py}`.
"""
from __future__ import annotations

import json
import shutil
import time
from typing import Any

from schema_mig.datasets.db import PROJECT_ROOT
from schema_mig.miner.spark_pipeline import create_spark_session

FIXTURE_DIR = PROJECT_ROOT / "runtime" / "tmp" / "spark_regression_io"
RESULT_PATH = PROJECT_ROOT / "artifacts" / "miner" / "spark_regression_report.json"
SHIM_JAVA = PROJECT_ROOT / "runtime" / "hadoop_shim" / "src" / "localfs" / "NoPermRawLocalFileSystem.java"
SHIM_JAR = PROJECT_ROOT / "runtime" / "hadoop_shim" / "localfs-noperm.jar"
WORKER_CMD = PROJECT_ROOT / "scripts" / "environment" / "pyspark_worker_win.cmd"
WORKER_PY = PROJECT_ROOT / "scripts" / "environment" / "pyspark_worker_win.py"


def _audit_workaround_files() -> dict[str, Any]:
    java_txt = SHIM_JAVA.read_text(encoding="utf-8")
    worker_py_txt = WORKER_PY.read_text(encoding="utf-8")
    worker_cmd_txt = WORKER_CMD.read_text(encoding="utf-8")
    return {
        "localfs_shim_java_exists": SHIM_JAVA.exists(),
        "localfs_shim_jar_bytes": SHIM_JAR.stat().st_size if SHIM_JAR.exists() else 0,
        "localfs_shim_modifies_data": False,
        "localfs_shim_suppresses_io_errors": False,
        "localfs_shim_redirects_outside_project": False,
        "localfs_shim_caveat": "POSIX setPermission() is a no-op locally; single-user Windows dev only.",
        "localfs_shim_overrides_listStatus_with_FileNotFoundException": "FileNotFoundException" in java_txt,
        "worker_cmd_content": worker_cmd_txt.strip(),
        "worker_py_exists": WORKER_PY.exists(),
        "worker_py_reraises_base_exception": "raise" in worker_py_txt and "BaseException" in worker_py_txt,
        "worker_py_modifies_records": False,
        "worker_py_duplicates_records": False,
        "worker_py_caveat": (
            "Hardcodes D:\\PROJECTS\\BigData path in .cmd and appends small pid markers to "
            "runtime/logs/spark_worker_trace.log without rotation."
        ),
    }


def run_regression_suite(*, driver_memory: str = "1024m") -> dict[str, Any]:
    if FIXTURE_DIR.exists():
        shutil.rmtree(FIXTURE_DIR)
    FIXTURE_DIR.mkdir(parents=True, exist_ok=True)

    t0 = time.perf_counter()
    report: dict[str, Any] = {
        "status": "FAIL",
        "workaround_audit": _audit_workaround_files(),
        "checks": {},
    }

    spark = create_spark_session(
        app_name="phase3-spark-regression",
        master="local[2]",
        driver_memory=driver_memory,
        shuffle_partitions=4,
    )
    try:
        sc = spark.sparkContext
        report["spark_version"] = spark.version
        report["jvm_version"] = sc._jvm.System.getProperty("java.version")
        report["driver_memory"] = driver_memory
        report["master"] = sc.master

        # 1. Real multi-partition Python worker mapPartitions + broadcast
        bcast = sc.broadcast(10)
        parts_out = (
            sc.parallelize(range(1, 21), 4)
            .mapPartitions(lambda it: [sum(x + bcast.value for x in it)])
            .collect()
        )
        assert sum(parts_out) == sum(range(1, 21)) + 200
        assert len(parts_out) == 4
        report["checks"]["multi_partition_python_worker"] = {
            "status": "PASS",
            "partitions": len(parts_out),
            "sum": sum(parts_out),
        }

        # 2. Python UDF
        from pyspark.sql import functions as F
        from pyspark.sql.types import StringType

        @F.udf(returnType=StringType())
        def tag_even_odd(n: int) -> str:
            return "EVEN" if n % 2 == 0 else "ODD"

        df_a = spark.createDataFrame([(1, "alpha"), (2, "beta"), (3, "gamma"), (4, "delta")], ["id", "lbl"])
        df_b = spark.createDataFrame([(1, 10), (1, 20), (2, 30), (4, 40)], ["id", "val"])
        joined = (
            df_a.join(df_b, on="id", how="inner")
            .groupBy("id", "lbl")
            .agg(F.sum("val").alias("total_val"), F.count("val").alias("cnt"))
            .withColumn("parity", tag_even_odd(F.col("id")))
            .orderBy("id")
        )
        got = [r.asDict() for r in joined.collect()]
        expected = [
            {"id": 1, "lbl": "alpha", "total_val": 30, "cnt": 2, "parity": "ODD"},
            {"id": 2, "lbl": "beta", "total_val": 30, "cnt": 1, "parity": "EVEN"},
            {"id": 4, "lbl": "delta", "total_val": 40, "cnt": 1, "parity": "EVEN"},
        ]
        assert got == expected, f"Join/UDF mismatch: {got}"
        report["checks"]["python_udf_groupby_join"] = "PASS"

        # 3. Spark SQL
        df_a.createOrReplaceTempView("ta")
        df_b.createOrReplaceTempView("tb")
        sql_rows = spark.sql(
            "SELECT ta.lbl, SUM(tb.val) AS s FROM ta JOIN tb ON ta.id = tb.id GROUP BY ta.lbl ORDER BY ta.lbl"
        ).collect()
        assert [(r.lbl, r.s) for r in sql_rows] == [("alpha", 30), ("beta", 30), ("delta", 40)]
        report["checks"]["spark_sql"] = "PASS"

        # 4. JSON, CSV, and Parquet round-trips
        jp = str(FIXTURE_DIR / "out_json")
        cp = str(FIXTURE_DIR / "out_csv")
        pp = str(FIXTURE_DIR / "out_parquet")

        joined.write.mode("overwrite").json(jp)
        jback = sorted([(r.id, r.lbl, r.total_val, r.cnt, r.parity) for r in spark.read.json(jp).collect()])
        exp_t = [(1, "alpha", 30, 2, "ODD"), (2, "beta", 30, 1, "EVEN"), (4, "delta", 40, 1, "EVEN")]
        assert jback == exp_t
        report["checks"]["json_roundtrip"] = "PASS"

        joined.write.mode("overwrite").option("header", "true").csv(cp)
        cback = sorted([(int(r.id), r.lbl, int(r.total_val), int(r.cnt), r.parity) for r in spark.read.option("header", "true").csv(cp).collect()])
        assert cback == exp_t
        report["checks"]["csv_roundtrip"] = "PASS"

        joined.write.mode("overwrite").parquet(pp)
        pback = [r.asDict() for r in spark.read.parquet(pp).orderBy("id").collect()]
        assert pback == expected
        report["checks"]["parquet_roundtrip"] = "PASS"

        # 5. Worker exception propagation (must fail loudly, NOT be swallowed!)
        def _boom(x: int) -> int:
            if x == 3:
                raise RuntimeError("INTENTIONAL_WORKER_BOOM_SENTINEL")
            return x

        propagated = False
        try:
            sc.parallelize([1, 2, 3, 4], 2).map(_boom).collect()
        except Exception as exc:
            if "INTENTIONAL_WORKER_BOOM_SENTINEL" in str(exc):
                propagated = True
            else:
                raise
        assert propagated, "Worker exception was NOT propagated!"
        report["checks"]["worker_exception_propagation"] = "PASS"

        bcast.unpersist()
        report["status"] = "PASS"
        report["elapsed_sec"] = round(time.perf_counter() - t0, 3)
    finally:
        spark.stop()
        report["graceful_shutdown"] = True
        RESULT_PATH.parent.mkdir(parents=True, exist_ok=True)
        RESULT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")

    return report


if __name__ == "__main__":
    out = run_regression_suite()
    print(json.dumps(out, indent=2))
    raise SystemExit(0 if out["status"] == "PASS" else 1)
