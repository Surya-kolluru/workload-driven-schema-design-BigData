"""Catalog-grounded FK join & write-exposure relationship mapper.

Matches SQL AST join predicates against Phase 2 `catalogs/*.json` metadata:
- Resolves table aliases case-insensitively and flags AMBIGUOUS aliases explicitly
  (never silently overwrites duplicate alias definitions).
- Supports explicit `JOIN ... ON` and implicit `WHERE` cross-table equijoins.
- Handles reversed equality predicates (`parent.pk = child.fk` and `child.fk = parent.pk`).
- Enforces EXACT ordered composite FK tuple matching; flags partial composite joins as
  `INCOMPLETE_COMPOSITE_FK` rather than matching the full relationship.
- Distinguishes multiple FKs between the same table pair (`film.language_id` vs
  `film.original_language_id`).
- Handles self-joins (`employees e LEFT JOIN employees m ON e.ReportsTo = m.EmployeeID`).
- Tracks `occurrence_count` per relationship (distinct presence vs repeated traversal).
- Separates `write_role` (`child_insert`, `parent_update`, `child_update`, `parent_delete`,
  `child_delete`) and `fk_column_modified` (True ONLY when an UPDATE SET actually changes
  an FK or referenced column of that relationship).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from sqlglot import exp

from schema_mig.miner.models import RelationshipMatch, UnresolvedJoinEdge


def _norm(name: str) -> str:
    return name.strip("`").lower()


class CatalogRelationshipIndex:
    """Lookup index over declared FK relationships loaded from a Phase 2 catalog JSON."""

    def __init__(self, catalog: dict[str, Any]) -> None:
        self.dataset: str = str(catalog.get("dataset", "unknown"))
        self.relationships: list[dict[str, Any]] = list(catalog.get("relationships", []))
        self._by_child_table: dict[str, list[dict[str, Any]]] = {}
        self._by_parent_table: dict[str, list[dict[str, Any]]] = {}

        for rel in self.relationships:
            ctbl = _norm(rel["child_table"])
            ptbl = _norm(rel["parent_table"])
            self._by_child_table.setdefault(ctbl, []).append(rel)
            self._by_parent_table.setdefault(ptbl, []).append(rel)

    @classmethod
    def from_json(cls, path: Path) -> CatalogRelationshipIndex:
        return cls(json.loads(path.read_text(encoding="utf-8")))

    def _build_alias_map(self, ast: exp.Expression) -> tuple[dict[str, str], set[str]]:
        """Map table aliases -> real lowercase table names; flag duplicate/ambiguous aliases."""
        alias_map: dict[str, str] = {}
        ambiguous_aliases: set[str] = set()
        cte_names = {_norm(c.alias) for c in ast.find_all(exp.CTE) if c.alias}
        for tbl in ast.find_all(exp.Table):
            if not tbl.name:
                continue
            real = _norm(tbl.name)
            if real in cte_names:
                continue
            alias = _norm(tbl.alias) if tbl.alias else real
            if alias in alias_map and alias_map[alias] != real:
                ambiguous_aliases.add(alias)
            else:
                alias_map[alias] = real
            if real not in alias_map:
                alias_map[real] = real
        return alias_map, ambiguous_aliases

    def _extract_eq_pairs(
        self,
        expr: exp.Expression | None,
        alias_map: dict[str, str],
        ambiguous_aliases: set[str],
        template_fingerprint: str,
        raw_sql_preview: str,
    ) -> tuple[list[tuple[str, str, str, str]], list[UnresolvedJoinEdge]]:
        """Extract column-to-column equality predicates across table aliases."""
        if expr is None:
            return [], []
        pairs: list[tuple[str, str, str, str]] = []
        unresolved: list[UnresolvedJoinEdge] = []
        for eq in expr.find_all(exp.EQ):
            if isinstance(eq.this, exp.Column) and isinstance(eq.expression, exp.Column):
                la = _norm(eq.this.table) if eq.this.table else ""
                ra = _norm(eq.expression.table) if eq.expression.table else ""
                lc = _norm(eq.this.name)
                rc = _norm(eq.expression.name)
                if la in ambiguous_aliases or ra in ambiguous_aliases:
                    unresolved.append(
                        UnresolvedJoinEdge(
                            left_table=la or "<UNQUALIFIED>",
                            left_col=lc,
                            right_table=ra or "<UNQUALIFIED>",
                            right_col=rc,
                            reason="AMBIGUOUS_ALIAS",
                            template_fingerprint=template_fingerprint,
                            raw_sql_preview=raw_sql_preview[:160],
                        )
                    )
                    continue
                if la in alias_map and ra in alias_map and la != ra:
                    pairs.append((la, lc, ra, rc))
        return pairs, unresolved

    def _match_eq_group(
        self,
        *,
        eq_pairs: list[tuple[str, str, str, str]],
        join_type: str,
        alias_map: dict[str, str],
        matches_by_key: dict[tuple[str, str, str], RelationshipMatch],
        unresolved: list[UnresolvedJoinEdge],
        template_fingerprint: str,
        raw_sql_preview: str,
    ) -> None:
        if not eq_pairs:
            return

        by_alias_pair: dict[tuple[str, str], list[tuple[str, str, str, str]]] = {}
        for la, lc, ra, rc in eq_pairs:
            key = (la, ra) if la <= ra else (ra, la)
            by_alias_pair.setdefault(key, []).append((la, lc, ra, rc))

        used_pairs: set[tuple[str, str, str, str]] = set()
        partial_composite_pairs: set[tuple[str, str, str, str]] = set()

        for (a1, a2), group in by_alias_pair.items():
            t1 = alias_map[a1]
            t2 = alias_map[a2]
            col_pairs_a1_a2 = []
            for la, lc, ra, rc in group:
                if la == a1 and ra == a2:
                    col_pairs_a1_a2.append(((la, lc, ra, rc), lc, rc))
                else:
                    col_pairs_a1_a2.append(((la, lc, ra, rc), rc, lc))

            c1_to_c2: dict[str, list[tuple[tuple[str, str, str, str], str]]] = {}
            c2_to_c1: dict[str, list[tuple[tuple[str, str, str, str], str]]] = {}
            for orig, c1, c2 in col_pairs_a1_a2:
                c1_to_c2.setdefault(c1, []).append((orig, c2))
                c2_to_c1.setdefault(c2, []).append((orig, c1))

            candidates = self._by_child_table.get(t1, []) + self._by_child_table.get(t2, [])
            seen_local: set[str] = set()
            for rel in candidates:
                rid = rel["relationship_id"]
                if rid in seen_local:
                    continue
                ctbl = _norm(rel["child_table"])
                ptbl = _norm(rel["parent_table"])
                fcols = tuple(_norm(c) for c in rel["fk_columns"])
                rcols = tuple(_norm(c) for c in rel["referenced_columns"])

                direction_map: dict[str, list[tuple[tuple[str, str, str, str], str]]] | None = None
                if ctbl == t1 and ptbl == t2:
                    direction_map = c1_to_c2
                elif ctbl == t2 and ptbl == t1:
                    direction_map = c2_to_c1
                if direction_map is None:
                    continue

                matched_origs: list[tuple[str, str, str, str]] = []
                matched_count = 0
                for fc, rc in zip(fcols, rcols):
                    hits = [orig for orig, target_c in direction_map.get(fc, []) if target_c == rc]
                    if hits:
                        matched_count += 1
                        matched_origs.extend(hits)

                if matched_count == len(fcols):
                    seen_local.add(rid)
                    used_pairs.update(matched_origs)
                    mkind = "self_join" if rel["is_self_reference"] else "read_join"
                    mkey = (rid, mkind, "none")
                    if mkey in matches_by_key:
                        matches_by_key[mkey].occurrence_count += 1
                    else:
                        matches_by_key[mkey] = RelationshipMatch(
                            relationship_id=rid,
                            parent_table=rel["parent_table"],
                            child_table=rel["child_table"],
                            fk_columns=rel["fk_columns"],
                            referenced_columns=rel["referenced_columns"],
                            join_type=join_type,
                            match_kind=mkind,  # type: ignore[arg-type]
                            write_role="none",
                            fk_column_modified=False,
                            occurrence_count=1,
                            is_composite=bool(rel["is_composite"]),
                            is_self_reference=bool(rel["is_self_reference"]),
                            is_nullable=bool(rel["is_nullable"]),
                        )
                elif matched_count > 0 and len(fcols) > 1:
                    partial_composite_pairs.update(matched_origs)

        for orig in eq_pairs:
            if orig not in used_pairs:
                la, lc, ra, rc = orig
                reason = "INCOMPLETE_COMPOSITE_FK" if orig in partial_composite_pairs else "NO_MATCHING_DECLARED_FK"
                unresolved.append(
                    UnresolvedJoinEdge(
                        left_table=alias_map[la],
                        left_col=lc,
                        right_table=alias_map[ra],
                        right_col=rc,
                        reason=reason,
                        template_fingerprint=template_fingerprint,
                        raw_sql_preview=raw_sql_preview[:160],
                    )
                )

    def match_ast_relationships(
        self,
        ast: exp.Expression,
        *,
        statement_type: str,
        write_target_table: str | None,
        write_target_columns: list[str],
        template_fingerprint: str = "",
        raw_sql_preview: str = "",
    ) -> tuple[list[RelationshipMatch], list[UnresolvedJoinEdge]]:
        matches_by_key: dict[tuple[str, str, str], RelationshipMatch] = {}
        unresolved: list[UnresolvedJoinEdge] = []
        alias_map, ambiguous_aliases = self._build_alias_map(ast)

        # 1. Inspect every explicit JOIN ... ON clause (preserving traversal occurrences)
        for j in ast.find_all(exp.Join):
            side = (j.args.get("side") or "").upper()
            kind = (j.args.get("kind") or "").upper()
            join_type = " ".join(p for p in (side, kind, "JOIN") if p)
            on_expr = j.args.get("on")
            eq_pairs, unres = self._extract_eq_pairs(
                on_expr, alias_map, ambiguous_aliases, template_fingerprint, raw_sql_preview
            )
            unresolved.extend(unres)
            self._match_eq_group(
                eq_pairs=eq_pairs,
                join_type=join_type,
                alias_map=alias_map,
                matches_by_key=matches_by_key,
                unresolved=unresolved,
                template_fingerprint=template_fingerprint,
                raw_sql_preview=raw_sql_preview,
            )

        # 2. Inspect implicit cross-table equijoins inside WHERE clauses
        for where_node in ast.find_all(exp.Where):
            eq_pairs, unres = self._extract_eq_pairs(
                where_node, alias_map, ambiguous_aliases, template_fingerprint, raw_sql_preview
            )
            unresolved.extend(unres)
            self._match_eq_group(
                eq_pairs=eq_pairs,
                join_type="IMPLICIT_WHERE_JOIN",
                alias_map=alias_map,
                matches_by_key=matches_by_key,
                unresolved=unresolved,
                template_fingerprint=template_fingerprint,
                raw_sql_preview=raw_sql_preview,
            )

        # 3. Record write-side FK exposure for INSERT / UPDATE / DELETE
        if write_target_table:
            wt = _norm(write_target_table)
            target_cols_set = {_norm(c) for c in write_target_columns}
            if statement_type == "INSERT":
                for rel in self._by_child_table.get(wt, []):
                    rid = rel["relationship_id"]
                    fcols = {_norm(c) for c in rel["fk_columns"]}
                    if not target_cols_set or (fcols & target_cols_set):
                        mkey = (rid, "write_fk_insert", "child_insert")
                        if mkey not in matches_by_key:
                            matches_by_key[mkey] = RelationshipMatch(
                                relationship_id=rid,
                                parent_table=rel["parent_table"],
                                child_table=rel["child_table"],
                                fk_columns=rel["fk_columns"],
                                referenced_columns=rel["referenced_columns"],
                                join_type="WRITE_INSERT_CHILD",
                                match_kind="write_fk_insert",
                                write_role="child_insert",
                                fk_column_modified=True,
                                occurrence_count=1,
                                is_composite=bool(rel["is_composite"]),
                                is_self_reference=bool(rel["is_self_reference"]),
                                is_nullable=bool(rel["is_nullable"]),
                            )
            elif statement_type == "UPDATE":
                for rel in self._by_parent_table.get(wt, []):
                    rid = rel["relationship_id"]
                    rcols = {_norm(c) for c in rel["referenced_columns"]}
                    fk_mod = bool(target_cols_set & rcols)
                    mkey = (rid, "write_fk_update_or_delete", "parent_update")
                    if mkey not in matches_by_key:
                        matches_by_key[mkey] = RelationshipMatch(
                            relationship_id=rid,
                            parent_table=rel["parent_table"],
                            child_table=rel["child_table"],
                            fk_columns=rel["fk_columns"],
                            referenced_columns=rel["referenced_columns"],
                            join_type="WRITE_UPDATE_PARENT",
                            match_kind="write_fk_update_or_delete",
                            write_role="parent_update",
                            fk_column_modified=fk_mod,
                            occurrence_count=1,
                            is_composite=bool(rel["is_composite"]),
                            is_self_reference=bool(rel["is_self_reference"]),
                            is_nullable=bool(rel["is_nullable"]),
                        )
                for rel in self._by_child_table.get(wt, []):
                    rid = rel["relationship_id"]
                    fcols = {_norm(c) for c in rel["fk_columns"]}
                    fk_mod = bool(target_cols_set & fcols)
                    mkey = (rid, "write_fk_update_or_delete", "child_update")
                    if mkey not in matches_by_key:
                        matches_by_key[mkey] = RelationshipMatch(
                            relationship_id=rid,
                            parent_table=rel["parent_table"],
                            child_table=rel["child_table"],
                            fk_columns=rel["fk_columns"],
                            referenced_columns=rel["referenced_columns"],
                            join_type="WRITE_UPDATE_CHILD",
                            match_kind="write_fk_update_or_delete",
                            write_role="child_update",
                            fk_column_modified=fk_mod,
                            occurrence_count=1,
                            is_composite=bool(rel["is_composite"]),
                            is_self_reference=bool(rel["is_self_reference"]),
                            is_nullable=bool(rel["is_nullable"]),
                        )
            elif statement_type == "DELETE":
                for rel in self._by_parent_table.get(wt, []):
                    rid = rel["relationship_id"]
                    mkey = (rid, "write_fk_update_or_delete", "parent_delete")
                    if mkey not in matches_by_key:
                        matches_by_key[mkey] = RelationshipMatch(
                            relationship_id=rid,
                            parent_table=rel["parent_table"],
                            child_table=rel["child_table"],
                            fk_columns=rel["fk_columns"],
                            referenced_columns=rel["referenced_columns"],
                            join_type="WRITE_DELETE_PARENT",
                            match_kind="write_fk_update_or_delete",
                            write_role="parent_delete",
                            fk_column_modified=False,
                            occurrence_count=1,
                            is_composite=bool(rel["is_composite"]),
                            is_self_reference=bool(rel["is_self_reference"]),
                            is_nullable=bool(rel["is_nullable"]),
                        )
                for rel in self._by_child_table.get(wt, []):
                    rid = rel["relationship_id"]
                    mkey = (rid, "write_fk_update_or_delete", "child_delete")
                    if mkey not in matches_by_key:
                        matches_by_key[mkey] = RelationshipMatch(
                            relationship_id=rid,
                            parent_table=rel["parent_table"],
                            child_table=rel["child_table"],
                            fk_columns=rel["fk_columns"],
                            referenced_columns=rel["referenced_columns"],
                            join_type="WRITE_DELETE_CHILD",
                            match_kind="write_fk_update_or_delete",
                            write_role="child_delete",
                            fk_column_modified=False,
                            occurrence_count=1,
                            is_composite=bool(rel["is_composite"]),
                            is_self_reference=bool(rel["is_self_reference"]),
                            is_nullable=bool(rel["is_nullable"]),
                        )

        return list(matches_by_key.values()), unresolved
