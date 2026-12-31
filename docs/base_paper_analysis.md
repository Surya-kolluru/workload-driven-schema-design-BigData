# Base Paper Analysis — Erraji, Maizate & Ouzzif (2023)

- **Citation:** Abdelhak Erraji, Abderrahim Maizate, and Mohamed Ouzzif (2023), *"An Integral Approach for Complete Migration from a Relational Database to MongoDB"*, *Journal of the Nigerian Society of Physical Sciences*, 5(2):1089, `DOI: 10.46481/jnsps.2023.1089` (CC BY 4.0, 23 pages, published 24 April 2023).
- **Local Copy:** `references/base_paper/original_paper.pdf` (`2,039,285` B, SHA-256 `d5a4aa2206dbe0d879c774db720f4c58fb1fd17c38e9c201f470c5c9337a7ad3`).
- **Author Verification:** Verified from PDF p. 1 (`Abdelhak Erraji^a`, email `erraji.abdelhak@gmail.com`). Previous brief spelling `"Errajia"` arose from the superscript affiliation letter `a`.

## 1. Architecture (`TMSDRDND`)

The paper structures migration into two sequential layers (Fig. 12, p. 10):
1. **`TSRSNLayer`:** Transforms relational **structure** (tables, constraints, PKs, FKs, associations, indexes) and **semantics** (triggers, views, joins) into schema files and JavaScript/Node.js validation programs.
2. **`MDRSNLayer`:** Conceptual ETL (Extract–Transform–Load, Fig. 38, p. 21) driven by source and target schemas.

*Status in Paper:* Conceptual only — p. 23 explicitly leaves implementation of both layers as future work.

## 2. Six Relationship Transformation Rules (Section 4.3.5, pp. 15–18, Figs. 23–28)

1. **R1 — Binary M:N (p. 16, Fig. 24):** Remove junction table; store **bidirectional reference ID arrays** in both entity collections (`BIDIRECTIONAL_REFERENCE_ARRAY`). *Adaptation:* When a junction carries non-key business attributes, preserve via `ASSOCIATION_COLLECTION` rather than silently losing data.
2. **R2 — Binary 1:1 (p. 16, Fig. 25):** Embed one entity as a nested subdocument (`EMBED_ONE`); `0` minimum cardinality → `required: false`. *Ambiguity:* Text says "larger document", Fig. 25 embeds `(1,1)` (`practical side`, spelled `"PraticaleSide"` in the JSON example) into `(0,1)` (`Module`).
3. **R3 — Binary 1:N, isolated "one" side (p. 17, Fig. 26):** When the referenced ("one") entity participates in **no other relation**, embed an array of child documents inside the parent collection (`EMBED_MANY`, 1 collection total).
4. **R4 — Binary 1:N, connected "one" side (p. 17, Fig. 27):** When the referenced ("one") entity participates in **another relation**, produce **two collections**: (a) parent collection embedding the child array (identical to Fig. 26), AND (b) separate child collection (`Module.json` in Fig. 27) storing a reference to the parent (`DUPLICATED_EMBEDDING`). *(Prose typo references "second" rule instead of third and slips by saying "entity on the one side" for the Merise `(1,1)` child `Module`; Fig. 27 image confirms this 2-collection duplicated layout, with minor typo `"p6"` for `"p1"`.)*
5. **R5 — Reflexive / Self-Referencing Binary (p. 17):** Delegates to binary rules `R1`–`R4` by cardinality. *Adaptation:* Infinite recursive embedding is infeasible, so self-references map to `REFERENCE`.
6. **R6 — Non-Binary (≥3-ary) (pp. 17–18, Fig. 28):** Create an independent `ASSOCIATION_COLLECTION` storing association attributes plus FK references to all participating entity collections.

## 3. Additional Elements & Semantic Pane

- **Primary Keys (p. 12, Fig. 19):** Retain MongoDB `_id` and store relational PK as separate unique/not-null/indexed field(s).
- **Constraints (pp. 11–12, Figs. 13–18):** `DEFAULT`, `UNIQUE`, `NOT NULL`, `CHECK` (interval, list, regex) mapped to Mongoose schema validators (approximated in this project via `$jsonSchema` / unique index / app-layer contract).
- **Indexes (p. 18, Figs. 29–31):** Single unique and compound ordered indexes via `createIndex`.
- **Triggers, Views, Joins (pp. 19–21, Figs. 32–37):** Documented conceptually as Node.js validators, `createView` pipelines, and iterative restriction join scripts; deferred to later migration/MQL phases (`OUT_OF_SCOPE` for structural baseline `B1`).

See **base_paper_rule_matrix.json** (`artifacts/research/base_paper_rule_matrix.json`, generated on full local pipeline run) and **base_paper_reconstruction_limitations.md** (`artifacts/research/base_paper_reconstruction_limitations.md`, generated on full local pipeline run) for full traceability.
