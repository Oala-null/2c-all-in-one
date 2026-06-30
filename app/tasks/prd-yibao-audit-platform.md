# PRD：医保智能审核平台（正向落地版 v1.0）

> 文档定位：这是**正向 PRD**，描述"目标系统应该长什么样、怎么落地"。
> 对照文件：`app/PRD.md` 是**逆向 PRD**（记录前端当前 Mock 的真实坏行为），本文件取代它作为开发依据。
> 一句话目标：把已有的 **Javert 规则审核引擎** + **zadig_agent（DRG Reconfirm）引擎** 整合进一个**可运行、有稳定支付结算逻辑、数据落 142 SQL Server zadig 库**的 2C SaaS 平台。

---

## 0. 已拍板决策（不再讨论，作为本 PRD 的前提）

| # | 决策点 | 选定方案 |
|---|---|---|
| D1 | 计价模型 | **混合**：前台用 RMB 充值买"积分包/套餐"，后台按 **token 算力 + Value-of-Information 价值** 结算 |
| D2 | 定价基准 | **分层混合**：基础算力费（按 output token）+ 疑点价值附加费（按确诊/待核档位） |
| D3 | 持久化 | **全量平台库迁到 142 SQL Server `zadig` 库**，平台表统一加 `app_` 前缀，与引擎自带表（`javert_*`、`drg_reconfirm_audit`）共库 |
| D4 | 支付 | **可插拔 Payment Provider**：现在用 Mock（可控成功/失败），预留微信/支付宝适配器 |

---

## 1. 概述 (Introduction/Overview)

**问题**：现在有三个能力很强但彼此割裂的资产——前端商城是漂亮的空壳（无后端、无真分析、无真支付），Javert 和 zadig_agent 是两个真实可用的医保审核引擎但各自为政、只有命令行/内网工作台。客户无法用一个统一的 2C 入口"自助买服务 → 上传病案 → 看审核结论 → 付费结算"。

**方案**：以已有的 **BFF**（`2c平台原型/bff/`，已含 3 个引擎适配器 + token 钱包 + 任务编排 + SSE）为中台，把 **app 前端**接到 BFF，把 **Javert / zadig_agent** 接到 BFF 的引擎适配器，把持久化从 SQLite 迁到 **142 zadig**，补齐**订单—支付—结算**闭环和**分层定价**，形成一个端到端可运行的平台。

**目标用户**：医疗机构编码/医保办人员（`yljg`）、医保局监管人员（`ybj`）、内部销售/实施人员（`internal`，可生成体验码）。

---

## 2. 目标 (Goals)

- **G1 跑通闭环**：用户能在前端完成「注册/体验码进入 → 选服务 → 充值/下单支付 → 创建审核任务 → 上传/选病案 → 实时看进度 → 看疑点结论 → 导出」全流程，全部走真实后端、真实引擎、真实落库。
- **G2 双引擎合璧**：Javert（费用合规/诊疗合理性，M1–M8 规则）与 zadig_agent（DRG 编码反查）都能被前端点单触发，结论统一成 `UnifiedFinding` 三档展示。
- **G3 稳定的支付结算**：订单/支付/退款有明确状态机，钱包扣减原子、可审计；支付 Provider 可插拔，Mock 与真网关切换不改业务代码。
- **G4 分层定价**：每个任务的费用 = 基础算力费（token）+ 疑点价值附加费（VoI），可配置、可对账。
- **G5 数据落 142**：平台所有持久化在 142 `zadig` 库（`app_` 前缀），与引擎审计表同库，支持跨引擎对账分析。
- **G6 可演示可上线**：本地一键起前后端 + 两引擎，`/api/health` 全绿；预计算命中可"零 GPU 秒出"，未命中走实跑队列。

---

## 3. 用户故事 (User Stories)

> 按 7 个 Epic 组织。每个故事尽量小到可在一次专注会话内实现。带 UI 的故事都要求用浏览器验证。

### Epic A — 数据层迁移到 142 zadig

