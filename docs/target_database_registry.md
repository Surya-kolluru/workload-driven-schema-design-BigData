# Target MongoDB 8 Database Registry (Phase 6 -> Phase 7)

All benchmark target databases are persisted in MongoDB `8.0.40` (`127.0.0.1:27017`) under the project-owned `smig_*` prefix, with least-privilege runtime access scoped to `mig_writer` (verified blocked from `admin` and unowned databases) and ownership tracked in `_smig_ownership`.

## Matrix & Deduplication Summary

From **physical_target_manifest.json** (`artifacts/migration/physical_target_manifest.json`, generated on full local pipeline run) and **phase7_target_registry.json** (`artifacts/migration/phase7_target_registry.json`, generated on full local pipeline run):

- **Total logical entries (`4 datasets × 8 strategies`):** `32`
- **Eligible logical entries (`B1`, `B2`, `B4`, plus 4 fitting `B5` variants per dataset):** `28`
- **Infeasible `B3` entries (excluded, never auto-rewritten):** `4` (`northwind/B3`, `sakila/B3`, `tpch_sf001/B3`, `tpch_sf01/B3`)
- **Distinct physical document representations:** `18`
- **Distinct deployed MongoDB databases under `UNIFORM_STRUCTURAL_AND_FK_POLICY_V1`:** `20`

Deduplication occurs strictly where two logical plans share an identical snapshot SHA-256, identical physical document representation, identical collection schemas, and identical uniform index specifications (for example, `tpch_sf001/B2` and `tpch_sf001/B4`, `tpch_sf01/B2` and `tpch_sf01/B4`, and all four `tpch_sf01/B5_*_fitting` plans). `northwind` and `sakila` `B2` vs. `B4` plans keep separate target DBs because their structural index definitions differ.

## Deployed MongoDB Target Databases (20 Targets)

