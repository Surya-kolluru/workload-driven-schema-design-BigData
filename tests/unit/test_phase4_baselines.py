"""Phase 4 unit & negative tests for B1-B4 baselines & common SchemaMappingPlan contract."""
from __future__ import annotations

import json

from schema_mig.baselines.all_embedded import AllEmbeddedBaseline
from schema_mig.baselines.all_referenced import AllReferencedBaseline
from schema_mig.baselines.integral import IntegralBaseline
from schema_mig.baselines.structure_driven import StructureDrivenBaseline
from schema_mig.datasets.db import PROJECT_ROOT
from schema_mig.schema.validator import validate_schema_plan


def _mini_catalog(tables: dict, rels: list, junctions: list | None = None, views: list | None = None, triggers: list | None = None) -> dict:
    return {
        "dataset": "mini",
        "tables": tables,
        "relationships": rels,
        "junction_tables": junctions or [],
        "views": views or [],
        "triggers": triggers or [],
        "routines": [],
    }


def _tbl(name: str, pk: list[str], cols: list[tuple[str, str, bool]], unique_idx: list[list[str]] | None = None, rows: int = 10) -> dict:
    return {
        "name": name,
        "exact_row_count": rows,
        "primary_key": pk,
        "columns": [{"name": cn, "column_type": dt, "data_type": dt, "is_nullable": nl, "special_flags": []} for cn, dt, nl in cols],
        "indexes": [{"name": f"ux_{i}", "columns": cols_, "unique": True} for i, cols_ in enumerate(unique_idx or [])],
    }


def _rel(rid: str, pt: str, ct: str, fk: list[str], ref: list[str], *, nullable: bool = False, is_self: bool = False) -> dict:
    return {
        "relationship_id": rid,
        "parent_table": pt,
        "child_table": ct,
        "fk_columns": fk,
        "referenced_columns": ref,
        "is_nullable": nullable,
        "is_composite": len(fk) > 1,
        "is_self_reference": is_self,
    }


def test_b1_rule_1_many_to_many() -> None:
    cat = _mini_catalog(
        {
            "student": _tbl("student", ["sid"], [("sid", "int", False)]),
            "course": _tbl("course", ["cid"], [("cid", "int", False)]),
            "enroll": _tbl("enroll", ["sid", "cid"], [("sid", "int", False), ("cid", "int", False)]),
        },
        [
            _rel("r1", "student", "enroll", ["sid"], ["sid"]),
            _rel("r2", "course", "enroll", ["cid"], ["cid"]),
        ],
        junctions=["enroll"],
    )
    plan = IntegralBaseline().generate_plan(cat)
    assert all(r.rule_id == "BP_REL_R1" for r in plan.relationships)
    assert all(r.mapping_type == "BIDIRECTIONAL_REFERENCE_ARRAY" for r in plan.relationships)
    assert validate_schema_plan(plan, cat)["status"] == "PASS"


def test_b1_rule_2_one_to_one() -> None:
    cat = _mini_catalog(
        {
            "module": _tbl("module", ["mid"], [("mid", "int", False)]),
            "practical": _tbl("practical", ["pid"], [("pid", "int", False), ("mid", "int", False)], unique_idx=[["mid"]]),
        },
        [_rel("r_1to1", "module", "practical", ["mid"], ["mid"])],
    )
    plan = IntegralBaseline().generate_plan(cat)
    assert plan.relationships[0].rule_id == "BP_REL_R2"
    assert plan.relationships[0].mapping_type == "EMBED_ONE"
    assert validate_schema_plan(plan, cat)["status"] == "PASS"


def test_b1_rule_3_one_to_many_isolated_parent() -> None:
    cat = _mini_catalog(
        {
            "program": _tbl("program", ["pid"], [("pid", "int", False)]),
            "mod": _tbl("mod", ["mid"], [("mid", "int", False), ("pid", "int", False)]),
        },
        [_rel("r_1ton_iso", "program", "mod", ["pid"], ["pid"])],
    )
    plan = IntegralBaseline().generate_plan(cat)
    assert plan.relationships[0].rule_id == "BP_REL_R3"
    assert plan.relationships[0].mapping_type == "EMBED_MANY"
    assert validate_schema_plan(plan, cat)["status"] == "PASS"