#### US-A01：在 142 zadig 建平台表 schema
**描述**：作为开发者，我需要在 142 `zadig` 库建好 `app_*` 平台表，使平台持久化有单一真相源。
**验收标准**：
- [ ] 产出幂等建表脚本 `bff/scripts/sql/create_app_schema.sql`（用 `OBJECT_ID` 判断，可重复执行）
- [ ] 建表覆盖：`app_tenant`、`app_account`、`app_auth_session`、`app_wallet`、`app_wallet_txn`、`app_pricing_catalog`、`app_order`、`app_order_item`、`app_payment`、`app_auth_code`、`app_task`、`app_task_finding`、`app_precompute_result`、`app_lead`、`app_usage_settlement`
- [ ] 中文字段用 `NVARCHAR`；金额用 `DECIMAL(18,2)`；token/credit 用 `BIGINT`；时间用 `DATETIME2(3)` 默认 `SYSUTCDATETIME()`
- [ ] 关键索引建好（见 FR-3）
- [ ] 在 142 实际执行成功，`SELECT` 各表返回空结果集无报错

#### US-A02：BFF 持久化层从 SQLite 切到 SQL Server
**描述**：作为开发者，我要把 BFF 的 SQLAlchemy 连接从 SQLite 改为 142 MSSQL（pyodbc），保留 SQLite 作为本地离线开发回退。
**验收标准**：
- [ ] `BFF_DB_URL` 支持 `mssql+pyodbc://...zadig?driver=ODBC+Driver+17/18...`，从 `.env` 读取
- [ ] ORM models 字段与 US-A01 表结构一致（含 `app_` 表名映射）
- [ ] 提供 `BFF_DB_BACKEND=sqlite|mssql` 开关，Mac 无 ODBC 时回退 SQLite 仍能跑测试
- [ ] 原 SQLite 的原子扣减语义（条件 UPDATE）在 MSSQL 下等价生效（见 US-D03）
- [ ] BFF 既有 pytest 全绿（在 sqlite 后端）

#### US-A03：种子数据写入 142
**描述**：作为实施人员，我要把 demo 病案、规则菜单、内部员工、demo 体验码、定价目录种到 142，使平台开箱可演示。
**验收标准**：
- [ ] `seed.py` 可对 MSSQL 后端执行
- [ ] 种入 ≥6 个 demo 病案（J66252/J18906/K03341/J40485/K33745/J13365）
- [ ] 种入 `app_pricing_catalog` 默认定价（见 FR-6）
- [ ] 种入 1 个 `internal` 账户 + 1 个 demo 体验码
- [ ] 重复执行 seed 不产生重复行（幂等 upsert）

### Epic B — 鉴权与账户

#### US-B01：前端接入真实注册/体验码/登录
**描述**：作为用户，我要能真注册（免码 SaaS）或用体验码进入，会话用真实 bearer token，刷新不丢登录态。
**验收标准**：
- [ ] 前端新增 API client（`src/lib/api.ts`），统一注入 `Authorization: Bearer <token>`
- [ ] token 持久化到 `localStorage`，刷新后 `/api/auth/me` 自动恢复会话
- [ ] 登录/注册页调 `/api/auth/register`、`/api/auth/experience-code`，错误有可读提示（非"非空即过"）
- [ ] 登出清除 token 并跳 `/login`
- [ ] Typecheck/lint 通过
- [ ] 用浏览器验证：注册→进首页→刷新仍登录→登出

#### US-B02：角色与范围在前端生效
**描述**：作为体验码用户，我只能看到授权范围内的引擎和病案；作为内部员工，我能看到"生成体验码"入口。
**验收标准**：
- [ ] 前端读 `/api/auth/me` 的 `scope_engines`、`patient_whitelist`、`can_generate_demo_code`
- [ ] 引擎市场只渲染 `scope_engines` 内引擎；病案选择只列 `patient_whitelist`
- [ ] 仅 `can_generate_demo_code=true` 显示"体验码管理"入口
- [ ] 用浏览器验证：体验码账户看不到越界引擎/病案

### Epic C — 服务商城与分层定价

