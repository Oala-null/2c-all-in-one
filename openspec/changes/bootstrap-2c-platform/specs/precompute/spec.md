## ADDED Requirements

### Requirement: Offline precompute of demo results

The platform SHALL precompute, offline, the audit of every (demo patient × menu rule) pair for Javert and the blind read for every demo patient for Reconfirm, storing for each the originating engine result, its captured `cost_tokens`, and the derived `UnifiedFinding`. This precompute is the only GPU-consuming step and runs as a one-time (re-runnable) batch.

#### Scenario: Javert precompute stores per-rule results with cost

- **WHEN** the precompute batch runs for 10 demo patients across the 119-rule curated menu
- **THEN** it produces up to 1190 stored single-rule records, each with its `AuditResult`, captured `cost_tokens`, and `UnifiedFinding`

#### Scenario: Reconfirm blind read is precomputed per patient

- **WHEN** the precompute batch runs reconfirm for the demo patients
- **THEN** each patient's `phase1_independent` blind read and its `cost_tokens` are stored

### Requirement: Runtime assembly with zero GPU

Because Javert audits each rule independently, a point-menu subset's result SHALL be the assembly of the corresponding precomputed per-rule findings, filtered to `verdict ∈ {confirmed_issue, needs_review}`. The runtime path MUST NOT invoke the GPU.

#### Scenario: Point-menu request is assembled, not recomputed

- **WHEN** a holder selects rules `[R191, R161, R141]` on a precomputed demo patient
- **THEN** the platform returns the three precomputed findings (after dropping any CLEAN) in milliseconds with no LLM/GPU call

#### Scenario: Only menu rules are selectable in v1

- **WHEN** a holder attempts to select a rule that is not in the precomputed curated menu
- **THEN** v1 does not offer that rule as selectable (no live fallback run in v1)

### Requirement: Curation gate via precompute

The precompute run SHALL double as the rule validation gate: a rule enters the customer-facing menu only if it fires cleanly and correctly on the demo patients during precompute, at which point it is re-tagged `validated` in Javert. Rules that misfire or never hit MUST be withheld from the menu.

#### Scenario: Clean-firing rules are promoted to the menu

- **WHEN** precompute results are reviewed and rule R191 cleanly and correctly produces a `confirmed_issue` on a demo patient
- **THEN** R191 is added to the menu and re-tagged `validated`; a rule that produced a misfire is withheld from the menu