def test_b1_rule_4_one_to_many_connected_parent() -> None:
    cat = _mini_catalog(
        {
            "org": _tbl("org", ["oid"], [("oid", "int", False)]),
            "program": _tbl("program", ["pid"], [("pid", "int", False), ("oid", "int", False)]),
            "mod": _tbl("mod", ["mid"], [("mid", "int", False), ("pid", "int", False)]),
        },
        [
            _rel("r_org_prog", "org", "program", ["oid"], ["oid"]),
            _rel("r_prog_mod", "program", "mod", ["pid"], ["pid"]),
        ],
    )
    plan = IntegralBaseline().generate_plan(cat)
    r_pm = next(r for r in plan.relationships if r.relationship_id == "r_prog_mod")
    assert r_pm.rule_id == "BP_REL_R4"
    assert r_pm.mapping_type == "DUPLICATED_EMBEDDING"
    assert validate_schema_plan(plan, cat)["status"] == "PASS"


def test_b1_rule_5_reflexive_self_reference() -> None:
    cat = _mini_catalog(
        {"emp": _tbl("emp", ["eid"], [("eid", "int", False), ("mgr", "int", True)])},
        [_rel("r_self", "emp", "emp", ["mgr"], ["eid"], nullable=True, is_self=True)],
    )
    plan = IntegralBaseline().generate_plan(cat)
    assert plan.relationships[0].rule_id == "BP_REL_R5"
    assert plan.relationships[0].mapping_type == "REFERENCE"
    assert validate_schema_plan(plan, cat)["status"] == "PASS"


def test_b1_rule_6_non_binary_association() -> None:
    cat = _mini_catalog(
        {
            "s": _tbl("s", ["sid"], [("sid", "int", False)]),
            "p": _tbl("p", ["pid"], [("pid", "int", False)]),
            "m": _tbl("m", ["mid"], [("mid", "int", False)]),
            "exam": _tbl("exam", ["sid", "pid", "mid"], [("sid", "int", False), ("pid", "int", False), ("mid", "int", False), ("note", "decimal", False)]),
        },
        [
            _rel("r1", "s", "exam", ["sid"], ["sid"]),
            _rel("r2", "p", "exam", ["pid"], ["pid"]),
            _rel("r3", "m", "exam", ["mid"], ["mid"]),
        ],
        junctions=["exam"],
    )
    plan = IntegralBaseline().generate_plan(cat)
    assert all(r.rule_id == "BP_REL_R6" for r in plan.relationships)
    assert all(r.mapping_type == "ASSOCIATION_COLLECTION" for r in plan.relationships)
    assert validate_schema_plan(plan, cat)["status"] == "PASS"


def test_b1_sakila_semantic_features_deferred() -> None:
    cat = json.loads((PROJECT_ROOT / "artifacts" / "datasets" / "catalogs" / "sakila.json").read_text(encoding="utf-8"))
    plan = IntegralBaseline().generate_plan(cat)
    assert any("VIEWS_DEFERRED" in d for d in plan.deferred_semantic_requirements)
    assert plan.uses_workload is False
    assert validate_schema_plan(plan, cat)["status"] == "PASS"


def test_b2_workload_independence_and_structural_rules() -> None:
    cat = json.loads((PROJECT_ROOT / "artifacts" / "datasets" / "catalogs" / "tpch_sf001.json").read_text(encoding="utf-8"))
    p_a = StructureDrivenBaseline().generate_plan(cat, rel_profiles={"fake": {"direct_join_ops": 999999}})
    p_b = StructureDrivenBaseline().generate_plan(cat, rel_profiles={})
    assert [r.mapping_type for r in p_a.relationships] == [r.mapping_type for r in p_b.relationships]
    assert validate_schema_plan(p_a, cat)["status"] == "PASS"