| Physical Target ID | Dataset | Target MongoDB Database | Covered Logical Plans | Collections | Expected Source Rows | Expected Root Docs |
|---|---|---|---|---:|---:|---:|
| `northwind_b1_2de52b` | `northwind` | `smig_nw_b1_2de52b_d96cde` | `northwind/B1` | 11 | 3,308 | 3,259 |
| `northwind_b2_5a35d7` | `northwind` | `smig_nw_b2_5a35d7_d96cde` | `northwind/B2` | 13 | 3,308 | 3,308 |
| `northwind_b4_5a35d7` | `northwind` | `smig_nw_b4_5a35d7_d96cde` | `northwind/B4` | 13 | 3,308 | 3,308 |
| `northwind_b5_anal_0185e0` | `northwind` | `smig_nw_b5_anal_0185e0_d96cde` | `northwind/B5_analytical_fitting` | 13 | 3,308 | 3,308 |
| `northwind_b5_bala_33176d` | `northwind` | `smig_nw_b5_bala_33176d_d96cde` | `northwind/B5_balanced_fitting`, `northwind/B5_write_heavy_fitting` | 13 | 3,308 | 3,308 |
| `northwind_b5_read_c244cf` | `northwind` | `smig_nw_b5_read_c244cf_d96cde` | `northwind/B5_read_heavy_fitting` | 13 | 3,308 | 3,308 |
| `sakila_b1_101fd0` | `sakila` | `smig_sak_b1_101fd0_88d90e` | `sakila/B1` | 16 | 47,268 | 47,268 |
| `sakila_b2_ca85fb` | `sakila` | `smig_sak_b2_ca85fb_88d90e` | `sakila/B2` | 16 | 47,268 | 47,268 |
| `sakila_b4_ca85fb` | `sakila` | `smig_sak_b4_ca85fb_88d90e` | `sakila/B4` | 16 | 47,268 | 47,268 |
| `sakila_b5_anal_587285` | `sakila` | `smig_sak_b5_anal_587285_88d90e` | `sakila/B5_analytical_fitting` | 16 | 47,268 | 47,268 |
| `sakila_b5_bala_630a7a` | `sakila` | `smig_sak_b5_bala_630a7a_88d90e` | `sakila/B5_balanced_fitting` | 16 | 47,268 | 47,268 |
| `sakila_b5_read_5ad983` | `sakila` | `smig_sak_b5_read_5ad983_88d90e` | `sakila/B5_read_heavy_fitting`, `sakila/B5_write_heavy_fitting` | 16 | 47,268 | 47,268 |
| `tpch_sf001_b1_f13ad8` | `tpch_sf001` | `smig_t001_b1_f13ad8_04365f` | `tpch_sf001/B1` | 8 | 86,805 | 86,805 |
| `tpch_sf001_b24_52cb68` | `tpch_sf001` | `smig_t001_b24_52cb68_04365f` | `tpch_sf001/B2`, `tpch_sf001/B4` | 8 | 86,805 | 86,805 |
| `tpch_sf001_b5_anal_30b0d6` | `tpch_sf001` | `smig_t001_b5_anal_30b0d6_04365f` | `tpch_sf001/B5_analytical_fitting` | 8 | 86,805 | 86,805 |
| `tpch_sf001_b5_bala_1e5f0e` | `tpch_sf001` | `smig_t001_b5_bala_1e5f0e_04365f` | `tpch_sf001/B5_balanced_fitting`, `tpch_sf001/B5_write_heavy_fitting` | 8 | 86,805 | 86,805 |
| `tpch_sf001_b5_read_ffaf10` | `tpch_sf001` | `smig_t001_b5_read_ffaf10_04365f` | `tpch_sf001/B5_read_heavy_fitting` | 8 | 86,805 | 86,805 |
| `tpch_sf01_b1_0cb3a1` | `tpch_sf01` | `smig_t01_b1_0cb3a1_cb9f61` | `tpch_sf01/B1` | 8 | 866,602 | 866,602 |
| `tpch_sf01_b24_46176e` | `tpch_sf01` | `smig_t01_b24_46176e_cb9f61` | `tpch_sf01/B2`, `tpch_sf01/B4` | 8 | 866,602 | 866,602 |
| `tpch_sf01_b5_anal_f9c8c0` | `tpch_sf01` | `smig_t01_b5_anal_f9c8c0_cb9f61` | `tpch_sf01/B5_analytical_fitting`, `tpch_sf01/B5_balanced_fitting`, `tpch_sf01/B5_read_heavy_fitting`, `tpch_sf01/B5_write_heavy_fitting` | 8 | 866,602 | 866,602 |

Note on `northwind/B1`: `expected_root_docs = 3,259` vs. `expected_source_rows = 3,308` because pure many-to-many junction `employeeterritories` (`49` rows) is represented via `R1` peer ID reference arrays (`employeeterritories_refs`) inside `employees` and `territories` rather than as a separate root collection (all `49` association pairs are losslessly preserved and verified).

## Pre-Declared Held-Out `B5` Evaluation Mapping (Phase 7)

| Dataset | Held-Out Workload Tag | Selected Deployment Plan | Physical Target ID | Target MongoDB Database |
|---|---|---|---|---|
| `northwind` | `read_heavy_heldout` | `northwind/B5_read_heavy_fitting` | `northwind_b5_read_c244cf` | `smig_nw_b5_read_c244cf_d96cde` |
| `sakila` | `read_heavy_heldout` | `sakila/B5_read_heavy_fitting` | `sakila_b5_read_5ad983` | `smig_sak_b5_read_5ad983_88d90e` |
| `tpch_sf001` | `read_heavy_heldout` | `tpch_sf001/B5_read_heavy_fitting` | `tpch_sf001_b5_read_ffaf10` | `smig_t001_b5_read_ffaf10_04365f` |
| `tpch_sf01` | `read_heavy_heldout` | `tpch_sf01/B5_read_heavy_fitting` | `tpch_sf01_b5_anal_f9c8c0` | `smig_t01_b5_anal_f9c8c0_cb9f61` |
