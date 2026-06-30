## Why

平台把 Javert 和 reconfirm 两个引擎的丰富原生输出，统一塞进一个 `UnifiedFinding` 三档疑点卡片来展示。结果是：用户看不到 Javert 的原始审核 JSON（reasoning / 证据 / tool_calls 全被压平），"看得十分 confused"。更严重的是 reconfirm 被**接反了**——它本是"给已填 ADRG 打分"的复核器（API 返回逐条 ACCEPT/REJECT 的 `review`），却被 BFF 用空推荐 `recommendations:{}` 调成盲评，再拿 AI 盲评结果 diff 病案首页 GT。在 demo 这种"首页就是正确答案"的场景下，这会把 AI 自己看走眼当成"首页有疑点"上报，逻辑颠倒、毫无价值。

## What Changes

- **引擎原生输出落库 + 透传**：`run()` 收集的引擎原始结果（Javert 每条 result 事件 / reconfirm 完整 review 响应）落到任务级 `native_result`，由 TaskView 暴露给前端。`UnifiedFinding` 从"展示主体"**降级为计价 + 汇总索引**（仍驱动算力费/疑点价值费与徽章计数）。
- **前端按引擎分流渲染原生面板**：`TaskDetailPage` 依 `engine_id` 分流——Javert → 审核明细表（规则/判定/置信度/reasoning/证据/tool_calls），drg_reconfirm → 编码复核报告表（逐条 ACCEPT/REJECT），其余引擎沿用现有 `FindingCard`。
- **Javert 面板不展示 CLEAN**：当前准确率未保证，"多展示多错"，只渲染 VIOLATION/INCONCLUSIVE（现状 `normalize_javert` 已丢 CLEAN，无需改判定，仅前端不补全 CLEAN 行）。
- **BREAKING（内部契约）reconfirm 翻转为 review 复核模式**：`build_request` 改为把病案首页已填码当 `recommendations` 喂入（非 `{}`），消费 API 返回的 `review`，**删除** `normalize_reconfirm` 里 phase1-vs-filing 的盲评 diff 逻辑。定位重塑为"AI 编码复核报告"。
- **reconfirm 纯按 token 计价**：只收算力费，REJECT 不计入疑点价值费。
- **reconfirm demo 范围收敛到有真 GT 的 3 个患者**（J66252 / K03341 / J18906）；菜单下拉只列这 3 个，不为缺 GT 患者造假数据。
- **（Ops，非本仓代码）部署修复 404**：生产 Javert@62:8090 缺 `/api/audit/run-batch`（本地代码已有，systemd 纳管的旧构建未含）。需推送当前 Javert 构建并重启 `javert-web`。

## Capabilities

### New Capabilities
- `engine-native-result`: 引擎原生输出的落库、透传与按引擎分流的原生面板渲染；`UnifiedFinding` 降级为计价/汇总索引；Javert 审核明细只展示非 CLEAN。
- `reconfirm-coding-review`: reconfirm 由盲评-diff 翻转为 review 复核模式（首页码作 recommendations）、产出编码复核报告、纯 token 计价、demo 范围收敛到有 GT 的患者。

### Modified Capabilities
<!-- 无既有 spec（首次 init），不涉及既有需求修改 -->

## Impact

- **BFF**（`../2c平台原型/bff/`）：
  - `app/engines/reconfirm.py`（build_request / run / normalize / menu_schema / meta）
  - `app/engines/normalizers.py`（删 `normalize_reconfirm` 盲评 diff，新增 review→报告映射）
  - `app/models.py` + 142 `app_task` 表：新增 `native_result`（JSON 列）；复用 `PrecomputeResult.raw`（离线路径）
  - 任务编排 / TaskView schema：透传 `native_result`
  - 定价：`app_pricing_catalog` reconfirm 档位（去疑点价值费，仅算力费）
  - seed / fixtures：reconfirm 菜单白名单收敛到 3 患者；`mock_data` 补 `mock_review` 快照
- **前端**（`app/`）：`src/pages/TaskDetailPage.tsx` 分流渲染 + 新增 Javert / reconfirm 原生面板组件；`src/types/api.ts` 增 `native_result` 字段
- **数据库（142 MSSQL）**：`app_task` 加列需迁移；注意 CLAUDE.md 红线（布尔过滤 `== True`、JSON 列语法、真连 142 复核）
- **Ops**：Javert@192.168.31.62:8090 部署含 run-batch 的构建并重启（systemd `javert-web`，runbook `Javert/docs/deployment_192_62.md`）
- **不受影响**：Javert 适配器判定逻辑、grouping 引擎、登录/钱包/订单/SSE 任务流、`base.py` 6 方法适配器契约