def test_b3_strict_infeasibility_without_fallback() -> None:
    cat_nw = json.loads((PROJECT_ROOT / "artifacts" / "datasets" / "catalogs" / "northwind.json").read_text(encoding="utf-8"))
    plan = AllEmbeddedBaseline().generate_plan(cat_nw)
    assert plan.deployable is False
    assert plan.feasibility_status == "INFEASIBLE_CYCLE"
    assert any(r.mapping_type == "INFEASIBLE" for r in plan.relationships)
    assert not any(r.mapping_type == "REFERENCE" for r in plan.relationships)
    assert validate_schema_plan(plan, cat_nw)["status"] == "PASS"


def test_b4_all_referenced_completeness() -> None:
    cat = json.loads((PROJECT_ROOT / "artifacts" / "datasets" / "catalogs" / "tpch_sf01.json").read_text(encoding="utf-8"))
    plan = AllReferencedBaseline().generate_plan(cat)
    assert len(plan.collections) == 8
    assert plan.deployable is True
    assert plan.feasibility_status == "FEASIBLE_STRUCTURALLY"
    assert plan.locate_table("lineitem") == ["lineitem"]
    assert plan.locate_column("lineitem", "l_partkey") == ["lineitem"]
    assert validate_schema_plan(plan, cat)["status"] == "PASS"


def test_common_validator_rejects_corrupted_plans() -> None:
    cat = _mini_catalog(
        {"a": _tbl("a", ["id"], [("id", "int", False)]), "b": _tbl("b", ["id"], [("id", "int", False), ("a_id", "int", False)])},
        [_rel("r1", "a", "b", ["a_id"], ["id"])],
    )
    plan = AllReferencedBaseline().generate_plan(cat)
    # Missing table in lineage
    bad1 = plan.model_copy(deep=True)
    bad1.lineage = [bad1.lineage[0]]
    assert validate_schema_plan(bad1, cat)["status"] == "FAIL"
    # Missing relationship
    bad2 = plan.model_copy(deep=True)
    bad2.relationships = []
    assert validate_schema_plan(bad2, cat)["status"] == "FAIL"
    # Nondeployable incorrectly marked deployable
    bad3 = plan.model_copy(deep=True)
    bad3.relationships[0].mapping_type = "INFEASIBLE"
    bad3.deployable = True
    assert validate_schema_plan(bad3, cat)["status"] == "FAIL"
    # Baseline claiming uses_workload=True
    bad4 = plan.model_copy(deep=True)
    bad4.uses_workload = True
    assert validate_schema_plan(bad4, cat)["status"] == "FAIL"
    # Missing source column in lineage
    bad5 = plan.model_copy(deep=True)
    bad5.lineage[0].source_columns = []
    assert validate_schema_plan(bad5, cat)["status"] == "FAIL"
    # Invalid reference target collection
    bad6 = plan.model_copy(deep=True)
    bad6.relationships[0].target_collection = "ghost_collection"
    assert validate_schema_plan(bad6, cat)["status"] == "FAIL"
    # Duplicate collection identity
    bad7 = plan.model_copy(deep=True)
    bad7.collections.append(bad7.collections[0].model_copy(deep=True))
    assert validate_schema_plan(bad7, cat)["status"] == "FAIL"
    # Empty embedding path
    bad8 = plan.model_copy(deep=True)
    bad8.relationships[0].mapping_type = "EMBED_MANY"
    bad8.relationships[0].target_field_path = ""
    assert validate_schema_plan(bad8, cat)["status"] == "FAIL"
    # Unsupported mapping type incorrectly deployable
    bad9 = plan.model_copy(deep=True)
    bad9.relationships[0].mapping_type = "UNSUPPORTED"
    bad9.deployable = True
    assert validate_schema_plan(bad9, cat)["status"] == "FAIL"
    # Corrupted JSON serialization
    from schema_mig.schema.validator import validate_serialized_plan_json

    assert validate_serialized_plan_json("{not valid json", cat)["status"] == "FAIL"


