"""Substantive Apache Spark (PySpark local[2]) SQL log mining pipeline.

Runs SQL AST parsing, canonicalization, structural template fingerprinting, and
catalog-grounded relationship mapping INSIDE real Spark Python workers via
`mapPartitions` (not just driver-side loops!). Performs Spark DataFrame/SQL
aggregations for template frequencies, read/write mixes, table access counts,
and join co-access edges, persisting deterministic sorted Parquet/CSV/JSON outputs.

Compatibility notes (Windows CPython 3.12 + PySpark 3.5.8):
- Uses `pyspark_worker_win.cmd` launcher and pure-Java `localfs-noperm.jar`.
- Never calls `df.toPandas()` or Pandas UDFs (avoids removed `distutils` path).
- Uses explicit Spark schemas and conservative `driver_memory` (default `1024m`).
"""
from __future__ import annotations

import json
import os
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from schema_mig.datasets.db import PROJECT_ROOT
from schema_mig.miner.canonicalizer import canonicalize_ast
from schema_mig.miner.relationship_mapper import CatalogRelationshipIndex
from schema_mig.miner.sql_parser import parse_mysql_sql

LOCALFS_JAR = PROJECT_ROOT / "runtime" / "hadoop_shim" / "localfs-noperm.jar"
SCRATCH_DIR = PROJECT_ROOT / "data" / "spark_scratch"
WORKER_CMD = PROJECT_ROOT / "scripts" / "environment" / "pyspark_worker_win.cmd"
VENV_PYTHON = PROJECT_ROOT / ".venv" / "Scripts" / "python.exe"
JDK17_DIR = PROJECT_ROOT / "runtime" / "jdk17"


def configure_spark_env() -> None:
    """Configure process-scoped environment variables for portable JDK 17 + Spark."""
    tmp_dir = PROJECT_ROOT / "runtime" / "tmp"
    SCRATCH_DIR.mkdir(parents=True, exist_ok=True)
    tmp_dir.mkdir(parents=True, exist_ok=True)
    os.environ["JAVA_HOME"] = str(JDK17_DIR)
    os.environ["PYSPARK_PYTHON"] = str(WORKER_CMD)
    os.environ["PYSPARK_DRIVER_PYTHON"] = str(VENV_PYTHON)
    os.environ["SPARK_LOCAL_DIRS"] = str(SCRATCH_DIR)
    os.environ["SPARK_LOCAL_IP"] = "127.0.0.1"
    os.environ["TMP"] = str(tmp_dir)
    os.environ["TEMP"] = str(tmp_dir)
    jdk_bin = str(JDK17_DIR / "bin")
    venv_bin = str(VENV_PYTHON.parent)
    cur_path = os.environ.get("PATH", "")
    if jdk_bin not in cur_path:
        os.environ["PATH"] = f"{jdk_bin};{venv_bin};{cur_path}"


def create_spark_session(
    app_name: str = "schema-mig-workload-miner",
    *,
    master: str = "local[2]",
    driver_memory: str = "1024m",
    shuffle_partitions: int = 4,
) -> Any:
    """Initialize a project-local SparkSession honoring D: scratch and no-winutils shim."""
    configure_spark_env()
    from pyspark.sql import SparkSession

    builder = (
        SparkSession.builder.master(master)
        .appName(app_name)
        .config("spark.driver.memory", driver_memory)
        .config("spark.sql.shuffle.partitions", str(shuffle_partitions))
        .config("spark.local.dir", str(SCRATCH_DIR))
        .config("spark.ui.enabled", "false")
        .config("spark.driver.bindAddress", "127.0.0.1")
        .config("spark.driver.host", "127.0.0.1")
        .config("spark.python.worker.reuse", "true")
        .config("spark.driver.extraClassPath", str(LOCALFS_JAR))
        .config("spark.hadoop.fs.file.impl", "localfs.NoPermRawLocalFileSystem")
        .config("spark.hadoop.fs.file.impl.disable.cache", "true")
    )
    return builder.getOrCreate()


