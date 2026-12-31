"""MySQL 8.4 connection and configuration helpers (credentials never logged)."""
from __future__ import annotations

import json
import secrets
import string
from pathlib import Path
from typing import Any

import pymysql
import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[3]
SECRETS_PATH = PROJECT_ROOT / "runtime" / "secrets" / "mysql_credentials.json"
DATASETS_CONFIG_PATH = PROJECT_ROOT / "configs" / "datasets.yaml"
ALLOWED_DATABASES = frozenset({"sakila", "northwind", "tpch_sf001", "tpch_sf01"})
EXPERIMENTAL_DATABASES = frozenset({
    "sakila_exp",
    "northwind_exp",
    "tpch_sf001_exp",
    "tpch_sf01_exp",
})
CANONICAL_TO_EXPERIMENTAL = {
    "sakila": "sakila_exp",
    "northwind": "northwind_exp",
    "tpch_sf001": "tpch_sf001_exp",
    "tpch_sf01": "tpch_sf01_exp",
}


def load_datasets_config(path: Path | None = None) -> dict[str, Any]:
    cfg_path = path or DATASETS_CONFIG_PATH
    data = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or "datasets" not in data:
        raise ValueError(f"Invalid datasets config at {cfg_path}")
    return data["datasets"]


def load_mysql_credentials(path: Path | None = None) -> dict[str, Any]:
    sec_path = path or SECRETS_PATH
    if not sec_path.exists():
        raise FileNotFoundError(f"MySQL credentials file not found: {sec_path}")
    return json.loads(sec_path.read_text(encoding="utf-8"))


def save_mysql_credentials(creds: dict[str, Any], path: Path | None = None) -> None:
    sec_path = path or SECRETS_PATH
    sec_path.write_text(json.dumps(creds, indent=2), encoding="utf-8")


def ensure_readonly_catalog_user(creds: dict[str, Any] | None = None) -> dict[str, Any]:
    """Create a dedicated SELECT-only catalog account scoped strictly to project DBs."""
    c = dict(creds or load_mysql_credentials())
    if "catalog_ro_user" not in c:
        alphabet = string.ascii_letters + string.digits + "_-!@#"
        c["catalog_ro_user"] = "catalog_ro"
        c["catalog_ro_password"] = "".join(secrets.choice(alphabet) for _ in range(28))
        save_mysql_credentials(c)

    conn = connect_admin(c)
    try:
        with conn.cursor() as cur:
            cur.execute(
                "CREATE USER IF NOT EXISTS %s@'127.0.0.1' IDENTIFIED BY %s",
                (c["catalog_ro_user"], c["catalog_ro_password"]),
            )
            cur.execute(
                "ALTER USER %s@'127.0.0.1' IDENTIFIED BY %s",
                (c["catalog_ro_user"], c["catalog_ro_password"]),
            )
            for db_name in sorted(ALLOWED_DATABASES):
                cur.execute(
                    f"GRANT SELECT, SHOW VIEW ON `{db_name}`.* TO %s@'127.0.0.1'",
                    (c["catalog_ro_user"],),
                )
            cur.execute("FLUSH PRIVILEGES")
    finally:
        conn.close()
    return c


def connect_admin(creds: dict[str, Any] | None = None, database: str | None = None) -> pymysql.Connection:
    c = creds or load_mysql_credentials()
    return pymysql.connect(
        host="127.0.0.1",
        port=3306,
        user=c["root_user"],
        password=c["root_password"],
        database=database,
        charset="utf8mb4",
        autocommit=True,
        connect_timeout=10,
    )


def connect_readonly(database: str, creds: dict[str, Any] | None = None) -> pymysql.Connection:
    if database not in ALLOWED_DATABASES:
        raise ValueError(f"Database '{database}' is outside project-owned scope: {sorted(ALLOWED_DATABASES)}")
    c = creds or load_mysql_credentials()
    if "catalog_ro_user" not in c:
        c = ensure_readonly_catalog_user(c)
    return pymysql.connect(
        host="127.0.0.1",
        port=3306,
        user=c["catalog_ro_user"],
        password=c["catalog_ro_password"],
        database=database,
        charset="utf8mb4",
        autocommit=True,
        connect_timeout=10,
    )


def list_databases(conn: pymysql.Connection) -> list[str]:
    with conn.cursor() as cur:
        cur.execute("SHOW DATABASES")
        return [str(r[0]) for r in cur.fetchall()]