def test_b1_table_pk_index_and_lineage() -> None:
    cat = _mini_catalog(
        {
            "orders": _tbl(
                "orders",
                ["oid", "lid"],
                [("oid", "int", False), ("lid", "int", False), ("note", "varchar(20)", True)],
                unique_idx=[["note"]],
                rows=50,
            ),
        },
        [],
    )
    plan = IntegralBaseline().generate_plan(cat)
    assert len(plan.collections) == 1
    col = plan.collections[0]
    assert col.composite_pk is True
    assert col.primary_key_fields == ["oid", "lid"]
    assert any(i.unique and i.keys == [("oid", 1), ("lid", 1)] for i in col.indexes)
    assert any(i.unique and i.keys == [("note", 1)] for i in col.indexes)
    assert plan.locate_column("orders", "oid") == ["orders"]
    assert validate_schema_plan(plan, cat)["status"] == "PASS"


def test_b1_null_and_constraint_notes() -> None:
    cat = _mini_catalog(
        {"t": _tbl("t", ["id"], [("id", "int", False), ("opt", "varchar(10)", True)])},
        [],
    )
    plan = IntegralBaseline().generate_plan(cat)
    assert "opt" in plan.collections[0].nullable_fields
    assert any("BP_STRUCT_NULL" in s for s in plan.deferred_semantic_requirements)
    assert any("BP_STRUCT_CONSTR" in s for s in plan.deferred_semantic_requirements)
    assert plan.production_ready is False
    assert plan.semantic_status == "SEMANTIC_TRANSFORMATION_PENDING"


def test_b1_multi_fk_same_table_pair_no_path_collision() -> None:
    cat = json.loads((PROJECT_ROOT / "artifacts" / "datasets" / "catalogs" / "sakila.json").read_text(encoding="utf-8"))
    plan = IntegralBaseline().generate_plan(cat)
    lang_col = next(c for c in plan.collections if c.collection_name == "language")
    assert len(lang_col.embedded_paths) == len(set(lang_col.embedded_paths)) == 2
    assert "language.film_by_language_id[]" in lang_col.embedded_paths
    assert "language.film_by_original_language_id[]" in lang_col.embedded_paths
    assert len(lang_col.duplicated_fields) == len(set(lang_col.duplicated_fields))
    assert validate_schema_plan(plan, cat)["status"] == "PASS"


def test_b1_drops_pure_binary_junction_collections_preserves_endpoint_lineage() -> None:
    cat = json.loads((PROJECT_ROOT / "artifacts" / "datasets" / "catalogs" / "northwind.json").read_text(encoding="utf-8"))
    plan = IntegralBaseline().generate_plan(cat)
    cnames = {c.collection_name for c in plan.collections}
    assert "customercustomerdemo" not in cnames
    assert "employeeterritories" not in cnames
    assert len(plan.collections) == 11
    assert set(plan.locate_table("customercustomerdemo")) == {"customers", "customerdemographics"}
    assert set(plan.locate_table("employeeterritories")) == {"employees", "territories"}
    assert validate_schema_plan(plan, cat)["status"] == "PASS"


def test_b1_non_junction_multi_fk_table_not_classified_r6() -> None:
    cat = json.loads((PROJECT_ROOT / "artifacts" / "datasets" / "catalogs" / "tpch_sf001.json").read_text(encoding="utf-8"))
    plan = IntegralBaseline().generate_plan(cat)
    li_rels = [r for r in plan.relationships if r.child_table.lower() == "lineitem"]
    assert all(r.rule_id != "BP_REL_R6" for r in li_rels)
    assert validate_schema_plan(plan, cat)["status"] == "PASS"


