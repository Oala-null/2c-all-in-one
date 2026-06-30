## ADDED Requirements

### Requirement: Asynchronous task lifecycle

The platform SHALL model every engine invocation as an asynchronous task moving through 待运行 → 运行中 → 已完成 / 失败, backed by a lightweight DB job table and a worker pool whose concurrency is bounded to the GPU's capacity. No external message queue (Redis/Celery) is required. Tasks whose results are already precomputed MUST bypass the worker queue and return via direct assembly.

#### Scenario: Precomputed task bypasses the worker queue

- **WHEN** a task targets a precomputed (demo patient × menu rule) selection
- **THEN** the task is satisfied by direct assembly of precomputed findings and never enters the worker pool

#### Scenario: Worker pool bounds concurrency to GPU capacity

- **WHEN** more live-run tasks are submitted than the configured concurrency limit
- **THEN** excess tasks queue in the DB job table and run as workers free up, rather than overloading the shared GPU

### Requirement: SSE progress stream

The platform SHALL expose task progress over Server-Sent Events. A subscribing client MUST receive progress updates and, on completion, the final `UnifiedFinding[]` for the task.

#### Scenario: Client receives progress and final findings

- **WHEN** a client subscribes to a task's SSE stream
- **THEN** it receives incremental progress events followed by a terminal event carrying the task's `UnifiedFinding[]` (or a failure event on error)
