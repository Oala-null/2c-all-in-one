## Context

平台用 `EngineAdapter` 6 方法契约接入 Javert（规则审核）与 reconfirm（DRG 编码反查），所有引擎输出经 `normalize()` 归一成 `UnifiedFinding` 三档疑点，再由前端 `FindingCard` 统一渲染。该抽象服务于疑点价值费计价，但对两个旗舰引擎造成两个问题：

1. **Javert 原生输出被压平**：`_result_payload`（run_id/verdict/confidence/reasoning/evidence/tool_calls/model/...）经 `normalize_javert` 后只剩模板化 summary + reasoning + evidence，tool_calls/CLEAN 全丢，用户看不懂。
2. **reconfirm 被接反**：API 设计是"接收已填 1 诊断 + N 手术 → 返回逐条 ACCEPT/REJECT 的 `review`"。但 `ReconfirmAdapter.build_request` 传 `recommendations:{}`（空盲评），`normalize_reconfirm` 改用 AI 盲评 `phase1_independent` 与 `current_filing` 求差集产疑点——在"首页即 GT"场景下，AI 自身偏差被误报成"首页疑点"。

约束：全中文开发；BFF 连 142 MSSQL（CLAUDE.md 红线：布尔过滤 `== True`、JSON 列语法、sqlite 测试抓不到 MSSQL 差异、改完真起服务真请求验证）；`base.py` 6 方法契约不破；登录/钱包/订单/SSE 任务流零回归。

## Goals / Non-Goals

**Goals:**
- 前端按引擎展示原生输出（Javert 审核明细表 / reconfirm 编码复核报告），`UnifiedFinding` 退为计价 + 汇总索引。
- reconfirm 翻转为 review 复核模式（首页码作 recommendations），消费 `review`，删盲评 diff，纯 token 计价，demo 收敛到 3 个有 GT 患者。
- 修复 `/api/audit/run-batch` 404（部署轨道）。

**Non-Goals:**
- 不改 Javert/reconfirm 引擎本身的判定逻辑或 API schema（两端契约已就绪）。
- 不重做计价模型公式（仅调 reconfirm 档位为纯算力费）。
- 不为缺 GT 患者造首页数据；不引入新的 Ingestion 流程。
- 不改 grouping 引擎与现有 `FindingCard` 渲染路径。

## Decisions

### D1：原生结果放任务级 `native_result`，不复用 per-finding `trace`
新增 `app_task.native_result`（JSON），落整段引擎原生输出；离线路径复用已存在的 `PrecomputeResult.raw`。
- **为什么**：Javert 原生输出是"整批含 CLEAN 的结果集"，挂不到任意单条疑点上；且我们要丢 CLEAN，根本没有对应 finding 可挂。reconfirm 报告是"1 诊 + N 术"一份文档，也是任务级。整个方案的核心就是"`UnifiedFinding` 降级、原生当展示主体"——把原生塞回正在降级的 finding 里逻辑拧巴。
- **备选**：复用 `UnifiedFinding.trace`（per-finding，已存在、前端类型已有、零迁移）。否决：粒度不匹配，且承载不了"没产疑点的规则/整份报告"。`trace` 留给单条疑点钻取的次要用途。

### D2：前端按 `engine_id` 分流，而非统一组件加分支
`TaskDetailPage` 依 `engine_id` 选组件：`javert`→`JavertResultPanel`、`drg_reconfirm`→`ReconfirmReportPanel`、default→现有 `FindingCard`。
- **为什么**：两种原生结构差异大（审核明细 vs 复核报告），强行塞一个组件会比分流更复杂；default 回退保证 grouping 等不受影响、可增量上线。

### D3：reconfirm 复核模式——首页码作 recommendations + current_filing 作审计回显
`build_request` 把 `current_filing` 的主诊断 + 手术映射成 `Recommendations`（CodeEntry），并把 `current_filing` 原样作 API 的审计回显字段。`normalize` 改为读 `review` 产报告，删 phase1-vs-filing diff。
- **为什么**：精确匹配 API 本意（docstring：接收推荐返回 review）。review 经短路（identical/contained → ACCEPT）或挑战器（读文书裁决）给出**有据**的 ACCEPT/REJECT，取代盲评的"不一样就报警"。
- **备选**：保留盲评 diff 作补充。否决：用户明确指出它在 GT 场景误导，且与 review 重复。