def _mine_partition_worker(
    rows: Iterator[Any],
    catalog_json_str: str,
) -> Iterator[tuple[Any, ...]]:
    """Spark Python worker function: parses, canonicalizes, and maps SQL statements."""
    catalog = json.loads(catalog_json_str)
    rel_idx = CatalogRelationshipIndex(catalog)

    for row in rows:
        event_id = row[0]
        ts_utc = row[1]
        source_file = row[2]
        raw_sql = row[3]

        ast, err = parse_mysql_sql(raw_sql)
        if ast is None:
            yield (
                event_id,
                ts_utc,
                source_file,
                raw_sql,
                "",
                "",
                "PARSE_ERROR",
                "[]",
                "",
                "[]",
                "[]",
                0,
                "[]",
                "[]",
                "[]",
                False,
                False,
                False,
                False,
                False,
                "[]",
                False,
                False,
                "DEAD_LETTER",
                err or "UNKNOWN_PARSE_ERROR",
            )
            continue

        feats = canonicalize_ast(ast)
        matches, unresolved = rel_idx.match_ast_relationships(
            ast,
            statement_type=feats["statement_type"],
            write_target_table=feats["write_target_table"],
            write_target_columns=feats["write_target_columns"],
            template_fingerprint=feats["template_fingerprint"],
            raw_sql_preview=raw_sql[:160],
        )
        yield (
            event_id,
            ts_utc,
            source_file,
            raw_sql,
            feats["canonical_sql"],
            feats["template_fingerprint"],
            feats["statement_type"],
            json.dumps(feats["tables_accessed"]),
            feats["write_target_table"] or "",
            json.dumps(feats["write_target_columns"]),
            json.dumps(feats["where_key_columns"]),
            int(feats["join_count"]),
            json.dumps(feats["join_types"]),
            json.dumps([m.model_dump() for m in matches]),
            json.dumps([u.model_dump() for u in unresolved]),
            bool(feats["has_where"]),
            bool(feats["has_group_by"]),
            bool(feats["has_having"]),
            bool(feats["has_order_by"]),
            bool(feats["has_limit"]),
            json.dumps(feats["aggregates"]),
            bool(feats["is_read"]),
            bool(feats["is_write"]),
            "PARSED",
            "",
        )