#### US-C01：定价目录数据模型与接口
**描述**：作为运营，我要一套可配置的定价目录，把"服务模块/引擎/规则"映射到基础算力费率和疑点价值档位。
**验收标准**：
- [ ] `app_pricing_catalog` 存：`engine_id`、`module_id`、`base_credit_per_case`、`token_markup`、`value_credit_confirmed`、`value_credit_review`、`value_credit_info`（见 FR-6）
- [ ] 新增 `GET /api/pricing/catalog` 返回完整目录 + 当前 `credit_ratio` + RMB↔credit 汇率
- [ ] 目录改值无需改代码（DB 驱动）

#### US-C02：前端商城按"引擎能力"重构选品
**描述**：作为用户，我要在商城选要审核的能力（费用合规/诊疗合理性/编码分组审核/费用专项），看到每例的预估积分成本。
**验收标准**：
- [ ] 5 大服务模块映射到引擎（见 FR-5 映射表）展示
- [ ] 每个子项卡片显示"基础算力 ~N 积分/例 + 命中确诊 +M 积分"的预估
- [ ] 选品写入购物意图（引擎 + 子项/规则 + 预估份数）
- [ ] 套餐折扣**真实生效**（修复逆向 PRD §5.3 缺陷）
- [ ] Typecheck/lint 通过
- [ ] 用浏览器验证：选不同子项，预估积分实时变化

#### US-C03：积分包/套餐以 RMB 计价
**描述**：作为用户，我要用人民币买积分包或服务套餐，清楚知道"花多少钱得多少积分"。
**验收标准**：
- [ ] 商城提供若干 RMB 积分包（如 ¥99/¥499/¥1999，含赠送档），写在 `app_pricing_catalog` 或独立 `app_credit_pack`
- [ ] 前端展示"RMB → 积分（含赠送）"换算
- [ ] 选包后进入下单流程（Epic D）
- [ ] 用浏览器验证：选积分包→看到正确应付金额

### Epic D — 订单、支付、结算（稳定逻辑核心）

#### US-D01：订单状态机
**描述**：作为系统，我要有明确的订单生命周期，杜绝"空单支付 ¥0""每次渲染重算授权码"等逆向 PRD 缺陷。
**验收标准**：
- [ ] `app_order` 状态：`created → pending_payment → paid → (refunded)`；另有 `cancelled`/`expired`
- [ ] 新增 `POST /api/orders`（购物意图→订单，校验非空、金额>0）、`GET /api/orders/{id}`、`GET /api/orders`
- [ ] 订单号服务端生成（非 `Date.now()`），落库唯一
- [ ] 空购物车/金额 0 被拒绝（400）

#### US-D02：可插拔支付 Provider（Mock 优先）
**描述**：作为系统，我要支付走可插拔 Provider，现在 Mock，将来换微信/支付宝不改业务代码。
**验收标准**：
- [ ] 定义 `PaymentProvider` 协议：`create_intent(order)`、`verify_callback(payload)`、`query(intent_id)`、`refund(...)`
- [ ] `MockProvider` 支持"必成功"和"可模拟失败/超时/取消"（开关）
- [ ] `POST /api/payments`（创建支付意图）、`POST /api/payments/{id}/callback`（回调/确认）、`GET /api/payments/{id}`
- [ ] 微信/支付宝 Provider 留接口骨架（`NotImplemented` + TODO）
- [ ] 支付失败/超时/取消有对应订单状态流转，前端有兜底文案（修复逆向 PRD §5.5）

#### US-D03：支付成功→钱包充值（原子、防重）
**描述**：作为用户，支付成功后我的积分钱包应被准确充值，且回调重复不会重复加币。
**验收标准**：
- [ ] 支付 `paid` 触发 `app_wallet` 充值 + `app_wallet_txn(reason=topup, order_id=...)`
- [ ] 回调幂等：同一 `payment_id`/`intent_id` 重复回调只生效一次（唯一约束 + 状态判定）
- [ ] 充值在 MSSQL 下原子（事务 + 条件更新）
- [ ] 单测覆盖：重复回调、并发回调只加一次

