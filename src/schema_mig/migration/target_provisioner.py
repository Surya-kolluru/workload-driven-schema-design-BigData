"""Scoped MongoDB 8 credentials, project ownership protection & collection provisioner (Phase 6 — Sections 9 & 14)."""
from __future__ import annotations

import json
import secrets
import string
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pymongo import MongoClient
from pymongo.database import Database

from schema_mig.datasets.db import PROJECT_ROOT
from schema_mig.migration.models import PhysicalTargetSpec, TargetOwnershipRecord
from schema_mig.migration.schema_validation import build_collection_validator
from schema_mig.schema.models import SchemaMappingPlan

MONGO_SECRETS = PROJECT_ROOT / "runtime" / "secrets" / "mongo_credentials.json"
OWNERSHIP_COLLECTION = "_smig_ownership"


class OwnershipViolationError(PermissionError):
    """Raised when attempting to access, overwrite, or delete an unowned MongoDB database."""


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def load_mongo_credentials(path: Path | None = None) -> dict[str, Any]:
    p = path or MONGO_SECRETS
    if not p.exists():
        raise FileNotFoundError(f"MongoDB credentials file not found: {p}")
    return json.loads(p.read_text(encoding="utf-8"))


def save_mongo_credentials(creds: dict[str, Any], path: Path | None = None) -> None:
    p = path or MONGO_SECRETS
    p.write_text(json.dumps(creds, indent=2), encoding="utf-8")


def connect_mongo_admin(creds: dict[str, Any] | None = None) -> MongoClient[dict[str, Any]]:
    c = creds or load_mongo_credentials()
    return MongoClient(
        host="127.0.0.1",
        port=27017,
        username=c["admin_user"],
        password=c["admin_password"],
        authSource="admin",
        serverSelectionTimeoutMS=10000,
    )