def run_spark_mining_job(
    spark: Any,
    *,
    raw_workload_jsonl: Path,
    catalog_json_path: Path,
    output_parquet_dir: Path,
    num_partitions: int = 2,
) -> dict[str, Any]:
    """Execute Spark mining over classified `workload` events JSONL and write Parquet outputs."""
    from pyspark.sql import functions as F
    from pyspark.sql.types import (
        BooleanType,
        IntegerType,
        StringType,
        StructField,
        StructType,
    )

    t0 = time.perf_counter()
    output_parquet_dir.mkdir(parents=True, exist_ok=True)
    catalog_str = catalog_json_path.read_text(encoding="utf-8")
    bcast_catalog = spark.sparkContext.broadcast(catalog_str)

    in_schema = StructType([
        StructField("event_id", StringType(), False),
        StructField("timestamp_utc", StringType(), False),
        StructField("source_file", StringType(), False),
        StructField("raw_sql", StringType(), False),
    ])
    out_schema = StructType([
        StructField("event_id", StringType(), False),
        StructField("timestamp_utc", StringType(), False),
        StructField("source_file", StringType(), False),
        StructField("raw_sql", StringType(), False),
        StructField("canonical_sql", StringType(), False),
        StructField("template_fingerprint", StringType(), False),
        StructField("statement_type", StringType(), False),
        StructField("tables_accessed_json", StringType(), False),
        StructField("write_target_table", StringType(), False),
        StructField("write_target_columns_json", StringType(), False),
        StructField("where_key_columns_json", StringType(), False),
        StructField("join_count", IntegerType(), False),
        StructField("join_types_json", StringType(), False),
        StructField("matched_relationships_json", StringType(), False),
        StructField("unresolved_joins_json", StringType(), False),
        StructField("has_where", BooleanType(), False),
        StructField("has_group_by", BooleanType(), False),
        StructField("has_having", BooleanType(), False),
        StructField("has_order_by", BooleanType(), False),
        StructField("has_limit", BooleanType(), False),
        StructField("aggregates_json", StringType(), False),
        StructField("is_read", BooleanType(), False),
        StructField("is_write", BooleanType(), False),
        StructField("parse_status", StringType(), False),
        StructField("error_reason", StringType(), False),
    ])

    raw_df = spark.read.schema(in_schema).json(str(raw_workload_jsonl)).repartition(num_partitions)
    input_count = raw_df.count()

    # Worker execution using broadcast catalog JSON
    cat_b = bcast_catalog
    mined_rdd = raw_df.rdd.map(
        lambda r: (r["event_id"], r["timestamp_utc"], r["source_file"], r["raw_sql"])
    ).mapPartitions(lambda part: _mine_partition_worker(part, cat_b.value))

    mined_df = spark.createDataFrame(mined_rdd, schema=out_schema).cache()
    parsed_count = mined_df.filter(F.col("parse_status") == "PARSED").count()
    dead_letter_count = mined_df.filter(F.col("parse_status") == "DEAD_LETTER").count()

    parsed_pq = output_parquet_dir / "parsed_queries.parquet"
    mined_df.orderBy("event_id").write.mode("overwrite").parquet(str(parsed_pq))

    # Spark SQL aggregation for canonical templates
    parsed_only = mined_df.filter(F.col("parse_status") == "PARSED")
    parsed_only.createOrReplaceTempView("mined_parsed")

    tpl_df = spark.sql(
        """
        SELECT
            template_fingerprint,
            statement_type,
            FIRST(canonical_sql) AS canonical_sql,
            COUNT(*) AS exec_count,
            SUM(CASE WHEN is_read THEN 1 ELSE 0 END) AS read_count,
            SUM(CASE WHEN is_write THEN 1 ELSE 0 END) AS write_count,
            FIRST(tables_accessed_json) AS tables_accessed_json,
            FIRST(write_target_table) AS write_target_table,
            FIRST(write_target_columns_json) AS write_target_columns_json,
            FIRST(join_count) AS join_count,
            FIRST(join_types_json) AS join_types_json,
            FIRST(matched_relationships_json) AS matched_relationships_json,
            FIRST(aggregates_json) AS aggregates_json,
            MAX(CAST(has_group_by AS INT)) AS has_group_by,
            MAX(CAST(has_having AS INT)) AS has_having,
            MAX(CAST(has_order_by AS INT)) AS has_order_by,
            MAX(CAST(has_limit AS INT)) AS has_limit
        FROM mined_parsed
        GROUP BY template_fingerprint, statement_type
        ORDER BY exec_count DESC, template_fingerprint ASC
        """
    )
    tpl_pq = output_parquet_dir / "query_templates.parquet"
    tpl_df.write.mode("overwrite").parquet(str(tpl_pq))
    templates_rows = [r.asDict() for r in tpl_df.collect()]

    # Explode dead-letter rows (expected small; safe to collect if bounded)
    dl_df = mined_df.filter(F.col("parse_status") == "DEAD_LETTER").select(
        "event_id", "source_file", "raw_sql", "error_reason"
    ).orderBy("event_id")
    dl_rows = [r.asDict() for r in dl_df.collect()]

    mined_df.unpersist()
    bcast_catalog.unpersist()

    elapsed = round(time.perf_counter() - t0, 3)
    return {
        "input_workload_count": int(input_count),
        "parsed_count": int(parsed_count),
        "dead_letter_count": int(dead_letter_count),
        "template_count": len(templates_rows),
        "templates": templates_rows,
        "dead_letters": dl_rows,
        "parsed_parquet": str(parsed_pq),
        "templates_parquet": str(tpl_pq),
        "processing_sec": elapsed,
        "spark_version": spark.version,
        "jvm_version": spark.sparkContext._jvm.System.getProperty("java.version"),
        "num_partitions": num_partitions,
    }