#### US-D04：任务消费→分层结算与扣减
**描述**：作为系统，任务完成时我要按"基础算力费 + 疑点价值费"扣减积分并写结算台账。
**验收标准**：
- [ ] 结算公式：`total_credits = ceil(output_tokens / credit_ratio × token_markup) + Σ value_credit(finding.verdict)`（见 FR-7）
- [ ] 扣减原子：余额不足在任务创建前预检（402），不部分扣
- [ ] 写 `app_usage_settlement`：task_id、base_credits、value_credits、total_credits、output_tokens、confirmed/review/info 计数、（可选）recovered_amount
- [ ] `app_wallet_txn(reason=consume, task_id=...)` 落账
- [ ] 单测覆盖：CLEAN 任务只收基础费；含确诊疑点的任务收基础+价值费

#### US-D05：钱包/账单前端
**描述**：作为用户，我要看到积分余额、流水、每个任务花了多少（基础/价值拆分）。
**验收标准**：
- [ ] 账户页展示余额（积分 + 等值 token）、充值流水、消费流水
- [ ] 任务详情展示该任务结算明细（基础算力费 + 价值附加费 + 合计）
- [ ] 用浏览器验证：跑一个任务后余额下降、账单出现对应记录

### Epic E — 引擎接入（双引擎合璧）

#### US-E01：核实/补齐 Javert 批量审核接口
**描述**：作为开发者，我要确认 Javert 是否暴露 BFF 适配器期望的 `POST /run-batch`（SSE）；若无则补一个薄批接口。
**验收标准**：
- [ ] 核实 Javert 现有路由（已知有 `/workbench` 等，`/run-batch` 待确认）
- [ ] 若缺：在 Javert 加 `POST /run-batch`，入参 `{patient_id, rule_ids[]}`，SSE 输出 per-rule 进度 + 最终 `AuditResult[]`；复用 `Runner.audit`
- [ ] BFF `javert` 适配器能连通真实 Javert（`BFF_JAVERT_URL`），跑通 J66252 至少 1 条规则返回真实 verdict
- [ ] 契约文档记录在 `bff/README` 或 `docs/`

#### US-E02：接通 zadig_agent DRG Reconfirm
**描述**：作为开发者，我要让 BFF 的 `drg_reconfirm` 适配器调真实 zadig_agent `POST /api/drg-reconfirm`。
**验收标准**：
- [ ] `BFF_RECONFIRM_URL` 指向 zadig_agent（本地 :8080 / 生产 :18080）
- [ ] 跑通 J66252：BFF 发起空推荐盲评 → zadig_agent 返回 review+phase1 → BFF `normalize` 成 `UnifiedFinding`（编码差异→待核）
- [ ] 错误/降级（`partial_degraded`、404 患者不存在）有兜底处理，不让任务崩
- [ ] 单测/集成测覆盖 normalize 映射

#### US-E03：预计算改喂真实引擎
**描述**：作为实施人员，我要把预计算从 Mock 数据换成真调引擎，使"零 GPU 秒出"基于真实结果。
**验收标准**：
- [ ] `precompute/run_javert.py`、`run_reconfirm.py` 调真实引擎写 `app_precompute_result`
- [ ] `system_version` 正确标记；版本变更 `stale=True` 失效
- [ ] 策展门 `curate_menu` 基于真实结果回标 `app_*` 规则 `in_menu`
- [ ] 跑一遍 demo 病案 × 规则，库里有真实 `verdict_raw` + `cost_tokens`

### Epic F — 任务、结果、导出

#### US-F01：前端创建任务并实时看进度
**描述**：作为用户，我要选引擎+病案（+规则）创建任务，实时看 SSE 进度，命中预计算秒出。
**验收标准**：
- [ ] 前端调 `POST /api/tasks`、订阅 `GET /api/tasks/{id}/stream?token=`
- [ ] 进度条来自真实 SSE（替换逆向 PRD 的前端假计时器）
- [ ] `assembled` 命中显示"秒出"，`live` 显示真实排队/运行
- [ ] 失败任务有真实 `failed` 态 + 错误信息 + 可重试（修复逆向 PRD §5.6）
- [ ] 用浏览器验证：创建任务→进度跑动→完成

#### US-F02：疑点结果三档展示 + 双链证据
**描述**：作为审核员，我要看每个疑点的档位、推理、证据原文，能点证据跳转/高亮。
**验收标准**：
- [ ] 结果页渲染真实 `findings[]`（`confirmed_issue`/`needs_review`/`info`）+ `summary_counts`
- [ ] 每个疑点展示 `summary`/`reasoning`/`evidence[]`（费用/文书/编码来源）
- [ ] 去掉逆向 PRD §5.4 的"字符串匹配伪造异常"逻辑，全部来自后端真实数据
- [ ] 用浏览器验证：点开确诊疑点能看到证据原文

