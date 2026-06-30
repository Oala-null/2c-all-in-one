## ADDED Requirements

### Requirement: Engine-agnostic UnifiedFinding schema

The platform SHALL define a single engine-agnostic `UnifiedFinding` structure that every engine's `normalize()` maps into. Each finding MUST carry: `engine`, `finding_id`, `patient_id`, `verdict` (one of the three tiers `confirmed_issue` / `needs_review` / `info`), `confidence`, `rule` (id/name/category, may be null for ruleless engines), `summary`, `reasoning`, `evidence[]`, `cost_tokens`, and `raw_ref` (a pointer back to the originating engine record). The C-end UI MUST render badges, filters, and cross-engine statistics solely from these three tiers.

#### Scenario: Javert VIOLATION maps to confirmed_issue

- **WHEN** the Javert normalizer processes an `AuditResult` with `verdict == "VIOLATION"`
- **THEN** it emits a `UnifiedFinding` with `verdict == "confirmed_issue"`, carrying the rule id/name, the `reasoning`, and the fee/note `evidence[]`

#### Scenario: Javert INCONCLUSIVE maps to needs_review and CLEAN is dropped

- **WHEN** the Javert normalizer processes results with verdicts `VIOLATION`, `INCONCLUSIVE`, and `CLEAN`
- **THEN** only `confirmed_issue` and `needs_review` findings are surfaced; `CLEAN` produces no finding (retained only in aggregate counts)

#### Scenario: Every finding carries cost_tokens and raw_ref

- **WHEN** any finding is produced by any engine normalizer
- **THEN** it has a non-null `cost_tokens` (for metering) and a `raw_ref` resolving to the originating engine record (for audit/defense)

### Requirement: Reconfirm derived findings via diff

Because the reconfirm engine ignores `current_filing` in its own judgment, the platform Normalizer SHALL derive findings by diffing the patient's `current_filing` against the engine's `phase1_independent` blind read. A divergence MUST become a `needs_review` finding; agreement MUST NOT produce a `confirmed_issue`.

#### Scenario: Coding divergence becomes needs_review

- **WHEN** `current_filing.main_diagnosis = C73` but `phase1_independent.main_diagnosis = E05`
- **THEN** the normalizer emits a `needs_review` finding describing the coding divergence with both codes and the blind-read reasoning as evidence

#### Scenario: No divergence yields no issue

- **WHEN** `current_filing` and `phase1_independent` agree on diagnosis and surgeries
- **THEN** no `confirmed_issue` or `needs_review` finding is produced for that comparison