def test_b2_all_seven_structural_fixtures() -> None:
    # 1. Small leaf child -> EMBED_MANY
    cat1 = _mini_catalog(
        {"p": _tbl("p", ["id"], [("id", "int", False)]), "c": _tbl("c", ["id"], [("id", "int", False), ("pid", "int", False)])},
        [_rel("r1", "p", "c", ["pid"], ["id"])],
    )
    p1 = StructureDrivenBaseline(embed_max_fanout=10, embed_max_child_avg_payload_bytes=512.0).generate_plan(
        cat1, rel_profiles={"r1": {"max_fanout": 4, "child_avg_logical_payload_bytes": 64.0}}
    )
    assert p1.relationships[0].mapping_type == "EMBED_MANY"
    assert [c.collection_name for c in p1.collections] == ["p"]
    assert validate_schema_plan(p1, cat1)["status"] == "PASS"

    # 2. Large fan-out child -> REFERENCE
    p2 = StructureDrivenBaseline(embed_max_fanout=10).generate_plan(
        cat1, rel_profiles={"r1": {"max_fanout": 50, "child_avg_logical_payload_bytes": 64.0}}
    )
    assert p2.relationships[0].mapping_type == "REFERENCE"

    # 3. Shared child with multiple parents -> REFERENCE
    cat3 = _mini_catalog(
        {
            "p1": _tbl("p1", ["id"], [("id", "int", False)]),
            "p2": _tbl("p2", ["id"], [("id", "int", False)]),
            "c": _tbl("c", ["id"], [("id", "int", False), ("p1_id", "int", False), ("p2_id", "int", False)]),
        },
        [_rel("r1", "p1", "c", ["p1_id"], ["id"]), _rel("r2", "p2", "c", ["p2_id"], ["id"])],
    )
    p3 = StructureDrivenBaseline().generate_plan(
        cat3, rel_profiles={"r1": {"max_fanout": 2}, "r2": {"max_fanout": 2}}
    )
    assert all(r.mapping_type == "REFERENCE" for r in p3.relationships)

    # 4. Multi-level chain (grandparent -> parent -> leaf): parent is non-leaf -> REFERENCE, leaf can EMBED_MANY
    cat4 = _mini_catalog(
        {
            "gp": _tbl("gp", ["id"], [("id", "int", False)]),
            "p": _tbl("p", ["id"], [("id", "int", False), ("gp_id", "int", False)]),
            "c": _tbl("c", ["id"], [("id", "int", False), ("p_id", "int", False)]),
        },
        [_rel("r_gp_p", "gp", "p", ["gp_id"], ["id"]), _rel("r_p_c", "p", "c", ["p_id"], ["id"])],
    )
    p4 = StructureDrivenBaseline().generate_plan(
        cat4, rel_profiles={"r_gp_p": {"max_fanout": 2}, "r_p_c": {"max_fanout": 2}}
    )
    rmap = {r.relationship_id: r.mapping_type for r in p4.relationships}
    assert rmap["r_gp_p"] == "REFERENCE"
    assert rmap["r_p_c"] == "EMBED_MANY"
    assert validate_schema_plan(p4, cat4)["status"] == "PASS"

    # 5. Cyclic schema -> REFERENCE
    cat5 = _mini_catalog(
        {"a": _tbl("a", ["id"], [("id", "int", False), ("b_id", "int", True)]), "b": _tbl("b", ["id"], [("id", "int", False), ("a_id", "int", True)])},
        [_rel("r_ab", "b", "a", ["b_id"], ["id"], nullable=True), _rel("r_ba", "a", "b", ["a_id"], ["id"], nullable=True)],
    )
    p5 = StructureDrivenBaseline().generate_plan(cat5)
    assert all(r.mapping_type == "REFERENCE" for r in p5.relationships)

    # 6. M:N association -> ASSOCIATION_COLLECTION
    cat6 = _mini_catalog(
        {
            "s": _tbl("s", ["sid"], [("sid", "int", False)]),
            "c": _tbl("c", ["cid"], [("cid", "int", False)]),
            "sc": _tbl("sc", ["sid", "cid"], [("sid", "int", False), ("cid", "int", False)]),
        },
        [_rel("r1", "s", "sc", ["sid"], ["sid"]), _rel("r2", "c", "sc", ["cid"], ["cid"])],
        junctions=["sc"],
    )
    p6 = StructureDrivenBaseline().generate_plan(cat6)
    assert all(r.mapping_type == "ASSOCIATION_COLLECTION" for r in p6.relationships)

    # 7. Nullable child FK preserves unreferenced rows via standalone collection when fanout > threshold
    cat7 = _mini_catalog(
        {"p": _tbl("p", ["id"], [("id", "int", False)]), "c": _tbl("c", ["id"], [("id", "int", False), ("pid", "int", True)])},
        [_rel("r1", "p", "c", ["pid"], ["id"], nullable=True)],
    )
    p7 = StructureDrivenBaseline().generate_plan(cat7, rel_profiles={"r1": {"max_fanout": 20}})
    assert p7.relationships[0].is_nullable is True
    assert p7.relationships[0].mapping_type == "REFERENCE"
    assert "c" in {c.collection_name for c in p7.collections}