#### US-F03：报告导出
**描述**：作为用户，我要把审核结论导出成可交付报告（替换逆向 PRD 的 `alert()` 假按钮）。
**验收标准**：
- [ ] 后端 `GET /api/tasks/{id}/export`（PDF 或结构化 JSON/CSV，至少一种）
- [ ] 前端导出按钮触发真实下载
- [ ] 导出含：病案、疑点清单、证据、结算摘要
- [ ] 用浏览器验证：点导出得到真实文件

### Epic G — 可运行性与运维

#### US-G01：本地一键起服务 + 健康检查
**描述**：作为开发者，我要能一键起前端+BFF（+连两引擎），`/api/health` 反映依赖真实可达性。
**验收标准**：
- [ ] 文档化启动步骤（BFF `uvicorn`、前端 `npm run dev`、两引擎地址配置）
- [ ] `/api/health` 探活 db(142) / javert / reconfirm，真实返回各依赖状态
- [ ] README 写明 142 / sglang / 两引擎的连通性校验命令
- [ ] 按 CLAUDE.md《部署与验证》：改完重启服务用真实请求验证，不假设热重载

#### US-G02：端到端冒烟脚本
**描述**：作为开发者，我要一个端到端冒烟：注册→充值→建任务→出结论→结算，全绿才算交付。
**验收标准**：
- [ ] 脚本/测试覆盖完整链路（可用 pytest e2e 或 curl 脚本）
- [ ] 断言：钱包正确扣减、`app_usage_settlement` 有记录、findings 非空
- [ ] 按 CLAUDE.md《Bug修复协议》：后端→前端显示端到端验证，检查输出非空且正确渲染

---

## 4. 功能需求 (Functional Requirements)

**鉴权与账户**
- FR-1：系统必须支持两种入口——免码 SaaS 注册（`POST /api/auth/register`）与体验码进入（`POST /api/auth/experience-code`），均签发 bearer token；`GET /api/auth/me` 返回主体视图（角色/钱包/范围）。
- FR-2：前端必须持久化 token 并在刷新后恢复会话；必须按 `scope_engines`/`patient_whitelist`/`can_generate_demo_code` 做前端可见性控制。

**数据层（142 zadig，`app_` 前缀）**
- FR-3：系统必须把全部平台持久化落在 142 `zadig` 库，表清单与关键索引：
  - `app_tenant / app_account / app_auth_session`
  - `app_wallet / app_wallet_txn`（流水索引 `(wallet_id, created_at desc)`）
  - `app_pricing_catalog`、`app_credit_pack`
  - `app_order`（索引 `(account_id, created_at desc)`）`/ app_order_item / app_payment`（唯一 `intent_id`）
  - `app_auth_code`（唯一 `code`）
  - `app_task`（索引 `(tenant_id, created_at desc)`）`/ app_task_finding`
  - `app_precompute_result`（索引 `(engine_id, patient_id, rule_id)`，含 `stale`、`system_version`）
  - `app_lead`、`app_usage_settlement`（索引 `(task_id)`、`(account_id, created_at desc)`）
- FR-4：建表脚本必须幂等；中文字段 `NVARCHAR`，金额 `DECIMAL(18,2)`，时间 `DATETIME2(3)`。

**商城与映射**
- FR-5：系统必须把 5 大服务模块映射到引擎能力：

  | 服务模块（前台） | 引擎 | 说明 |
  |---|---|---|
  | 费用合规监测 | `javert`（M1/M4/M5/M7） | 重复收费/超标/虚构/串换 |
  | 诊疗合理性审核 | `javert`（M2/M3/M6/M8） | 过度检查/口腔串换/过度诊疗/药品适应症 |
  | 编码与分组审核 | `drg_reconfirm`（zadig_agent） | DRG 编码反查 ACCEPT/REJECT |
  | 编码与分组辅助 | `drg_reconfirm` / 后续 zadig_agent 编码推理 | ICD 编码推荐（v1 复用反查能力） |
  | 费用专项分析 | `dip_grouping` | DIP/DRG 测算（v1 stub，外部分组器热插拔） |