### D4：reconfirm 纯 token 计价
`app_pricing_catalog` 的 reconfirm 档位去掉疑点价值费（vconf/vrev/vinfo=0），只留算力费（token markup）。`count_units` 维持按盲评单次 token 估算。
- **为什么**：当前 review 准确率未保证，按疑点收费不稳妥；token 计价对用户透明、对平台无争议。

### D5：Javert 面板不展示 CLEAN（仅前端，不改判定）
`normalize_javert` 现状已丢 CLEAN，无需改。`native_result` 仍落全量（含 CLEAN，便于审计/未来复用），但前端面板只渲染非 CLEAN。
- **为什么**：准确率未保证时，"我们查了这条是干净的"是负债（多展示多错）。落库保全量、展示做减法，两全。

### D6：404 修复属部署轨道，与代码改造解耦
本地 Javert 代码已含 `/api/audit/run-batch`（`routes_audit.py:186`，router 已挂 `/api/audit`）。生产 62:8090 是 systemd 纳管的旧构建。修复 = 推当前构建 + `systemctl restart javert-web`，BFF 不动。
- **为什么**：纯运维动作，无代码耦合，可独立排期；放进同一 change 仅为收口追踪。

## Risks / Trade-offs

- **[MSSQL 加列迁移踩红线]** `app_task.native_result` JSON 列 + 布尔/语法差异 sqlite 测不出 → 用 `sqlcmd` 在 142 独立复核 DDL；BFF 改完真连 142 起服务发真请求验证（非 sqlite/mock）。
- **[reconfirm 复核冷缓存慢]** 盲评含 note_diagnosis 长尾达 ~6 分钟，L2 命中后 ~28s → 维持 `BFF_ENGINE_TIMEOUT≥900`；前端任务 SSE 进度文案兜住等待体验。
- **[review 模式输出少疑点]** GT 正确时全 ACCEPT、"无疑点"，与用户对"审核出东西"的期待有落差 → 报告框架明确定位为"AI 编码复核/背书"，ACCEPT 也是产物；纯 token 计价规避"没疑点白扣费"争议。
- **[demo 仅 3 患者可跑 reconfirm]** 覆盖收窄 → 菜单层显式过滤；生产环境 recommendations 由真实 case 输入带入，GT 天然存在，非架构缺口。
- **[404 部署是生产动作]** 重启对外服务、需 SSH 62 → 出 explore/确认后由用户授权执行；按 runbook `Javert/docs/deployment_192_62.md` 走，保留回滚（旧构建可重启回退）。
- **[前端旧任务无 native_result]** 历史任务字段为空 → 分流组件对空值回退 `FindingCard`，不报错。

## Migration Plan

1. **DB**：142 上幂等加 `app_task.native_result`（JSON/NVARCHAR(MAX)）；`sqlcmd` 复核。
2. **BFF**：models + TaskView 透传 native_result；reconfirm 适配器翻转（build_request/normalize/menu_schema/meta）；normalizers 删盲评 diff、加 review→报告；pricing 改 reconfirm 档位；seed/fixtures 收敛白名单 + 补 `mock_review`。连 142 起服务真请求验证（J66252 reconfirm 出全 ACCEPT 报告、Javert 任务出非 CLEAN 明细 + native_result）。
3. **前端**：types 增字段；TaskDetailPage 分流 + 两个原生面板组件；`npx tsc -b && npm run build`。
4. **Ops（解耦）**：部署 Javert run-batch 到 62:8090 + 重启，`curl --max-time` 验证不再 404。
5. **回滚**：DB 列可保留（前端容空）；BFF/前端按提交回退；Javert 重启回旧构建。

## Open Questions

- `native_result` 列类型在 142 用 `NVARCHAR(MAX)` 存 JSON 字符串，还是依赖 MSSQL JSON 函数？倾向前者（与现有 JSON 列一致、规避函数兼容坑），落地时按 `app_demo_patient.current_filing` 既有做法对齐。
- 404 部署的执行方式：用户 `! ssh admin2@192.168.31.62 ...` 自助，还是授权我驱动——出 explore 模式后确认。
