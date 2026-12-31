"""Exact lossless MongoDB snapshot & undo-journal restoration manager (Phase 8 — Section 11).

Captures an exact pre-trial `before_image` map of every document touched by a mixed workload
during an untimed qualification/dry-run pass, so **timed** trials run directly against raw
native PyMongo `Database` objects with ZERO proxy overhead and restore bit-for-bit in milliseconds.
"""
from __future__ import annotations

import copy
import time
from typing import Any

from pymongo.database import Database

from schema_mig.bson_feasibility.type_mapping import SHARED_CODEC_OPTIONS


class _RecordingCollection:
    """Thin write-recording proxy used ONLY during untimed dry-run to capture exact before-images."""

    def __init__(self, col_name: str, real_col: Any, journal: UndoJournal) -> None:
        self._name = col_name
        self._col = real_col
        self._j = journal

    def find(self, *args: Any, **kwargs: Any) -> Any:
        return self._col.find(*args, **kwargs)

    def find_one(self, *args: Any, **kwargs: Any) -> Any:
        return self._col.find_one(*args, **kwargs)

    def aggregate(self, *args: Any, **kwargs: Any) -> Any:
        return self._col.aggregate(*args, **kwargs)

    def count_documents(self, *args: Any, **kwargs: Any) -> Any:
        return self._col.count_documents(*args, **kwargs)

    def insert_one(self, doc: dict[str, Any], *args: Any, **kwargs: Any) -> Any:
        res = self._col.insert_one(doc, *args, **kwargs)
        self._j.record_insert(self._name, res.inserted_id)
        return res

    def update_one(self, flt: dict[str, Any], update: Any, *args: Any, **kwargs: Any) -> Any:
        self._j.capture_before_filter(self._col, self._name, flt, single=True)
        return self._col.update_one(flt, update, *args, **kwargs)

    def update_many(self, flt: dict[str, Any], update: Any, *args: Any, **kwargs: Any) -> Any:
        self._j.capture_before_filter(self._col, self._name, flt, single=False)
        return self._col.update_many(flt, update, *args, **kwargs)

    def replace_one(self, flt: dict[str, Any], replacement: dict[str, Any], *args: Any, **kwargs: Any) -> Any:
        self._j.capture_before_filter(self._col, self._name, flt, single=True)
        return self._col.replace_one(flt, replacement, *args, **kwargs)

    def delete_one(self, flt: dict[str, Any], *args: Any, **kwargs: Any) -> Any:
        self._j.capture_before_filter(self._col, self._name, flt, single=True)
        return self._col.delete_one(flt, *args, **kwargs)

    def delete_many(self, flt: dict[str, Any], *args: Any, **kwargs: Any) -> Any:
        self._j.capture_before_filter(self._col, self._name, flt, single=False)
        return self._col.delete_many(flt, *args, **kwargs)


class RecordingDatabase:
    """Untimed dry-run proxy implementing `db[name]` and `db.get_collection(name, ...)`."""

    def __init__(self, real_db: Database[dict[str, Any]], journal: UndoJournal) -> None:
        self._db = real_db
        self._j = journal

    def __getitem__(self, name: str) -> _RecordingCollection:
        return _RecordingCollection(name, self._db.get_collection(name, codec_options=SHARED_CODEC_OPTIONS), self._j)

    def get_collection(self, name: str, **_kwargs: Any) -> _RecordingCollection:
        return self.__getitem__(name)


class UndoJournal:
    """Stores exact first-seen pre-mutation BSON documents + newly inserted `_id`s for lossless rollback."""

    def __init__(self) -> None:
        # key: (collection_name, id_key_repr) -> original full BSON doc (or None if inserted new)
        self.before_docs: dict[tuple[str, str], dict[str, Any] | None] = {}
        self.inserted_ids: list[tuple[str, Any]] = []
        self.initial_counts: dict[str, int] = {}

    @staticmethod
    def _id_key(doc_id: Any) -> str:
        return repr(sorted(doc_id.items()) if isinstance(doc_id, dict) else doc_id)

    def capture_initial_counts(self, db: Database[dict[str, Any]]) -> None:
        self.initial_counts = {
            cn: db[cn].count_documents({})
            for cn in sorted(db.list_collection_names())
            if cn != "_smig_ownership"
        }

    def record_insert(self, col_name: str, doc_id: Any) -> None:
        key = (col_name, self._id_key(doc_id))
        if key not in self.before_docs:
            self.before_docs[key] = None
            self.inserted_ids.append((col_name, copy.deepcopy(doc_id)))

    def capture_before_filter(self, col: Any, col_name: str, flt: dict[str, Any], *, single: bool) -> None:
        docs = [col.find_one(flt)] if single else list(col.find(flt))
        for d in docs:
            if d is None:
                continue
            key = (col_name, self._id_key(d["_id"]))
            if key not in self.before_docs:
                self.before_docs[key] = copy.deepcopy(d)

    def restore(self, db: Database[dict[str, Any]]) -> dict[str, Any]:
        """Restore every recorded collection back to its exact pre-mutation state & assert counts match."""
        t0 = time.perf_counter_ns()
        deleted = 0
        replaced = 0
        for col_name, doc_id in self.inserted_ids:
            r = db.get_collection(col_name, codec_options=SHARED_CODEC_OPTIONS).delete_one({"_id": doc_id})
            deleted += int(r.deleted_count)
        for (col_name, _ikey), orig_doc in self.before_docs.items():
            if orig_doc is None:
                continue
            col = db.get_collection(col_name, codec_options=SHARED_CODEC_OPTIONS)
            col.replace_one({"_id": orig_doc["_id"]}, orig_doc, upsert=True)
            replaced += 1

        counts_ok = True
        for cn, exp_c in self.initial_counts.items():
            live_c = db[cn].count_documents({})
            if live_c != exp_c:
                counts_ok = False
        elapsed_ms = (time.perf_counter_ns() - t0) / 1e6
        return {
            "restore_duration_ms": round(elapsed_ms, 4),
            "deleted_inserted_docs": deleted,
            "restored_original_docs": replaced,
            "counts_match_initial": counts_ok,
        }
