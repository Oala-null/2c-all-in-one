## ADDED Requirements

### Requirement: Engine adapter contract

The platform SHALL define an `EngineAdapter` contract exposing exactly six methods — `meta()`, `menu_schema()`, `build_request(task_config)`, `run(patient_id, request, on_progress)`, `normalize(raw, context)`, and `count_units(task_config)`. Onboarding a new company product as an engine MUST require only implementing this contract and registering it; no other platform component (frontend, experience-code, token-wallet, normalizer pipeline) may need modification.

#### Scenario: Registering a new engine requires only an adapter

- **WHEN** a developer adds a new adapter implementing the six contract methods and registers it under a unique `engine id`
- **THEN** the engine appears in the engine market and is selectable in the task wizard without any change to auth, experience-code, token-wallet, or task-orchestration code

#### Scenario: menu_schema drives the frontend task wizard form

- **WHEN** the frontend renders the task wizard configuration step for a given engine
- **THEN** it builds the form purely from that engine's `menu_schema()` output (Javert → a grouped rule multi-select tree; Reconfirm → patient selection only with no extra config), using one shared schema-driven renderer rather than per-engine hardcoded forms

#### Scenario: Unknown engine id is rejected

- **WHEN** a request references an `engine id` not present in the registry
- **THEN** the registry raises a not-found error and the task is not created

### Requirement: Javert engine adapter

The platform SHALL provide a Javert adapter whose `menu_schema()` exposes the curated rule menu, whose `run()` invokes Javert `POST /run-batch` with the selected rule subset (relaying SSE progress), and whose `count_units()` returns the sum of `cost_tokens` across the selected rules.

#### Scenario: Point-menu rule subset is passed to /run-batch

- **WHEN** a task selects Javert with rules `[R191, R161, R141]` for patient `J66252`
- **THEN** the adapter's `build_request()` produces `{rules: ["R191","R161","R141"]}` and `run()` targets `POST /run-batch` for `J66252` with exactly those three rules

#### Scenario: count_units sums per-rule token cost

- **WHEN** `count_units()` is called for a 3-rule Javert task whose precomputed results carry `cost_tokens` of 1200, 800, and 1500
- **THEN** it returns 3500

### Requirement: Reconfirm engine adapter

The platform SHALL provide a DRG-Reconfirm adapter whose `menu_schema()` is patient-selection-only, whose `run()` calls `POST /api/drg-reconfirm` with an empty `recommendations` object to obtain the `phase1_independent` blind read, and whose `count_units()` returns the single blind-read `cost_tokens`.

#### Scenario: Empty recommendations trigger blind read

- **WHEN** a reconfirm task runs for a patient
- **THEN** the adapter posts `{patient_id, recommendations: {}}` and consumes the `phase1_independent` field of the response (AI independent coding)

#### Scenario: Reconfirm task counts as a single unit

- **WHEN** `count_units()` is called for any reconfirm task
- **THEN** it returns the cost of one blind-read invocation (one unit), independent of how many codes the blind read produces
