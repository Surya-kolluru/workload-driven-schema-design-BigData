"""Phase 1 Task 1.7 sequential environment integration smoke test.

Demonstrates strictly environment connectivity & equivalence (NOT research pipeline):
  1) MySQL 8.4 fixture -> capture SQL general_log on D: -> stop MySQL
  2) Spark local[2] reads captured SQL log & aggregates statements -> stop Spark
  3) MongoDB 8.0 matching fixture -> hand-written MQL aggregation -> stop MongoDB
  4) Compare canonicalized SQL vs hand-written MQL outputs for exact equivalence
"""
from __future__ import annotations

import json
import os
import subprocess
from decimal import Decimal
from pathlib import Path
from urllib.parse import quote_plus

import pymysql
from bson.decimal128 import Decimal128
from pymongo import MongoClient

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts" / "environment"
MYSQL_SECRETS = ROOT / "runtime" / "secrets" / "mysql_credentials.json"
MONGO_SECRETS = ROOT / "runtime" / "secrets" / "mongo_credentials.json"
GEN_LOG = ROOT / "runtime" / "logs" / "integration_smoke_general.log"
RESULT_PATH = ROOT / "artifacts" / "environment" / "integration_smoke_result.json"

EQUIV_SQL = """
SELECT c.cust_id, c.name, COUNT(o.order_id) AS order_cnt, COALESCE(SUM(o.amount), 0.00) AS total_amt
FROM smoke_customers c
LEFT JOIN smoke_orders o ON c.cust_id = o.cust_id
GROUP BY c.cust_id, c.name
ORDER BY c.cust_id
"""


def run_ps(script_name: str) -> None:
    subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(SCRIPTS / script_name)],
        check=True,
    )


def main() -> int:
    results: dict = {"status": "FAIL", "steps": {}}

    # 1. MySQL 8.4: run fixture query & capture SQL log
    run_ps("start-mysql.ps1")
    try:
        mc = json.loads(MYSQL_SECRETS.read_text(encoding="utf-8"))
        rc = pymysql.connect(host="127.0.0.1", port=3306, user=mc["root_user"], password=mc["root_password"], autocommit=True)
        try:
            with rc.cursor() as cur:
                if GEN_LOG.exists():
                    GEN_LOG.unlink()
                cur.execute("SET GLOBAL general_log_file = %s", (str(GEN_LOG).replace("\\", "/"),))
                cur.execute("SET GLOBAL log_output = 'FILE'")
                cur.execute("SET GLOBAL general_log = 'ON'")
        finally:
            rc.close()

        conn = pymysql.connect(
            host="127.0.0.1",
            port=3306,
            user=mc["app_user"],
            password=mc["app_password"],
            database=mc["app_db"],
            autocommit=True,
        )
        try:
            with conn.cursor() as cur:
                cur.execute(EQUIV_SQL)
                sql_rows = [(int(r[0]), str(r[1]), int(r[2]), f"{Decimal(str(r[3])):.2f}") for r in cur.fetchall()]
        finally:
            conn.close()

        rc = pymysql.connect(host="127.0.0.1", port=3306, user=mc["root_user"], password=mc["root_password"], autocommit=True)
        try:
            with rc.cursor() as cur:
                cur.execute("SET GLOBAL general_log = 'OFF'")
        finally:
            rc.close()
        results["steps"]["mysql_fixture_and_log"] = {"sql_rows": sql_rows, "log_bytes": GEN_LOG.stat().st_size}
    finally:
        run_ps("stop-mysql.ps1")

    # 2. Spark reads captured MySQL general_log & counts SELECT lines
    jdk_dir = ROOT / "runtime" / "jdk17"
    venv_py = ROOT / ".venv" / "Scripts" / "python.exe"
    worker_cmd = ROOT / "scripts" / "environment" / "pyspark_worker_win.cmd"
    localfs_jar = ROOT / "runtime" / "hadoop_shim" / "localfs-noperm.jar"
    scratch = ROOT / "data" / "spark_scratch"
    os.environ["JAVA_HOME"] = str(jdk_dir)
    os.environ["PYSPARK_PYTHON"] = str(worker_cmd)
    os.environ["PYSPARK_DRIVER_PYTHON"] = str(venv_py)
    os.environ["SPARK_LOCAL_DIRS"] = str(scratch)
    os.environ["SPARK_LOCAL_IP"] = "127.0.0.1"
    from pyspark.sql import SparkSession, functions as F

    spark = (
        SparkSession.builder.master("local[2]")
        .appName("env-integration-log-check")
        .config("spark.driver.memory", "1536m")
        .config("spark.sql.shuffle.partitions", "2")
        .config("spark.local.dir", str(scratch))
        .config("spark.ui.enabled", "false")
        .config("spark.driver.bindAddress", "127.0.0.1")
        .config("spark.driver.host", "127.0.0.1")
        .config("spark.driver.extraClassPath", str(localfs_jar))
        .config("spark.hadoop.fs.file.impl", "localfs.NoPermRawLocalFileSystem")
        .config("spark.hadoop.fs.file.impl.disable.cache", "true")
        .getOrCreate()
    )
    try:
        df = spark.read.text(str(GEN_LOG))
        total_lines = df.count()
        select_lines = df.filter(F.col("value").contains("smoke_customers")).count()
        assert total_lines > 0 and select_lines >= 1, f"Expected captured SQL in log, got {select_lines}/{total_lines}"
        results["steps"]["spark_log_read"] = {"total_log_lines": total_lines, "matching_sql_lines": select_lines}
    finally:
        spark.stop()

    # 3. MongoDB 8.0: run hand-written MQL aggregation pipeline
    run_ps("start-mongodb.ps1")
    try:
        mgc = json.loads(MONGO_SECRETS.read_text(encoding="utf-8"))
        uri = (
            f"mongodb://{quote_plus(mgc['app_user'])}:{quote_plus(mgc['app_password'])}"
            f"@127.0.0.1:27017/{mgc['app_db']}?authSource={mgc['app_db']}"
        )
        client = MongoClient(uri, serverSelectionTimeoutMS=5000)
        try:
            db = client[mgc["app_db"]]
            # Hand-written MQL matching EQUIV_SQL
            pipeline = [
                {"$lookup": {"from": "smoke_orders", "localField": "_id", "foreignField": "cust_id", "as": "orders"}},
                {
                    "$project": {
                        "_id": 1,
                        "name": 1,
                        "order_cnt": {"$size": "$orders"},
                        "total_amt": {"$ifNull": [{"$sum": "$orders.amount"}, Decimal128("0.00")]},
                    }
                },
                {"$sort": {"_id": 1}},
            ]
            mql_rows = [
                (
                    int(d["_id"]),
                    str(d["name"]),
                    int(d["order_cnt"]),
                    f"{Decimal(str(d['total_amt'].to_decimal() if isinstance(d['total_amt'], Decimal128) else d['total_amt'])):.2f}",
                )
                for d in db["smoke_customers"].aggregate(pipeline)
            ]
            results["steps"]["mongodb_mql_fixture"] = {"mql_rows": mql_rows}
        finally:
            client.close()
    finally:
        run_ps("stop-mongodb.ps1")

    # 4. Differential equivalence comparison
    assert sql_rows == mql_rows, f"SQL != MQL: {sql_rows} vs {mql_rows}"
    results["steps"]["equivalence_check"] = {"match": True, "row_count": len(sql_rows), "equivalence_pct": 100.0}
    results["status"] = "PASS"
    RESULT_PATH.parent.mkdir(parents=True, exist_ok=True)
    RESULT_PATH.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(json.dumps(results, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