**定价与结算**
- FR-6：`app_pricing_catalog` 必须可配（DB 驱动）：`base_credit_per_case`、`token_markup`、`value_credit_confirmed`、`value_credit_review`、`value_credit_info`；`credit_ratio`（1 积分=N token）与 RMB↔积分汇率全局可配。
- FR-7：每任务结算必须为 `total_credits = ceil(output_tokens / credit_ratio × token_markup) + Σ value_credit(verdict)`，并写 `app_usage_settlement` + `app_wallet_txn(reason=consume)`；CLEAN 任务只收基础费，确诊疑点叠加价值费。
- FR-8：积分包以 RMB 计价（`app_credit_pack`），含赠送档；套餐折扣必须真实结算（修复逆向 PRD §5.3）。

**订单与支付**
- FR-9：订单必须有状态机 `created→pending_payment→paid→refunded` 及 `cancelled/expired`，订单号服务端生成且唯一，空单/¥0 单被拒。
- FR-10：支付必须经 `PaymentProvider` 协议，默认 `MockProvider`（可控成功/失败/超时/取消），预留微信/支付宝；回调必须幂等，支付成功原子充值钱包（修复逆向 PRD §5.5、§5.10）。

**任务与引擎**
- FR-11：任务必须支持 `assembled`（预计算秒出）与 `live`（实跑队列 + SSE 进度）两路径；前端进度必须来自真实 SSE（替换假计时器）；`failed` 必须可达且可重试。
- FR-12：BFF 必须能调真实 Javert（`/run-batch` SSE，必要时补该接口）与真实 zadig_agent（`/api/drg-reconfirm`），结果统一 `UnifiedFinding` 三档；预计算必须基于真实引擎结果（替换 Mock）。
- FR-13：任务结果必须展示真实 findings + 证据双链，去除前端伪造的"维度异常"启发式（修复逆向 PRD §5.4）。

**运维**
- FR-14：`/api/health` 必须真实探活 142 / javert / reconfirm；提供端到端冒烟。

---

## 5. 非目标 (Non-Goals / Out of Scope)

- **NG-1**：v1 不接真实微信/支付宝/银行卡收款，只做可插拔 Mock + 适配器骨架。
- **NG-2**：v1 不做 trial→saas 的自动转化营销漏斗（体验码 `used_up→converted` 仍由外部触发）。
- **NG-3**：v1 不做发票/税务/对公开票流程。
- **NG-4**：v1 不替换或修改 Javert / zadig_agent 引擎内部推理逻辑，只做接口对接与契约适配。
- **NG-5**：v1 不做多机分布式 worker（单进程 × `worker_concurrency`），不做 PostgreSQL 迁移。
- **NG-6**：v1 不实现"按追回金额成功分成"的企业版计费（仅在 `app_usage_settlement` 预留 `recovered_amount` 字段，不参与自动结算）。
- **NG-7**：v1 不做"编码与分组辅助"的独立 ICD 推理引擎，先复用 `drg_reconfirm` 能力占位。

---

## 6. 设计考量 (Design Considerations)

- **复用 app 现有视觉**：保留 shadcn 组件与 40+ UI 组件，仅替换数据来源（Mock→API）；商城/任务/账户三大页结构沿用，按引擎市场重排内容。
- **前端数据契约对齐 BFF**：在 `src/types` 引入 BFF 的 `PrincipalView/TaskView/UnifiedFinding/FormSchema/WalletView` 等结构；废弃逆向 PRD 里的死字段（`CartItem.quantity`、`SubItem.selected`）与孤儿页 `Home.tsx`。
- **SSE 经 query token**：EventSource 不支持自定义头，沿用 BFF 既有 `?token=` 方案。
- **脱敏一致**：患者姓名脱敏策略由后端约束，前端不再"任意人一键明文"。

---

## 7. 技术考量 (Technical Considerations)

