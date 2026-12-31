# Base Paper (`TMSDRDND`) Audit & Comparative Synthesis

**Primary Citation:** Abdelhak Erraji, Abderrahim Maizate & Mohamed Ouzzif (2023), *"An Integral Approach for Complete Migration from a Relational Database to MongoDB"*, *Journal of the Nigerian Society of Physical Sciences*, Vol. 5, Issue 2, Article 1089, DOI: `10.46481/jnsps.2023.1089` (`VERIFIED_FULL_PDF_INSPECTED`, 23 pages).

## 1. Author Spelling & Primary PDF Verification

- **Author Verification Note:** Header prints superscript affiliation 'a' immediately after 'Erraji' (appearing visually as 'Errajia'); footnote email confirms 'erraji.abdelhak@gmail.com'. Correct surname: Erraji.
- **Verified Archive:** `references/base_paper/original_paper.pdf` (`2039285` bytes, SHA-256 `d5a4aa2206dbe0d879c774db720f4c58fb1fd17c38e9c201f470c5c9337a7ad3`).
- **Paper Implementation Status:** NONE — Conclusion (p. 23) explicitly states implementation of TSRSNLayer and MDRSNLayer is future work.

## 2. Faithful Baseline `B1` Rules vs. Reconstruction Adaptations

| Rule / Aspect | Paper Rule (`TSRSN` + `MDRSN`) | Audit Finding from PDF | `B1` Implementation & Adaptation |
| --- | --- | --- | --- |
| `BP_REL_R1` (`M:N`) | Fig. 24 (p. 16): Bidirectional reference ID arrays; removes junction table | Drops junction attributes (e.g., `order details.UnitPrice`, `Quantity`, `Discount`) | Pure junctions use `BIDIRECTIONAL_REFERENCE_ARRAY`; attribute-carrying junctions adapted to `ASSOCIATION_COLLECTION` (`IMPLEMENTATION_ADAPTATION`) to preserve 100% source data |
| `BP_REL_R2` (`1:1`) | Text embeds into larger entity; Fig. 25 embeds `(1,1)` into `(0,1)` | Cyclic `1:1` (e.g., `sakila` `store<->staff`) creates infinite embed recursion | Follows Fig. 25 for acyclic `1:1`; breaks cyclic `1:1` with `REFERENCE` explicitly logged |
| `BP_REL_R3` (`1:N` isolated parent) | Fig. 26 (p. 17): Embed child array inside isolated parent | No separate child collection needed when child has no external links | Mapped faithfully to `EMBED_MANY` |
| `BP_REL_R4` (`1:N` connected parent) | Fig. 27 (p. 17): Embed children into parent AND keep child collection referencing parent | Prose typo mentions *"second transformation rule"*; figure has minor `"p6"` ID typo | Faithfully emits `DUPLICATED_EMBEDDING` (distinct from workload-blind `B2`) |
| `BP_REL_R5` (Reflexive) | p. 17: Delegates to binary rules | Recursive depth unhandled for arbitrary self-reference chains (`employees.ReportsTo`) | Adapted to `REFERENCE` (`IMPLEMENTATION_ADAPTATION`) |
| `BP_REL_R6` (Non-binary) | Fig. 28 (p. 17): Separate association collection referencing participant entities | Applies only to genuine >=3-entity ternary/n-ary association entities | Mapped to `ASSOCIATION_COLLECTION` for genuine >=3-FK non-binary junctions |
| Mongoose Validators & Nulls | Fig. 7 (p. 7), Table 2 (p. 10) | Depicts Mongoose inside server; deletes NULL attributes | Mapped to MongoDB 8 `$jsonSchema` strict validators + canonical NULL-aware SQL/MQL equivalence checks |

## 3. Side-by-Side Architecture Comparison (`B1` vs. Proposed `B5` + `N1–N5`)

| Dimension | Base Paper `B1` (`TMSDRDND`) | Proposed Framework (`B5` + `N1–N5`) | Evidence Class |
| --- | --- | --- | --- |
| Workload Input | None (static ER schema only) | Spark 3.5.8 + SQLGlot over captured MySQL 8.4 logs (12,760 ops, 0 dead letters) | Contribution N1 |
| Relationship Mapping | 6 structural rules R1-R6 (MDRSNLayer) | Multi-objective calibrated beam search (`2.0.0-template-accounting`) | Contribution N2 |
| Junction Attributes (R1) | Dropped via bidirectional ID arrays (Fig. 24) | Preserved via explicit `ASSOCIATION_COLLECTION` when non-key cols exist | Integrity Fix |
| 1:N Connected Parent (R4) | Unconditional `DUPLICATED_EMBEDDING` (Fig. 27) | Cost-weighted choice among `REFERENCE`, `EMBED_MANY`, or `DUPLICATED_EMBEDDING` | Storage/Write Win |
| 16 MiB BSON Limit | Not modeled | Exact per-doc `bson.encode <= 16,777,216 B` + 2x growth filter | Contribution N3 |
| Null Semantics | Deletes NULL fields (Table 2, p. 10) | Typed nullable BSON + explicit `$jsonSchema` / canonicalized NULL checks | Semantic Parity |
| Query Correctness | Conceptual only; zero executable MQL/implementation | 68 hand-written MQL templates + 4 probes; 100.0% RE across 6,175 executed cases | Contribution N4 |
| Schema Adaptation | None (one-shot static conceptual rules) | Causal window JSD/RW drift + empirical probing + conservative break-even | Contribution N5 |
| TPC-H SF 0.1 Storage | 1,141.37 MB exact BSON (357.64 MB WT+Idx) | 474.77 MB exact BSON (177.36 MB WT+Idx, -50.41% DB size) | Measured Phase 8 |
| TPC-H SF 0.1 Migration | 827.06 s mean total (`n=3` staged) | 312.74 s mean total (`n=3` staged, -62.2% migration time) | Measured Phase 8 |

## 4. Empirical Outcome Nuance

While `B5` eliminates `B1`'s `39%–59%` BSON duplication bloat and cuts `tpch_sf01` migration runtime by `62%` while winning significantly on `tpch_sf001`, **`B1` significantly beat `B5` in raw query wall time on tiny warm-cache `northwind` (`12.07 s` vs `22.92 s`, `p_holm=0.0039`)** because `B1`'s unconditional `DUPLICATED_EMBEDDING` + `EMBED_MANY` pre-joined tiny hot documents that fit comfortably inside memory (`2.16 MB` total BSON), avoiding cross-collection `$lookup` hops.

