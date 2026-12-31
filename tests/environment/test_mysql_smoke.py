"""Phase 1 Task 1.5 MySQL 8.4 LTS smoke test (credentials never printed)."""
from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pymysql

ROOT = Path(__file__).resolve().parents[2]
SECRETS = ROOT / "runtime" / "secrets" / "mysql_credentials.json"
GEN_LOG = ROOT / "runtime" / "logs" / "mysql_smoke_general.log"
RESULT_PATH = ROOT / "artifacts" / "environment" / "mysql_smoke_result.json"
EXPECTED_DATADIR = str((ROOT / "runtime" / "data" / "mysql").resolve()).lower()


def main() -> int:
    creds = json.loads(SECRETS.read_text(encoding="utf-8"))
    results: dict = {"status": "FAIL", "checks": {}}

    # 1. Connect as dedicated non-root project user
    conn = pymysql.connect(
        host="127.0.0.1",
        port=3306,
        user=creds["app_user"],
        password=creds["app_password"],
        database=creds["app_db"],
        autocommit=True,
    )
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT VERSION()")
            ver = cur.fetchone()[0]
            results["server_version"] = ver
            assert ver.startswith("8.4."), f"Expected MySQL 8.4.x, got {ver}"

            cur.execute("SELECT 1")
            assert cur.fetchone()[0] == 1
            results["checks"]["select_1_and_auth"] = "PASS"

            cur.execute("SELECT @@datadir, @@bind_address, @@general_log")
            datadir, bind_addr, gen_log = cur.fetchone()
            norm_datadir = str(Path(datadir).resolve()).lower()
            assert norm_datadir == EXPECTED_DATADIR, f"datadir mismatch: {norm_datadir} != {EXPECTED_DATADIR}"
            assert bind_addr == "127.0.0.1", f"bind_address mismatch: {bind_addr}"
            assert gen_log == 0, f"Expected general_log=0 by default, got {gen_log}"
            results["datadir"] = str(Path(datadir).resolve())
            results["bind_address"] = bind_addr
            results["checks"]["datadir_bind_log_defaults"] = "PASS"

            # Reset & create smoke tables with PK/FK, Decimal, NULL
            cur.execute("DROP TABLE IF EXISTS smoke_orders")
            cur.execute("DROP TABLE IF EXISTS smoke_customers")
            cur.execute(
                """
                CREATE TABLE smoke_customers (
                    cust_id INT PRIMARY KEY,
                    name VARCHAR(64) NOT NULL,
                    note VARCHAR(64) NULL
                ) ENGINE=InnoDB
                """
            )
            cur.execute(
                """
                CREATE TABLE smoke_orders (
                    order_id INT PRIMARY KEY,
                    cust_id INT NOT NULL,
                    amount DECIMAL(10, 2) NOT NULL,
                    discount DECIMAL(10, 2) NULL,
                    CONSTRAINT fk_smoke_cust FOREIGN KEY (cust_id) REFERENCES smoke_customers(cust_id)
                ) ENGINE=InnoDB
                """
            )
            cur.executemany(
                "INSERT INTO smoke_customers (cust_id, name, note) VALUES (%s, %s, %s)",
                [(1, "Alice", "vip"), (2, "Bob", None), (3, "Carol", "new")],
            )
            cur.executemany(
                "INSERT INTO smoke_orders (order_id, cust_id, amount, discount) VALUES (%s, %s, %s, %s)",
                [
                    (101, 1, Decimal("120.50"), Decimal("10.00")),
                    (102, 1, Decimal("79.50"), None),
                    (103, 2, Decimal("300.00"), Decimal("0.00")),
                ],
            )

            # Verify FK constraint rejects orphan row
            fk_rejected = False
            try:
                cur.execute(
                    "INSERT INTO smoke_orders (order_id, cust_id, amount, discount) VALUES (999, 999, 1.00, NULL)"
                )
            except pymysql.err.IntegrityError:
                fk_rejected = True
            assert fk_rejected, "FK constraint failed to reject orphan insert"
            results["checks"]["pk_fk_integrity"] = "PASS"

            # UPDATE & DELETE check
            cur.execute("INSERT INTO smoke_orders (order_id, cust_id, amount, discount) VALUES (104, 3, 50.00, NULL)")
            cur.execute("UPDATE smoke_orders SET amount = 65.25 WHERE order_id = 104")
            cur.execute("SELECT amount, discount FROM smoke_orders WHERE order_id = 104")
            amt, disc = cur.fetchone()
            assert amt == Decimal("65.25") and disc is None
            cur.execute("DELETE FROM smoke_orders WHERE order_id = 104")
            results["checks"]["crud_decimal_null"] = "PASS"

            # JOIN & GROUP BY
            cur.execute(
                """
                SELECT c.cust_id, c.name, COUNT(o.order_id) AS cnt, COALESCE(SUM(o.amount), 0.00) AS total
                FROM smoke_customers c
                LEFT JOIN smoke_orders o ON c.cust_id = o.cust_id
                GROUP BY c.cust_id, c.name
                ORDER BY c.cust_id
                """
            )
            agg = cur.fetchall()
            expected_agg = (
                (1, "Alice", 2, Decimal("200.00")),
                (2, "Bob", 1, Decimal("300.00")),
                (3, "Carol", 0, Decimal("0.00")),
            )
            assert agg == expected_agg, f"JOIN/GROUP BY mismatch: {agg}"
            results["checks"]["join_groupby"] = "PASS"
    finally:
        conn.close()

    # 2. Temporary general_log capture via root session, then turn OFF
    root_conn = pymysql.connect(
        host="127.0.0.1",
        port=3306,
        user=creds["root_user"],
        password=creds["root_password"],
        autocommit=True,
    )
    try:
        with root_conn.cursor() as cur:
            if GEN_LOG.exists():
                GEN_LOG.unlink()
            cur.execute("SET GLOBAL general_log_file = %s", (str(GEN_LOG).replace("\\", "/"),))
            cur.execute("SET GLOBAL log_output = 'FILE'")
            cur.execute("SET GLOBAL general_log = 'ON'")
            cur.execute(f"SELECT COUNT(*) FROM `{creds['app_db']}`.smoke_orders")
            cnt = cur.fetchone()[0]
            assert cnt == 3
            cur.execute("SET GLOBAL general_log = 'OFF'")
            cur.execute("SELECT @@general_log")
            assert cur.fetchone()[0] == 0
    finally:
        root_conn.close()

    assert GEN_LOG.exists() and "smoke_orders" in GEN_LOG.read_text(encoding="utf-8", errors="ignore")
    results["checks"]["general_log_capture_and_disable"] = "PASS"

    # Leave a tiny marker for restart/persistence check performed by caller
    results["status"] = "PASS"
    RESULT_PATH.parent.mkdir(parents=True, exist_ok=True)
    RESULT_PATH.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(json.dumps(results, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