- **142 连接**：`mssql+pyodbc://machendong:***@192.168.31.142:1433/zadig?driver=ODBC+Driver+17/18+for+SQL+Server&TrustServerCertificate=yes`；密码走环境变量，不硬编码进仓库。
- **共库共存**：`app_*` 与 `javert_audit_runs`/`drg_reconfirm_audit` 同库，便于跨引擎对账（如疑点 ↔ 引擎原始审计 join）。
- **引擎地址**：`BFF_JAVERT_URL`（Javert :8090）、`BFF_RECONFIRM_URL`（zadig_agent :8080/生产 :18080）、`BFF_ENGINE_TIMEOUT≥330s`（zadig 长尾可达 11 分钟，超时需放宽）。
- **token 计量来源**：zadig_agent 已 log token；Javert 需确保 `/run-batch` 返回/可推算 output tokens 以支撑基础算力费；预计算 `cost_tokens` 作为结算依据。
- **契约缝隙（重点风险）**：BFF `javert` 适配器期望 `/run-batch` SSE，但 Javert 当前主要是 `/workbench` 工作台；US-E01 需先核实再决定"补接口"或"BFF 改调 Javert Python API/CLI"。
- **原子扣减**：MSSQL 用 `UPDATE ... WHERE balance>=amount` + 受影响行数判定，等价 SQLite 的写串行化语义。
- **环境差异**：Mac 本地可能无 ODBC，保留 `BFF_DB_BACKEND=sqlite` 回退跑测试（CLAUDE.md：uv 管理 zadig_agent，Javert 用 `.venv`）。

---

## 8. 成功指标 (Success Metrics)

- **M1**：端到端冒烟 100% 通过（注册→充值→建任务→出结论→结算）。
- **M2**：J66252 用 Javert 至少 1 条规则、用 zadig_agent 反查各自返回真实结论并在前端正确渲染（后端非空 + 前端可见）。
- **M3**：钱包扣减与 `app_usage_settlement` 对账一致率 100%（基础费 + 价值费 = 流水扣减）。
- **M4**：支付回调重复/并发不产生重复加币（幂等单测通过）。
- **M5**：预计算命中任务 P95 出结果 < 2s（assembled 秒出）。
- **M6**：`/api/health` 三依赖（142/javert/reconfirm）真实可达全绿。

---

## 9. 开放问题 (Open Questions)

- **OQ-1（定价校准）**：基础算力费率、`token_markup`、各档 `value_credit` 的具体数值需用**真实预计算 token 实测**后再定档；当前先给参数化默认值（如 1 积分=1000 token、确诊 +50/待核 +15/提示 0），待 US-E03 跑出真实 `cost_tokens` 后回填。
- **OQ-2（RMB↔积分汇率）**：积分包定价（¥99/¥499/¥1999 及赠送比例）需运营确认。
- **OQ-3（Javert 批接口）**：`/run-batch` 是补在 Javert 侧，还是 BFF 直接复用 Javert Python API？取决于 US-E01 核实结果与部署形态（同机/跨机）。
- **OQ-4（"编码与分组辅助"）**：v1 用 `drg_reconfirm` 占位是否可接受，还是需要 zadig_agent 暴露独立的 ICD 编码推荐接口？
- **OQ-5（recovered_amount 来源）**：价值附加费目前按疑点档位（VoI 近似）；若未来要按真实追回金额，需要医保侧回传"实际追回额"的数据通道。
- **OQ-6（数据合规）**：病案/费用含敏感医疗数据，142 落库的访问控制、脱敏、审计留痕范围需法务/合规确认。

---

## 附：落地里程碑（建议实施顺序）

1. **M0 数据底座**：US-A01/A02/A03（142 建表 + BFF 切库 + 种子）
2. **M1 引擎真连**：US-E01/E02/E03（双引擎接通 + 预计算真化）
3. **M2 前端接通**：US-B01/B02 + US-F01/F02（鉴权 + 任务 + 结果走真后端）
4. **M3 交易闭环**：US-C01/C02/C03 + US-D01~D05（定价 + 订单 + 支付 + 结算）
5. **M4 收尾**：US-F03 + US-G01/G02（导出 + 健康检查 + 端到端冒烟）

> 每个里程碑结束须按 CLAUDE.md：重启服务 + 真实请求验证 + 后端到前端端到端检查，确认新代码真在运行。
