"""Directed relational schema graph with deterministic SCC, cycle & junction analysis."""
from __future__ import annotations

from collections import defaultdict
from typing import Any


def _norm(name: str) -> str:
    return name.strip("`").lower()


class SchemaGraph:
    """Directed graph built from a Phase 2 catalog JSON (edges: child -> parent FK)."""

    def __init__(self, catalog: dict[str, Any]) -> None:
        self.dataset: str = str(catalog.get("dataset", "unknown"))
        self.catalog = catalog
        self.tables: dict[str, dict[str, Any]] = {
            _norm(k): v for k, v in catalog.get("tables", {}).items()
        }
        self.relationships: list[dict[str, Any]] = list(catalog.get("relationships", []))
        self.outgoing: dict[str, list[dict[str, Any]]] = defaultdict(list)  # child -> parent
        self.incoming: dict[str, list[dict[str, Any]]] = defaultdict(list)  # parent -> child
        for rel in self.relationships:
            ct = _norm(rel["child_table"])
            pt = _norm(rel["parent_table"])
            self.outgoing[ct].append(rel)
            self.incoming[pt].append(rel)

        # Preserve catalog junction identification (handles dict or string entries) + detect binary/non-binary junctions
        self.junction_tables: set[str] = set()
        for jt in catalog.get("junction_tables", []):
            if isinstance(jt, dict):
                jt_name = jt.get("table") or jt.get("table_name") or jt.get("name")
                if jt_name:
                    self.junction_tables.add(_norm(str(jt_name)))
            elif isinstance(jt, str):
                self.junction_tables.add(_norm(jt))
        for tname, tinfo in self.tables.items():
            out_rels = self.outgoing.get(tname, [])
            pk_set = {_norm(c) for c in tinfo.get("primary_key", [])}
            if len(out_rels) >= 2 and len(pk_set) >= 2:
                fk_cols = {_norm(c) for r in out_rels for c in r["fk_columns"]}
                if pk_set.issubset(fk_cols):
                    self.junction_tables.add(tname)

    def parent_degree(self, table: str) -> int:
        """Total number of FK relationships touching `table` as parent OR child."""
        tl = _norm(table)
        return len(self.incoming.get(tl, [])) + len(self.outgoing.get(tl, []))

    def outgoing_count(self, table: str) -> int:
        return len(self.outgoing.get(_norm(table), []))

    def incoming_count(self, table: str) -> int:
        return len(self.incoming.get(_norm(table), []))

    def is_junction(self, table: str) -> bool:
        return _norm(table) in self.junction_tables

    def junction_has_payload(self, table: str) -> bool:
        """Return True if a junction table carries non-FK business columns (excluding last_update)."""
        tl = _norm(table)
        tinfo = self.tables.get(tl)
        if not tinfo:
            return False
        fk_cols = {_norm(c) for r in self.outgoing.get(tl, []) for c in r["fk_columns"]}
        pk_cols = {_norm(c) for c in tinfo.get("primary_key", [])}
        non_key = [
            _norm(c["name"])
            for c in tinfo.get("columns", [])
            if _norm(c["name"]) not in fk_cols and _norm(c["name"]) not in pk_cols
        ]
        return len(non_key) > 0

    def is_unique_fk(self, rel: dict[str, Any]) -> bool:
        """Check whether FK columns form a PK or UNIQUE index on the child table (1:1 indicator)."""
        ct = _norm(rel["child_table"])
        tinfo = self.tables.get(ct)
        if not tinfo:
            return False
        fcols = tuple(_norm(c) for c in rel["fk_columns"])
        pk = tuple(_norm(c) for c in tinfo.get("primary_key", []))
        if fcols == pk:
            return True
        for idx in tinfo.get("indexes", []):
            icols = tuple(_norm(c) for c in idx.get("columns", []))
            if idx.get("unique") and icols == fcols:
                return True
        return False

    def strongly_connected_components(self) -> list[list[str]]:
        """Deterministic Tarjan SCC over table dependency graph (child -> parent)."""
        index_counter = 0
        indices: dict[str, int] = {}
        lowlink: dict[str, int] = {}
        stack: list[str] = []
        on_stack: set[str] = set()
        sccs: list[list[str]] = []

        def _visit(v: str) -> None:
            nonlocal index_counter
            indices[v] = index_counter
            lowlink[v] = index_counter
            index_counter += 1
            stack.append(v)
            on_stack.add(v)
            neighbors = sorted({_norm(r["parent_table"]) for r in self.outgoing.get(v, [])})
            for w in neighbors:
                if w not in indices:
                    _visit(w)
                    lowlink[v] = min(lowlink[v], lowlink[w])
                elif w in on_stack:
                    lowlink[v] = min(lowlink[v], indices[w])
            if lowlink[v] == indices[v]:
                comp: list[str] = []
                while True:
                    w = stack.pop()
                    on_stack.remove(w)
                    comp.append(w)
                    if w == v:
                        break
                sccs.append(sorted(comp))

        for t in sorted(self.tables):
            if t not in indices:
                _visit(t)
        return sorted(sccs, key=lambda c: c[0])

    def cyclic_tables(self) -> set[str]:
        """Return all tables belonging to a non-trivial SCC or having a self-referencing FK."""
        cyc: set[str] = set()
        for comp in self.strongly_connected_components():
            if len(comp) > 1:
                cyc.update(comp)
        for rel in self.relationships:
            if rel.get("is_self_reference") or _norm(rel["child_table"]) == _norm(rel["parent_table"]):
                cyc.add(_norm(rel["child_table"]))
        return cyc

    def relationship_ids_in_cycles(self) -> set[str]:
        cyc = self.cyclic_tables()
        return {
            r["relationship_id"]
            for r in self.relationships
            if _norm(r["child_table"]) in cyc and _norm(r["parent_table"]) in cyc
        }

    def multiple_ownership_tables(self) -> dict[str, list[str]]:
        """Tables referenced as child by >1 distinct parent relationship."""
        multi: dict[str, list[str]] = {}
        for t in sorted(self.tables):
            out = self.outgoing.get(t, [])
            if len(out) > 1:
                multi[t] = [r["relationship_id"] for r in out]
        return multi

    def disconnected_components(self) -> list[list[str]]:
        """Undirected connected components over base tables."""
        adj: dict[str, set[str]] = {t: set() for t in self.tables}
        for rel in self.relationships:
            ct = _norm(rel["child_table"])
            pt = _norm(rel["parent_table"])
            adj[ct].add(pt)
            adj[pt].add(ct)
        visited: set[str] = set()
        comps: list[list[str]] = []
        for start in sorted(self.tables):
            if start in visited:
                continue
            comp: list[str] = []
            q = [start]
            visited.add(start)
            while q:
                u = q.pop(0)
                comp.append(u)
                for v in sorted(adj[u]):
                    if v not in visited:
                        visited.add(v)
                        q.append(v)
            comps.append(sorted(comp))
        return comps