def test_b3_feasible_all_embedded_fixture() -> None:
    cat = _mini_catalog(
        {
            "org": _tbl("org", ["id"], [("id", "int", False)]),
            "dept": _tbl("dept", ["id"], [("id", "int", False), ("oid", "int", False)]),
            "item": _tbl("item", ["id"], [("id", "int", False), ("did", "int", False)]),
        },
        [_rel("r1", "org", "dept", ["oid"], ["id"]), _rel("r2", "dept", "item", ["did"], ["id"])],
    )
    plan = AllEmbeddedBaseline().generate_plan(cat)
    assert plan.deployable is True
    assert plan.structural_feasibility_status == "FEASIBLE_STRUCTURALLY"
    assert plan.bson_feasibility_status == "EXACT_BSON_CHECK_PENDING"
    assert [c.collection_name for c in plan.collections] == ["org"]
    assert plan.locate_table("item") == ["org"]
    assert validate_schema_plan(plan, cat)["status"] == "PASS"


def test_b3_multiple_ownership_infeasibility_fixture() -> None:
    cat = json.loads((PROJECT_ROOT / "artifacts" / "datasets" / "catalogs" / "tpch_sf001.json").read_text(encoding="utf-8"))
    plan = AllEmbeddedBaseline().generate_plan(cat)
    assert plan.deployable is False
    assert plan.structural_feasibility_status == "INFEASIBLE_OWNERSHIP"
    assert plan.bson_feasibility_status == "NOT_APPLICABLE_INFEASIBLE"
    inf_ids = {r.relationship_id for r in plan.relationships if r.mapping_type == "INFEASIBLE"}
    assert len(inf_ids) == 4
    assert not any(r.mapping_type == "REFERENCE" for r in plan.relationships)
    assert validate_schema_plan(plan, cat)["status"] == "PASS"


def test_all_baselines_workload_independent_structural_fingerprints() -> None:
    import hashlib

    cat = json.loads((PROJECT_ROOT / "artifacts" / "datasets" / "catalogs" / "northwind.json").read_text(encoding="utf-8"))
    fake_heavy_read = {"rel_orders_to_customers_6fe8fee636": {"direct_join_ops": 999999, "parent_update_ops": 0, "max_fanout": 999}}
    fake_heavy_write = {"rel_orders_to_customers_6fe8fee636": {"direct_join_ops": 0, "parent_update_ops": 999999, "max_fanout": 999}}

    def _fp(p: object) -> str:
        raw = json.dumps(p.model_dump(), sort_keys=True)  # type: ignore[attr-defined]
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    for cls in (IntegralBaseline, StructureDrivenBaseline, AllEmbeddedBaseline, AllReferencedBaseline):
        s = cls()
        f0 = _fp(s.generate_plan(cat, rel_profiles={}))
        f1 = _fp(s.generate_plan(cat, rel_profiles=fake_heavy_read))
        f2 = _fp(s.generate_plan(cat, rel_profiles=fake_heavy_write))
        if cls is not StructureDrivenBaseline:
            assert f0 == f1 == f2
        else:
            # B2 ignores workload frequencies (read/write counts) completely
            assert f1 == f2
