# Benchmark Limitations & Scope Boundaries (Phase 8)

See also [threats_to_validity.md](../artifacts/selected_results/benchmark/threats_to_validity.md).

## Key Scope & Measurement Limitations

1. **Single-Host Non-Isolated Environment:** Shared Windows 11 Home laptop (`15.71 GB` total RAM, `i5-12450HX`) without bare-metal isolation. OS background scheduling and laptop thermal management can affect latency variance.
2. **Controlled Warm Cache Only:** Primary measurements reflect deterministic warm-cache priming; cold-cache performance is not claimed.
3. **Standalone MongoDB Semantics:** Single-node MongoDB `8.0.40` lacks cross-document ACID transactions. Application-layer FK/trigger/`DUPLICATED_EMBEDDING` maintenance is timed inside logical writes, while MySQL `8.4.13` provides native InnoDB ACID transactions.
4. **Reduced TPC-H-Derived Scale Factors:** Experiments cover `SF 0.01` (`86,805` rows) and `SF 0.1` (`866,602` rows). These are **not** official TPC-H benchmarks and do not justify asymptotic scaling claims.
5. **Reused Equivalent `B2`/`B4` Deployments:** Under `UNIFORM_STRUCTURAL_AND_FK_POLICY_V1`, `B2` and `B4` share identical physical document representations, index sets, and `$jsonSchema` validators across all 4 canonical datasets.
6. **`B3` Excluded as Structurally Infeasible:** `B3` remains `INFEASIBLE` (`NOT_APPLICABLE`) under the strict single-owner acyclic all-embedded convention.
7. **Internal Write Amplification Unavailable:** Recorded `physical_document_mutations` reflect application-level MongoDB document writes, not internal WiredTiger page/journal/OS write amplification.
8. **Small Migration & Tail Samples:** `n = 3` migration repetitions provide descriptive variability only; `p99` estimates from `n = 10` primary blocks are explicitly flagged unstable (`p99_stable = false`).
9. **Post-Interim Resource-Scoped Amendment (`PHASE8_PROTOCOL_V1_1_RESOURCE_SCOPED`):** Original `240`-trial full-schedule secondary MongoDB runs were replaced after interim runtime observations with `144` `BOUNDED_FITTING_EXPLORATORY` `60`-op prefix trials (`n = 3` reps, `<= 12`-op deterministic primer). Prefixes do not fully represent complete workload distributions or rare templates, and `n = 3` supports descriptive reporting only. The primary `120`-trial held-out experiment remains 100% unchanged.
10. **Phase 9/10 Boundary:** Workload-drift detection, adaptive re-decision, break-even analysis, and manuscript drafting belong strictly to Phases 9 and 10.