def ensure_scoped_mig_writer_user(
    target_db_names: list[str],
    creds: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Ensure least-privilege `mig_writer` user scoped strictly to project-owned `smig_*` DBs & `smoke_env_db`."""
    c = dict(creds or load_mongo_credentials())
    if "mig_user" not in c:
        alphabet = string.ascii_letters + string.digits + "_-!@"
        c["mig_user"] = "mig_writer"
        c["mig_password"] = "".join(secrets.choice(alphabet) for _ in range(28))
        save_mongo_credentials(c)

    for dbn in target_db_names:
        if not dbn.startswith("smig_") and dbn != "smoke_env_db":
            raise OwnershipViolationError(f"REFUSING_UNOWNED_GRANT: '{dbn}'")

    roles = [{"role": "readWrite", "db": dbn} for dbn in sorted(set(target_db_names) | {"smoke_env_db"})]
    roles += [{"role": "dbAdmin", "db": dbn} for dbn in sorted(set(target_db_names) | {"smoke_env_db"})]

    cl = connect_mongo_admin(c)
    try:
        admin_db = cl["admin"]
        existing = admin_db.command("usersInfo", c["mig_user"]).get("users", [])
        if not existing:
            admin_db.command("createUser", c["mig_user"], pwd=c["mig_password"], roles=roles)
        else:
            admin_db.command("updateUser", c["mig_user"], pwd=c["mig_password"], roles=roles)
    finally:
        cl.close()
    return c


def connect_scoped_mig_writer(creds: dict[str, Any] | None = None) -> MongoClient[dict[str, Any]]:
    """Connect with the scoped `mig_writer` account (ZERO admin/global privileges)."""
    c = creds or load_mongo_credentials()
    if "mig_user" not in c:
        raise RuntimeError("mig_writer user not provisioned yet; run ensure_scoped_mig_writer_user() first.")
    return MongoClient(
        host="127.0.0.1",
        port=27017,
        username=c["mig_user"],
        password=c["mig_password"],
        authSource="admin",
        serverSelectionTimeoutMS=10000,
    )


def verify_target_ownership(
    client: MongoClient[dict[str, Any]],
    target_db_name: str,
    *,
    expected_physical_fp: str | None = None,
    allow_fresh: bool = False,
) -> TargetOwnershipRecord | None:
    """Refuse operations on existing DBs lacking valid project `_smig_ownership` provenance."""
    if not target_db_name.startswith("smig_") and not target_db_name.startswith("smoke_env_db"):
        raise OwnershipViolationError(f"UNOWNED_DB_PREFIX_REJECTED: '{target_db_name}'")

    existing_dbs = set(client.list_database_names()) if target_db_name == "admin" else set()
    _ = existing_dbs
    db = client[target_db_name]
    col_names = db.list_collection_names()
    if not col_names:
        if allow_fresh:
            return None
        raise OwnershipViolationError(f"TARGET_DB_NOT_PROVISIONED: '{target_db_name}'")

    if OWNERSHIP_COLLECTION not in col_names:
        raise OwnershipViolationError(
            f"UNOWNED_EXISTING_TARGET: '{target_db_name}' has collections {col_names} but lacks '{OWNERSHIP_COLLECTION}'!"
        )
    rec_raw = db[OWNERSHIP_COLLECTION].find_one({"_id": "project_ownership"})
    if not rec_raw or not rec_raw.get("project_owned"):
        raise OwnershipViolationError(f"INVALID_OWNERSHIP_METADATA in '{target_db_name}'")
    if expected_physical_fp and rec_raw.get("physical_fingerprint") != expected_physical_fp:
        raise OwnershipViolationError(
            f"OWNERSHIP_FINGERPRINT_COLLISION on '{target_db_name}': {rec_raw.get('physical_fingerprint')} != {expected_physical_fp}"
        )
    rec_raw.pop("_id", None)
    return TargetOwnershipRecord(**rec_raw)


def provision_target_collections(
    db: Database[dict[str, Any]],
    spec: PhysicalTargetSpec,
    plan: SchemaMappingPlan,
    catalog: dict[str, Any],
    *,
    run_id: str,
    replace_existing: bool = False,
) -> tuple[TargetOwnershipRecord, dict[str, dict[str, Any]]]:
    """Verify ownership, record `_smig_ownership`, and create strict `$jsonSchema` collections."""
    existing_cols = db.list_collection_names()
    if existing_cols:
        if OWNERSHIP_COLLECTION not in existing_cols:
            raise OwnershipViolationError(
                f"REFUSING_UNOWNED_TARGET '{spec.target_db_name}': existing collections without ownership registry"
            )
        own_doc = db[OWNERSHIP_COLLECTION].find_one({"_id": "project_ownership"})
        if not own_doc or own_doc.get("physical_fingerprint") != spec.physical_fingerprint:
            raise OwnershipViolationError(f"COLLISION_OR_MISMATCH on '{spec.target_db_name}'")
        if replace_existing:
            for cn in existing_cols:
                if cn != OWNERSHIP_COLLECTION:
                    db.drop_collection(cn)

    now = _utc_now()
    own_rec = TargetOwnershipRecord(
        target_db_name=spec.target_db_name,
        run_id=run_id,
        source_dataset=spec.dataset,
        source_snapshot_fingerprint=spec.snapshot_fingerprint,
        representative_logical_id=spec.representative_logical_id,
        covered_logical_ids=spec.covered_logical_ids,
        plan_sha256=spec.plan_sha256,
        physical_fingerprint=spec.physical_fingerprint,
        deployment_fingerprint=spec.deployment_fingerprint,
        creation_state="PROVISIONED",
        completion_state="IN_PROGRESS",
        data_integrity_status="PENDING",
        index_status="PENDING",
        created_at_utc=now,
        updated_at_utc=now,
    )
    db[OWNERSHIP_COLLECTION].replace_one(
        {"_id": "project_ownership"},
        {"_id": "project_ownership", **own_rec.model_dump()},
        upsert=True,
    )

    validator_manifest: dict[str, dict[str, Any]] = {}
    current_cols = set(db.list_collection_names())
    for col in sorted(plan.collections, key=lambda c: c.collection_name):
        cname = col.collection_name.lower()
        val_cfg = build_collection_validator(plan, col, catalog)
        validator_manifest[cname] = val_cfg
        if cname not in current_cols:
            db.create_collection(
                cname,
                validator=val_cfg["validator"],
                validationLevel=val_cfg["validationLevel"],
                validationAction=val_cfg["validationAction"],
            )
        else:
            db.command(
                "collMod",
                cname,
                validator=val_cfg["validator"],
                validationLevel=val_cfg["validationLevel"],
                validationAction=val_cfg["validationAction"],
            )

    return own_rec, validator_manifest


def drop_owned_target_safely(
    client: MongoClient[dict[str, Any]],
    target_db_name: str,
    *,
    expected_physical_fp: str | None = None,
) -> bool:
    """Drop project collections ONLY after strict ownership verification."""
    verify_target_ownership(client, target_db_name, expected_physical_fp=expected_physical_fp, allow_fresh=False)
    db = client[target_db_name]
    for cn in list(db.list_collection_names()):
        db.drop_collection(cn)
    return True
