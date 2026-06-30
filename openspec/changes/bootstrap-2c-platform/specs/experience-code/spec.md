## ADDED Requirements

### Requirement: Experience code binds customer, quota, expiry, and access scope

An experience code SHALL bind to a customer and carry a token quota, an expiry, and an access scope (the set of allowed `engine id`s and a patient whitelist). The code MUST NOT freeze a specific rule selection — point-menu rule selection is a per-task action performed after entry. An experience code MAY optionally carry a `preset_menu` that an internal staff member pre-configures as a first-screen demo.

#### Scenario: Code binds scope, not a frozen menu

- **WHEN** an internal staff member generates a code with `scope = {engines: [javert, drg_reconfirm], patient_whitelist: [J66252, K03341]}`, quota, and expiry
- **THEN** the holder may, after entry, freely select either engine and any rule subset on those whitelisted patients, all constrained by the shared token quota

#### Scenario: Optional preset menu drives a first-screen demo

- **WHEN** a code carries a `preset_menu` (e.g. Javert rules `[R191,R161]` on `J66252`)
- **THEN** entering the code lands on that pre-configured task as the first screen, while still allowing the holder to start other in-scope tasks

### Requirement: Experience code lifecycle state machine

An experience code SHALL move through the states 未激活 → 体验中 → 已用完 / 已过期 → 已转化. Validation MUST gate access on these states and on the code's scope.

#### Scenario: Expired code is rejected

- **WHEN** a holder enters a code whose expiry has passed
- **THEN** access is denied with an "已过期" status and no task can be created

#### Scenario: Out-of-scope engine or patient is rejected

- **WHEN** a holder attempts a task on an engine or patient not present in the code's scope
- **THEN** the request is rejected as out-of-scope before any engine is invoked

#### Scenario: Quota exhaustion transitions to 已用完

- **WHEN** a code's token quota reaches zero during a task
- **THEN** the code transitions to "已用完" and subsequent task submissions are blocked
