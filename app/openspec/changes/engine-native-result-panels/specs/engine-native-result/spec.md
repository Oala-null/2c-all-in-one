## ADDED Requirements

### Requirement: 引擎原生输出落库
平台 SHALL 把引擎 `run()` 返回的原始结果以任务级 `native_result`（JSON）持久化，且 MUST 保留引擎原生结构（不被 `UnifiedFinding` 归一化覆盖）。Live 路径写 `app_task.native_result`；离线预计算路径复用 `PrecomputeResult.raw`。

#### Scenario: Javert 任务落原生审核结果
- **WHEN** 一个 Javert 任务跑完，收集到多条 result 事件（含 verdict / reasoning / evidence / tool_calls）
- **THEN** 平台把这批原始 result（含被判 CLEAN 的条目）整体写入该任务的 `native_result`，字段结构与 Javert `/api/audit/run-batch` 的 result 事件一致

#### Scenario: reconfirm 任务落原生复核响应
- **WHEN** 一个 drg_reconfirm 任务跑完，拿到 API 的 `review` + `phase1_independent` 完整响应
- **THEN** 平台把该响应原样写入 `native_result`，不丢弃 `review` 字段

### Requirement: TaskView 暴露原生结果
任务详情 API/TaskView SHALL 把 `native_result` 透传给前端；当任务无原生结果（如旧任务）时 MUST 返回空值而非报错。

#### Scenario: 前端拉取任务详情
- **WHEN** 前端请求某任务详情
- **THEN** 响应包含 `native_result` 字段（有则为引擎原生 JSON，无则为 null/空）

### Requirement: UnifiedFinding 降级为计价与汇总索引
`UnifiedFinding` SHALL 不再作为前端展示主体，但 MUST 继续产出以驱动算力费/疑点价值费计价与 `summary_counts` 徽章。

#### Scenario: 计价与徽章不受展示改造影响
- **WHEN** 引擎结果归一为 `UnifiedFinding` 后任务完成
- **THEN** 钱包扣减与三档徽章计数仍按既有规则正确产生，与是否渲染原生面板无关

### Requirement: 前端按引擎分流渲染原生面板
前端 SHALL 依任务 `engine_id` 选择渲染组件：`javert` → 审核明细表；`drg_reconfirm` → 编码复核报告表；其余 → 现有 `FindingCard`。

#### Scenario: Javert 任务渲染审核明细表
- **WHEN** 用户打开一个 javert 任务详情
- **THEN** 页面以审核明细表展示原生结果（规则 / 判定 / 置信度 / reasoning / 证据 / tool_calls），而非归一疑点卡片

#### Scenario: 未知/默认引擎回退
- **WHEN** 任务的 `engine_id` 无专属原生面板（如 dip_grouping）
- **THEN** 页面回退到现有 `FindingCard` 渲染，不报错

### Requirement: Javert 审核明细不展示 CLEAN
Javert 审核明细面板 SHALL 只展示 VIOLATION/INCONCLUSIVE 条目，MUST NOT 展示 CLEAN 条目。

#### Scenario: 含 CLEAN 的批量审核
- **WHEN** 一个 Javert 任务的原生结果里既有违规/待核条目，也有 CLEAN 条目
- **THEN** 面板只渲染违规/待核条目，CLEAN 条目不出现在展示中（即使其已落在 `native_result`）
