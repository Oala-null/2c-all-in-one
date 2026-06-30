## ADDED Requirements

### Requirement: reconfirm 以已填首页码作推荐调用（review 复核模式）
drg_reconfirm 适配器 SHALL 把病案首页 `current_filing` 的已填码（主诊断 + 手术集合）作为 `recommendations` 传入 reconfirm API，MUST NOT 再传空推荐 `{}`。`current_filing` 同时作为审计回显字段传入。

#### Scenario: 构造复核请求
- **WHEN** 用户对某有 GT 的患者发起 drg_reconfirm 任务
- **THEN** 适配器构造的请求中 `recommendations.main_diagnosis` 与 `recommendations.surgeries` 等于该患者 `current_filing` 的已填码，而非空对象

#### Scenario: 缺首页码时拒绝发起
- **WHEN** 某患者 `current_filing` 为空
- **THEN** 该患者不出现在 reconfirm 菜单中，任务无法对其发起（见菜单范围需求）

### Requirement: 产出编码复核报告
reconfirm 任务 SHALL 基于 API 返回的 `review` 产出编码复核报告：逐条展示主诊断 + 各手术的 ACCEPT/REJECT 裁决、`note_based_reasoning` 与 `evidence_chain`。REJECT 条目 SHALL 高亮为需关注项。

#### Scenario: GT 正确时全 ACCEPT
- **WHEN** 患者首页码与文书一致，review 逐条 ACCEPT
- **THEN** 报告展示逐条 ACCEPT（"AI 复核：均有文书支持"），不产生误导性的"编码差异疑点"

#### Scenario: 某条编码与文书冲突
- **WHEN** review 中某 slot 判 REJECT 并给出文书依据
- **THEN** 报告高亮该条为需关注项，并展示其 `note_based_reasoning` 与证据链

### Requirement: 移除盲评 diff 逻辑
平台 SHALL 移除 `normalize_reconfirm` 中"AI 盲评 `phase1_independent` 与 `current_filing` 求差集产疑点"的逻辑，MUST NOT 再把 AI 盲评与首页的不一致当作疑点上报。

#### Scenario: 盲评不一致不再误报
- **WHEN** AI 盲评 `phase1_independent` 与正确的首页 GT 不一致（AI 自身偏差）
- **THEN** 平台不产生"主诊断/手术编码差异疑点"，以 review 裁决为准

### Requirement: reconfirm 纯按 token 计价
reconfirm 任务 SHALL 只计算力费（基于 output token），MUST NOT 把 review 的 REJECT 计入疑点价值费。

#### Scenario: REJECT 不增疑点价值费
- **WHEN** 一次 reconfirm 复核产出若干 REJECT
- **THEN** 该任务扣减只含算力费，疑点价值费为 0

### Requirement: demo 菜单范围收敛到有 GT 的患者
reconfirm 菜单的病案下拉 SHALL 只列出 `current_filing` 含已填码的患者（demo 下为 J66252 / K03341 / J18906）。

#### Scenario: 菜单只列有 GT 患者
- **WHEN** 前端拉取 reconfirm 的 menu_schema
- **THEN** 病案下拉只含有 GT 的患者，缺 GT 患者不出现
