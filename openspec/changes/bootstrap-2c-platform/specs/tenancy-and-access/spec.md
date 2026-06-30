## ADDED Requirements

### Requirement: Dual entry paths sharing one wallet

The platform SHALL support two coexisting entry paths: code-free SaaS registration (creating a formal account) and experience-code trial entry (creating a trial session with lead capture). Both MUST provision a `TokenWallet` of the same shape; they differ only in funding source.

#### Scenario: SaaS registration creates account and wallet

- **WHEN** a customer registers without a code
- **THEN** a SaaS account is created with a top-up-funded token wallet

#### Scenario: Experience-code entry creates trial session with lead capture

- **WHEN** a customer enters a valid experience code
- **THEN** a trial session is created, a lead (e.g. phone/organization) is captured, and the session is bound to the code's granted token wallet

### Requirement: Roles and tenant isolation

The platform SHALL enforce roles (医保局 / 医疗机构 / 内部员工) and isolate tenants so that one customer cannot access another's tasks or results. Internal-only surfaces, such as the demo console that generates experience codes, MUST be restricted to the 内部员工 role.

#### Scenario: Cross-tenant access is denied

- **WHEN** customer A requests a task or result belonging to customer B
- **THEN** the request is denied; results are scoped to the owning principal

#### Scenario: Demo console is internal-only

- **WHEN** a non-内部员工 principal attempts to open the demo console or generate an experience code
- **THEN** access is denied
