"""Deterministic, collision-free, type-safe document identity & reference encoding (Phase 5)."""
from __future__ import annotations

from typing import Any

from schema_mig.bson_feasibility.models import IdentitySpec


def _norm(s: str) -> str:
    return s.strip("`").lower()


def build_identity_spec(table_name: str, pk_columns: list[str]) -> IdentitySpec:
    tn = _norm(table_name)
    is_comp = len(pk_columns) > 1
    if is_comp:
        fmt = f"{{'t': '{tn}', 'pk': [<typed values in PK order {pk_columns}>]}}"
    else:
        fmt = f"{{'t': '{tn}', 'pk': <typed {pk_columns[0] if pk_columns else 'row_id'}>}}"
    return IdentitySpec(
        table=tn,
        pk_columns=list(pk_columns),
        is_composite=is_comp,
        id_format=fmt,
    )


def make_doc_id(table_name: str, pk_values: tuple[Any, ...]) -> dict[str, Any]:
    """Build stable, unambiguous, type-safe `_id` preserving full original PK values.

    Never uses ambiguous string concatenation or truncated hashes as identity.
    """
    tn = _norm(table_name)
    if len(pk_values) == 1:
        return {"t": tn, "pk": _id_safe(pk_values[0])}
    return {"t": tn, "pk": [_id_safe(v) for v in pk_values]}


def make_ref_value(target_table: str, fk_values: tuple[Any, ...]) -> dict[str, Any] | None:
    """Build explicit typed reference object; returns None if any FK component is SQL NULL."""
    if any(v is None for v in fk_values):
        return None
    return make_doc_id(target_table, fk_values)


def _id_safe(val: Any) -> Any:
    """Ensure PK component is BSON-safe while preserving exact Python type (int != str)."""
    if isinstance(val, (int, str, bytes, bool)):
        return val
    if hasattr(val, "to_decimal"):
        return val
    return str(val)


def canonical_key_signature(doc_id: dict[str, Any]) -> str:
    """Collision-free typed string signature for identity sets & duplicate detection."""
    pk = doc_id["pk"]
    if isinstance(pk, list):
        parts = ",".join(f"{type(x).__name__}:{x!r}" for x in pk)
        return f"{doc_id['t']}[{parts}]"
    return f"{doc_id['t']}({type(pk).__name__}:{pk!r})"


class IdentityRegistry:
    """Tracks seen `_id` signatures and explicitly fails on any unexpected collision."""

    def __init__(self) -> None:
        self._seen: dict[str, dict[str, Any]] = {}
        self.collisions: list[str] = []

    def register(self, doc_id: dict[str, Any]) -> str:
        sig = canonical_key_signature(doc_id)
        if sig in self._seen and self._seen[sig] != doc_id:
            self.collisions.append(sig)
            raise ValueError(f"IDENTITY_COLLISION detected for signature {sig}")
        self._seen[sig] = doc_id
        return sig

    def __len__(self) -> int:
        return len(self._seen)
