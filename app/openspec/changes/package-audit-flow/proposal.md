## Why

团队已对齐一版 2C 产品原型（click-through），但当前在跑的前端与它是**两个不同的产品**：现网是「积分充值 + 引擎市场 + 算力费/疑点价值费分层计价 + 选单个患者点菜」；原型是「自定义组合/预设套餐 → 激活码（预付份数）→ 自助上传批量病案 → 按套餐细项跑批 → 单患者合并详情 + 批次总览」。`mockData.ts` 里那套套餐/细项数据已是**孤儿**（无人引用）。本变更把前端切换到团队对齐的「按包计价 + 激活码份数 + 自助数据接入」模型，定价完全按份/包、不再按信息价值。

## What Changes

- **商城改为两层目录 + 预设套餐**：顶层营销分类（编码与分组复核 / 费用合规监测 / 诊疗合理性审核 / 费用专项分析），展开是**真能独立跑**的规则细项（每条诚实映射到 Javert 单规则 M1–M8 或 reconfirm 编码复核或统计），自定义组合勾选加购物车 + 预设套餐打折。
- **BREAKING（计价模型）按份/包 flat 计价**：弃用「算力费(token)+疑点价值费」分层计价；改为**套餐每份单价 = Σ勾选细项 × 折扣**，购买后**按份 flat 扣减**，与 token 数/疑点数无关。细项只决定单价构成与跑什么，不决定单次计费。
- **BREAKING（钱包模型）激活码作份数配额**：弃用全局「积分余额」；一次购买生成一个**激活码 = {套餐细项集, N 份配额, 已用, 有效期, 单价}**。钱包展示为激活码列表（套餐 + 剩余/总份数 + 有效期）。
- **新建任务绑定激活码**：新建任务需输入激活码 → 继承该码的套餐细项与剩余份数；上传/导入患者数 P > 剩余份数 M → **报错提示加钱**（不静默截断）。
- **自助数据接入**：上传后先做 **EDA + 规则脱敏（无模型）**——纯 pandas 列画像（dtype/n_unique/top-k 样本/正则命中身份证·手机·邮箱）+ 列级策略 `keep/hash/regex-redact`；自由文书的非模式化 PII 需模型，做成**显式可选**的「AI 深度脱敏」，默认关。新增「下载脱敏数据+标准模板」「下载 API 接口文档」按钮；字段对齐三选一（模板全中→自动跳过映射 / Scriv 字段映射 / API 直推）。
- **跑批按购买分类推进**：进度条阶段动态对应购买的营销分类（数据解析 → 编码复核 → 合规审查 → 诊疗合理性 → 生成报告），未购买阶段不显示；把套餐细项编排为 Javert 多规则调用 + reconfirm 复核 + 统计；DRG/DIP 分组标「即将上线」、跑批用 Mock 占位。
- **单患者详情合并多引擎**：一个患者一页，Tab 取决于买了哪些细项——病案概览 / 审核明细（Javert M1–M8 违规·证据·AI 推理） / 编码复核（reconfirm 主诊·手术 ACCEPT/REJECT） + 右侧常驻「原始文书/费用明细/检验记录」抽屉（点证据高亮跳原文）。去掉「任务绑死单引擎」的闸。
- **批次总览仪表盘**：跑完批次的总览分析（总病案/违规率/高风险/平均 CMI/例均盈亏/违规类型分布/科室排行/DRG 入组/费用结构 + 可补充服务项目推荐）。
- **实现策略（混合）**：前端先行——页面与 click-through 按原型重搭，数据先走 Mock/前端态，但激活码签发、份数钱包、脱敏、跑批、批次聚合都设计成**接口可插拔**（`lib/api` 留契约），BFF 随后无痛接入；本变更不强制改 BFF（后端轨道另立）。

## Capabilities

### New Capabilities
- `store-package-catalog`: 两层商城目录（营销分类 + 诚实映射引擎的真规则细项）、自定义组合购物车、预设套餐与折扣、定价目录（每份单价构成）。
- `activation-code-billing`: 按份/包 flat 计价；激活码作份数配额；钱包按激活码列表展示剩余/总份数与有效期；结算→签发激活码；废弃积分与分层计价。
- `self-serve-ingest`: 自助上传 → EDA + 规则脱敏（无模型，AI 脱敏可选）→ 下载脱敏数据/标准模板/API 文档 → 字段对齐三路（模板跳过/Scriv 映射/API 直推）→ 入库。
- `package-batch-run`: 新建任务绑定激活码与份数；导入超份数报错；套餐细项编排为引擎调用；跑批进度按购买分类动态推进；按份 flat 扣减。
- `audit-results`: 单患者多引擎合并详情（概览/审核明细/编码复核 + 原文抽屉）+ 批次总览分析仪表盘。

### Modified Capabilities
<!-- openspec/specs/ 当前为空（首次建 spec 基线），既有行为变更以本变更 What Changes 的 BREAKING 标注承载；与活动变更 engine-native-result-panels 的关系见 design.md。 -->

## Impact

- **前端（`app/src/`，本变更主战场）**：
  - 重写 `pages/StorePage.tsx`（两层目录+套餐+购物车）、`pages/PaymentPage.tsx`（结算→激活码）、`pages/TaskCenterPage.tsx`（新建任务输激活码）、`pages/TaskDetailPage.tsx`（上传/进度/病案结果/批次统计四 Tab）。
  - 复活并改造数据模型：`data/mockData.ts`（细项↔引擎映射+定价）、`types/index.ts`（ActivationCode/Package/SubItem/BatchStats）。
  - 新增脱敏/EDA 步骤组件（复用 Lethe `profile.py` 思路，纯前端规则脱敏）；扩展 `components/ingestion/*`（模板/API 文档/跳过逻辑）。
  - 患者详情：复用 `JavertResultPanel`/`ReconfirmReportPanel`/`SourceComparePanel`/`PatientOverviewPanel`，去引擎闸合并为 Tab。
  - `lib/api.ts` 增激活码/份数钱包/脱敏/跑批/批次聚合契约（Mock 实现 + 真接口位）。
- **后端（`../bff/`，本变更不强制改，留契约）**：激活码签发、份数钱包扣减、批量任务+多引擎编排、`app_pricing_catalog` 改按份目录、批次聚合接口——属后端轨道，可在前端落地后对接。
- **复用既有**：Lethe `core/profile.py`（纯 pandas EDA，无 LLM）、`components/ingestion/` 四步向导、`engine-native-result-panels` 的原生面板组件。
- **不受影响**：登录/鉴权（`useStore` + `/api/auth`）、142 既有患者数据通道、Javert/reconfirm 引擎本体。
- **授权变更**：用户在本任务中明确授权改动前端文件（覆盖此前「前端归用户、勿改 src/」的暂停约定，仅限本前端改造任务）。
