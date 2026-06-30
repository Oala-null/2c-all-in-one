## ADDED Requirements

### Requirement: Token wallet metering by recorded cost_tokens

Billing SHALL be measured in output tokens. Each precomputed result MUST carry a `cost_tokens` cost tag captured at precompute time. When a customer consumes a finding (assembled from precomputed results), the platform MUST deduct that finding's `cost_tokens` from the principal's token wallet. SaaS accounts and experience codes MUST share the same wallet primitive, differing only in funding source (top-up vs. grant).

#### Scenario: Consuming a precomputed finding deducts its recorded cost

- **WHEN** a holder runs a Javert point-menu task assembling findings whose recorded `cost_tokens` sum to 3500
- **THEN** 3500 tokens are deducted from the bound wallet, regardless of the fact that no LLM ran at request time

#### Scenario: Insufficient balance blocks the task

- **WHEN** a task's projected `count_units()` exceeds the wallet's remaining balance
- **THEN** the task is rejected before execution and the wallet is not partially charged

#### Scenario: Account and code use the same wallet primitive

- **WHEN** the same metering code path charges a SaaS account and an experience code
- **THEN** both deduct from a `TokenWallet` of identical shape; only the funding source differs

### Requirement: Credits display abstraction

The customer-facing UI SHALL present balance as credits (1 credit = N tokens, with N configurable), not raw token counts.

#### Scenario: Balance is shown as credits

- **WHEN** the top bar or quota page renders remaining balance for a non-technical customer
- **THEN** it shows credits derived from the underlying token balance via the configured ratio, not a raw token number
