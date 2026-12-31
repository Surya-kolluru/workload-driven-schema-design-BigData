"""Phase 1 Task 1.4 Spark smoke test (isolated Python 3.12.11 + portable JDK 17)."""
from __future__ import annotations

import json
import os
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRATCH = ROOT / "data" / "spark_scratch"
FIXTURE_DIR = ROOT / "runtime" / "tmp" / "spark_smoke_io"
RESULT_PATH = ROOT / "artifacts" / "environment" / "spark_smoke_result.json"


def ensure_env() -> None:
    jdk_dir = ROOT / "runtime" / "jdk17"
    venv_py = ROOT / ".venv" / "Scripts" / "python.exe"
    worker_cmd = ROOT / "scripts" / "environment" / "pyspark_worker_win.cmd"
    os.environ["JAVA_HOME"] = str(jdk_dir)
    os.environ["PYSPARK_PYTHON"] = str(worker_cmd)
    os.environ["PYSPARK_DRIVER_PYTHON"] = str(venv_py)
    os.environ["SPARK_LOCAL_DIRS"] = str(SCRATCH)
    os.environ["SPARK_LOCAL_IP"] = "127.0.0.1"
    os.environ["TMP"] = str(ROOT / "runtime" / "tmp")
    os.environ["TEMP"] = str(ROOT / "runtime" / "tmp")
    os.environ["PATH"] = f"{jdk_dir / 'bin'};{venv_py.parent};{os.environ.get('PATH', '')}"
    SCRATCH.mkdir(parents=True, exist_ok=True)
    if FIXTURE_DIR.exists():
        shutil.rmtree(FIXTURE_DIR)
    FIXTURE_DIR.mkdir(parents=True, exist_ok=True)


def main() -> int:
    ensure_env()
    t0 = time.perf_counter()
    from pyspark.sql import SparkSession, functions as F
    from pyspark.sql.types import IntegerType

    localfs_jar = ROOT / "runtime" / "hadoop_shim" / "localfs-noperm.jar"
    spark = (
        SparkSession.builder.master("local[2]")
        .appName("env-smoke-test")
        .config("spark.driver.memory", "1536m")
        .config("spark.sql.shuffle.partitions", "4")
        .config("spark.local.dir", str(SCRATCH))
        .config("spark.ui.enabled", "false")
        .config("spark.driver.bindAddress", "127.0.0.1")
        .config("spark.driver.host", "127.0.0.1")
        .config("spark.python.worker.reuse", "true")
        .config("spark.driver.extraClassPath", str(localfs_jar))
        .config("spark.hadoop.fs.file.impl", "localfs.NoPermRawLocalFileSystem")
        .config("spark.hadoop.fs.file.impl.disable.cache", "true")
        .getOrCreate()
    )
    results: dict = {"status": "FAIL", "checks": {}}
    try:
        sc = spark.sparkContext
        spark_ver = spark.version
        jvm_ver = sc._jvm.System.getProperty("java.version")
        results["spark_version"] = spark_ver
        results["jvm_version"] = jvm_ver
        results["python_version"] = sys.version.split()[0]
        assert spark_ver == "3.5.8", f"Expected Spark 3.5.8, got {spark_ver}"
        assert jvm_ver.startswith("17."), f"Expected JVM 17.x, got {jvm_ver}"
        results["checks"]["init_and_versions"] = "PASS"

        # 1. Python worker execution via RDD map + Python UDF
        rdd_sum = sc.parallelize([1, 2, 3, 4, 5], 2).map(lambda x: x * x).sum()
        assert rdd_sum == 55, f"RDD map sum expected 55, got {rdd_sum}"

        @F.udf(returnType=IntegerType())
        def add_ten(val: int) -> int:
            return val + 10

        results["checks"]["python_worker_rdd_sum"] = rdd_sum

        # 2. DataFrame creation, filter, agg, groupBy, join, SQL
        customers = spark.createDataFrame(
            [(1, "Alice", "North"), (2, "Bob", "South"), (3, "Carol", "North")],
            ["cust_id", "name", "region"],
        )
        orders = spark.createDataFrame(
            [
                (101, 1, 250),
                (102, 1, 150),
                (103, 2, 400),
                (104, 3, 50),
                (105, 3, 75),
            ],
            ["order_id", "cust_id", "amount"],
        )
        filtered = orders.filter(F.col("amount") >= 100)
        assert filtered.count() == 3

        grouped = (
            customers.join(orders, on="cust_id", how="inner")
            .groupBy("cust_id", "name")
            .agg(
                F.count("order_id").alias("order_cnt"),
                F.sum("amount").alias("total_amt"),
            )
            .withColumn("total_plus_10", add_ten(F.col("total_amt")))
            .orderBy("cust_id")
        )
        rows = [r.asDict() for r in grouped.collect()]
        expected = [
            {"cust_id": 1, "name": "Alice", "order_cnt": 2, "total_amt": 400, "total_plus_10": 410},
            {"cust_id": 2, "name": "Bob", "order_cnt": 1, "total_amt": 400, "total_plus_10": 410},
            {"cust_id": 3, "name": "Carol", "order_cnt": 2, "total_amt": 125, "total_plus_10": 135},
        ]
        assert rows == expected, f"Group/join/UDF mismatch: {rows}"
        results["checks"]["df_filter_groupby_join_udf"] = "PASS"

        # 3. Spark SQL
        customers.createOrReplaceTempView("customers")
        orders.createOrReplaceTempView("orders")
        sql_res = (
            spark.sql(
                "SELECT c.region, SUM(o.amount) AS region_total "
                "FROM customers c JOIN orders o ON c.cust_id = o.cust_id "
                "GROUP BY c.region ORDER BY c.region"
            ).collect()
        )
        sql_expected = [("North", 525), ("South", 400)]
        assert [(r.region, r.region_total) for r in sql_res] == sql_expected
        results["checks"]["spark_sql"] = "PASS"

        # 4. JSON & CSV write/read round-trip
        json_path = str(FIXTURE_DIR / "out_json")
        csv_path = str(FIXTURE_DIR / "out_csv")
        grouped.write.mode("overwrite").json(json_path)
        json_back = [
            (r["cust_id"], r["name"], r["order_cnt"], r["total_amt"], r["total_plus_10"])
            for r in spark.read.json(json_path).orderBy("cust_id").collect()
        ]
        exp_tuples = [(1, "Alice", 2, 400, 410), (2, "Bob", 1, 400, 410), (3, "Carol", 2, 125, 135)]
        assert json_back == exp_tuples, f"JSON round-trip mismatch: {json_back}"
        results["checks"]["json_roundtrip"] = "PASS"

        grouped.write.mode("overwrite").option("header", "true").csv(csv_path)
        csv_back = [
            (int(r["cust_id"]), r["name"], int(r["order_cnt"]), int(r["total_amt"]), int(r["total_plus_10"]))
            for r in spark.read.option("header", "true").csv(csv_path).orderBy("cust_id").collect()
        ]
        assert csv_back == exp_tuples, f"CSV round-trip mismatch: {csv_back}"
        results["checks"]["csv_roundtrip"] = "PASS"

        # 5. Mandatory Parquet write/read round-trip
        pq_path = str(FIXTURE_DIR / "out_parquet")
        grouped.write.mode("overwrite").parquet(pq_path)
        pq_back = [r.asDict() for r in spark.read.parquet(pq_path).orderBy("cust_id").collect()]
        assert pq_back == expected, f"Parquet round-trip mismatch: {pq_back}"
        results["checks"]["parquet_roundtrip"] = "PASS"

        results["status"] = "PASS"
        results["elapsed_sec"] = round(time.perf_counter() - t0, 2)
    except Exception as exc:
        results["error"] = f"{type(exc).__name__}: {exc}"
        raise
    finally:
        spark.stop()
        results["graceful_shutdown"] = True
        RESULT_PATH.parent.mkdir(parents=True, exist_ok=True)
        RESULT_PATH.write_text(json.dumps(results, indent=2), encoding="utf-8")

    print(json.dumps(results, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
