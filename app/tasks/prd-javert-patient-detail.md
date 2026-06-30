# PRD: Javert 病人详情全量搬迁（违规项目 + 原文对照，不含专家评审）

## 1. Introduction / Overview

把 Javert workbench「点开一个病人」时看到的**全部展示内容**搬迁到 2c 平台的任务详情页（`TaskDetailPage`）：病案概览、违规卡片、命中项目，以及点击命中项目**跳转原文对照高亮**（trace 跳转原文）。

**唯一排除**：专家评审环节（认同/改判/驳回单选、评语、我的/其他专家审核、历史批注）。

### 数据从哪来：本地 CSV/XLS（不读 142、不动 Javert）

经排查，Javert 的 overview / 命中项目 / 原文 全部派生自 **6 个本地 CSV/XLS 文件**，它们在 `Javert/data/` 是唯一 6 类齐全的最全版本：

| 类型 | 文件（`Javert/data/`） | 大小 | 行数 | 病人键 | 关键列（实测表头） |
|---|---|---|---|---|---|
| 文书 | `case_notes.csv` | 101M | 357,419 | `住院号`（精确相等） | 住院号, 事件时间, 阶段, 子阶段, 内容, 来源文件 |
| 费用 | `shi_fee.csv` | 222M | 695,609 | `bah`（**包含**匹配，形如 `H31010600042-J13365`） | bah, fee_ocur_time, cnt, pric, det_item_fee_sumamt, med_list_codg, medins_list_codg, medins_list_name, prodname, spec, medins_chrgitm_type, bilg_dept_name, bilg_dr_name …（36 列，英文） |
| 检验 | `sy_检验.csv` | 392M | ~856k | `zyh` | report_dt, result, rpt_itemname, rpt_itemcode, result_unit, result_ref, inspectionName, department …（44 列） |
| 检查 | `sy_patient_examination.csv` | 33M | 270,744 | `zyh` | reportDate, checkConclusion, checkType, diagnosis, checkPosition, checkDescribe, checkItemName, isPos …（32 列） |
| 首页·诊断 | `shi_zd.xls` | 2.4M | — | id | 主诊/其他诊断 + flag + ICD code |
| 首页·手术 | `shi_ss.xls` | 3.2M | — | id | 手术名 + ICD-9 临床/医保 + 日期 + 等级/麻醉/术者 |

> 选用本地 CSV 而非 142 库的原因：这套 CSV 最全；将来会统一接入一个做字段映射的**数据中台**，那是后续工作，现在不碰库。因此本特性把 CSV 访问封装在一个**可换源的字段映射适配层**里，未来切数据中台只改这一层。

### 已确认的产品决策（讨论结论）

1. **数据源 = 本地 CSV/XLS（`Javert/data/`）**，不读 142、不动 Javert 仓。
2. **BFF 取数 = 端口 loader + 配置指路**：把 Javert 的 `CsvLoader` / `lab_loader` / `examination_loader` / `patient_overview` / `hit_resolver` 逻辑**重写进 BFF**，用 `BFF_CLINICAL_DATA_DIR` 指向数据目录（本地默认 `Javert/data`）。**0 Javert 代码依赖**。
3. **概览 = 全量复刻**（基本信息 + 手术 + 病理 + 费用类别拆分含明细 + 费用Top15 + 药品Top8 + 文书阶段 + 暂存表）。
4. **判定显隐 = 只留 违规 + 不明**：保留细类分组 + chip + 「显示不明/隐藏缺文书」toggle，**沿用丢弃 CLEAN 的策略**（不做「显示干净」）。
5. **原文面板 = 完全复刻**：右侧滑出对照（文书/费用/检验记录 3 tab）+ 搜索 + 上/下一个 + 高亮分级兜底 + 未命中提示；含「查阅文书原文」「查看原始病历」入口。
6. **节奏 = 后端全量、前端分阶段**：后端数据层一次性全量打通（overview + hits + raw）；前端**首期先上「违规卡片 + 命中项目 + 原文 trace」核心闭环**，病案概览作为二期。

---

## 2. Goals

- 2c 任务详情页对 Javert 任务，展示与 Javert workbench 病人页**等价**的内容（概览 + 违规卡片 + 命中项目 + 原文对照），专家评审除外。
- 用户点任一命中项目（费用/药品/检验/检查），右侧原文面板**精确定位并高亮**对应原文片段，失败时降级到「切对应页签 + 提示人工核对」。
- 数据层完全基于本地 CSV，封装为**可换源的字段映射适配层**（住院号/bah/zyh 异构键 + 中英文列归一），为未来数据中台预留接口。
- **0 Javert 代码依赖、不触碰 142 临床表**；前端在 2c 设计体系（React + Tailwind + shadcn/ui）重建。

---

## 3. User Stories

> 阶段：**A 后端数据层（全量）→ B 前端核心 trace 闭环（首期）→ C 前端病案概览（二期）**。

### —— 阶段 A：BFF 数据层（全量打通） ——

#### US-001: BFF 临床数据访问层 + 字段映射适配
**Description:** 作为平台后端，我需要一个只读、可换源的临床数据访问层，按病人切出文书/费用/检验/检查/首页，屏蔽异构键与中英文列差异。

**Acceptance Criteria:**
- [ ] 新增 `BFF_CLINICAL_DATA_DIR` 配置（本地默认指向 `Javert/data`），文件缺失时启动不崩、相关接口返回明确错误。
- [ ] 端口 `CsvLoader`（文书按 `住院号` 精确、费用按 `bah` 包含匹配）、`lab_loader`（`sy_检验.csv`，按 `zyh`，**chunksize 流读 + 进程内索引**）、`examination_loader`（`sy_patient_examination.csv`，按 `zyh`）。
- [ ] 端口 `shi_zd.xls` / `shi_ss.xls` 读取（lazy 全表 + 进程缓存）。
- [ ] 异构键/列封进一个映射适配层（一处定义 住院号/bah/zyh + 中英文列别名），换源只改此层。
- [ ] lazy load + 进程内单例缓存，避免每请求重读大文件。
- [ ] 用真实 J66252 验证：能切出非空 文书/费用/检验/检查/诊断/手术。

#### US-002: BFF overview builder（全量）
**Description:** 作为详情页，我需要 BFF 产出与 Javert `_patient_overview.html` 等价的全量病案概览。

**Acceptance Criteria:**
- [ ] 端口 `patient_overview.build_overview(patient_id)`：基本信息（住院号/性别年龄/入出院/天数/文书费用数/费用合计/麻醉ASA/科室/医师/主诊+其他+术后诊断）+ 手术列表 + 病理 + 费用类别拆分（含 items 明细 + 净退费）+ 费用Top15 + 药品Top8 + 文书阶段Top8 + stored_spokes。
- [ ] 金额/占比/截断与 Javert 口径一致；字段缺失安全降级。
- [ ] 对 J66252 产出非空全量 overview（真请求验证）。

#### US-003: BFF hit resolver（命中项目 + 锚点）
**Description:** 作为详情页，我需要每条违规的命中项目与原文锚点，用于展示和 trace 跳转。

**Acceptance Criteria:**
- [ ] 端口 `hit_resolver._resolve_hits_for_runs`：从审核结果的 `evidence` / `tool_calls`（locator/source/text/keyword）+ 该病人 fee/notes 行，算出 `hits=[{source, name, code_nat, code_local, restriction, matched_fee_name, review_note, anchor:{tab, subsection, query, char_start, char_end, unresolved, match_level}}]`。
- [ ] fee/drug、lab/exam、note 三类来源归一与 Javert 一致；etl_warning 不锚。
- [ ] 对一条真实 VIOLATION 结果产出含 anchor 的 hits（真请求验证）。
- [ ] **依赖核对**：确认 2c 任务结果（`native_result` / `app_precompute_result`）里保留了 `evidence` + `tool_calls`，否则补齐采集（见 OQ-1）。

#### US-004: BFF 原文端点（从 CSV 出 raw）
**Description:** 作为前端原文面板，我需要一个 2c 端点拿病人原文（文书/费用/检验/检查）。

**Acceptance Criteria:**
- [ ] 新增 `GET /api/tasks/{task_id}/source`（鉴权），返回 `{patient_id, main_diagnosis, fees, notes(含 bucket/bucket_order 排序), labs, exams, n_*}`。
- [ ] 文书按临床序分桶（端口 `bucket_of`）并按 (bucket_order, 时间) 排序；列名中文→友好 key。
- [ ] 同任务原文短 TTL 缓存；患者无原文/文件缺失 → 明确错误码，前端可提示不白屏。
- [ ] 对一个真任务取到非空 notes/fees（真请求验证）。

#### US-005: 任务结果接入 overview + hits（落库 + 兼容）
**Description:** 作为平台，我需要把 overview + hits 接进任务结果，详情页与历史复看都能直接读。

**Acceptance Criteria:**
- [ ] Javert 任务 `native_result` 扩展为 `{results:[...含 hits], overview:{...}}`；`normalize()` 仍只从 `results` 产 `UnifiedFinding`（计价/汇总不变）。
- [ ] overview/hits 在任务完成时计算并随任务持久化（避免每次开详情重算大文件）。
- [ ] 旧任务（裸 list、无 overview/hits）能识别并降级（不崩）。
- [ ] `BFF_DB_BACKEND=mssql` 真连 142 跑一个 Javert 任务，`native_result` 含非空 overview 且至少一条结果含 hits。
- [ ] BFF pytest 全绿。

#### US-006: 前端类型定义 + 数据接线
**Acceptance Criteria:**
- [ ] `types/api.ts` 新增 `PatientOverview`、`JavertHit`、`JavertAnchor`、`RawPatientData`；扩展 `JavertAuditResult` 加 `hits?`、`gate_tag`、`batch_tag`；`NativeResult` Javert 分支兼容 `{results, overview}` 与旧裸 list。
- [ ] `api.ts` 增加 `source(taskId)` 调 US-004。
- [ ] `npx tsc -b` 通过。

### —— 阶段 B：前端核心 trace 闭环（首期上线） ——

#### US-007: 违规卡片增强 + 细类分组 + 显隐 toggle
**Acceptance Criteria:**
- [ ] 顶部 sticky chip 行（每细类：别名 + 违规数/不明数，点击滚到组）；分组可折叠，组头「N 违 · M 不明 · 共 K 条」。
- [ ] 卡片头：`rule_id` + 细类别名 + 判定徽章 + 置信度 + 门控徽章(`gate_tag`) + 批次徽章(`batch_tag`)；有规则问题则显示。
- [ ] 默认只显示 VIOLATION；「显示不明」勾选显示 INCONCLUSIVE；「隐藏缺文书」（默认勾选）按 `gate_tag` 过滤；**不做「显示干净」**，CLEAN 不流入。
- [ ] AI 推理 + 证据默认展开。
- [ ] `npx tsc -b` 通过；dev-browser 浏览器核对。

#### US-008: 命中项目（hit-items）渲染 + 可点
**Acceptance Criteria:**
- [ ] fee/drug 命中：国家码（hover 显院内码）+ 项目名 + 原始 fee 名（不同时）+ 限定 + 复核提示。
- [ ] lab/exam 命中：检验/检查标签 + 项名 + 匹配名。
- [ ] 每条 hit-item 可点击/可聚焦；`unresolved` 项有「仅切页签」视觉提示；无 hits 不渲染命中区。
- [ ] 卡片动作区有「📄 查阅文书原文」按钮。
- [ ] `npx tsc -b` 通过；浏览器核对。

#### US-009: 原文对照滑出面板（结构 + 3 tab + 列表）
**Acceptance Criteria:**
- [ ] 新增 `SourceComparePanel`，右侧滑出（不遮挡左侧卡片），Esc / × 关闭。
- [ ] 3 tab：文书（按 bucket 分组折叠）、费用（表格）、检验记录（labs+exams 合并）；tab 标题显条数。
- [ ] 数据来自 US-004，首次打开拉取并在面板生命周期复用。
- [ ] `npx tsc -b` 通过；浏览器核对。

#### US-010: 原文搜索 + 上/下一个 + 高亮分级兜底
**Acceptance Criteria:**
- [ ] 搜索框 + 「N / M」计数 + 上/下一个；当前命中居中并区别高亮。
- [ ] 高亮分级兜底端口到 TS：①整名 → ②核心（第一个半/全角括号前、去品牌）→ ③核心逐步去尾找最长可命中前缀（下限 4 字）。
- [ ] 仅当前 tab 作用域搜索；全不命中归 0 并显示提示。
- [ ] `npx tsc -b` 通过；浏览器核对。

#### US-011: 点命中项目 → 跳转 + 切 tab + 高亮联动（trace 核心）
**Acceptance Criteria:**
- [ ] 点 fee/drug → 费用 tab；lab/exam → 检验记录 tab；note 按钮 → 文书 tab 顶部。
- [ ] 有 `subsection` 先展开折叠桶并滚到该段；有 `query` 用分级兜底高亮并居中，命中子串变化时回填搜索框。
- [ ] `anchor.unresolved` → 切页签 + 「未能精确定位…请人工核对」提示，不报错；无 `query` → 仅滚到 tab 顶部。
- [ ] `npx tsc -b` 通过；浏览器端到端核对（点命中真的高亮到原文）。

#### US-012: 查看原始病历入口
**Acceptance Criteria:**
- [ ] 病人头部「查看原始病历」按钮 → 打开原文面板（默认文书 tab 顶部），与命中跳转复用同一面板/数据。
- [ ] `npx tsc -b` 通过；浏览器核对。

### —— 阶段 C：前端病案概览（二期） ——

#### US-013: 病案概览面板（全量复刻）
**Acceptance Criteria:**
- [ ] 新增 `PatientOverviewPanel`，渲染 US-002 全量 overview：基本信息表 + 手术列表 + 病理 + 费用类别拆分（点行就地展开明细）+ 费用Top15 + 药品Top8 + 文书阶段Top8 + 暂存表，各块可折叠。
- [ ] 金额千分位/占比百分比与 Javert 一致；空字段「—」；`overview` 缺失整块不渲染。
- [ ] `npx tsc -b` 通过；浏览器核对。

---

## 4. Functional Requirements

**数据层（BFF，读本地 CSV）**
- FR-1: BFF 经 `BFF_CLINICAL_DATA_DIR` 读取 6 个本地 CSV/XLS，封装为可换源的字段映射适配层（异构键 住院号/bah/zyh + 中英文列归一）。
- FR-2: BFF 须产出全量 overview（端口 `patient_overview`）。
- FR-3: BFF 须从审核结果 evidence/tool_calls + fee/notes 算出 hits + anchor（端口 `hit_resolver`）。
- FR-4: BFF 须提供鉴权原文端点，从 CSV 出 文书(分桶)/费用/检验/检查。
- FR-5: 大文件 lazy + 进程缓存；检验 392M 用 chunksize 流读 + 索引。
- FR-6: overview + hits 随任务完成计算并持久化进 `native_result = {results, overview}`；旧任务降级不崩。
- FR-7: 全程 0 Javert 代码依赖、不读 142 临床表。

**展示（前端 `app/`）**
- FR-8: 违规卡片按细类分组 + chip 导航；默认只 VIOLATION，提供「显示不明」「隐藏缺文书」，不提供「显示干净」。
- FR-9: 卡片渲染门控/批次/置信徽章、规则问题、AI 推理 + 证据。
- FR-10: 每条违规渲染命中项目（fee/drug + lab/exam），可点触发原文跳转。
- FR-11: 原文对照面板右侧滑出、3 tab、搜索 + 上/下一个 + 分级兜底高亮 + 未命中提示。
- FR-12: 点命中项目按 anchor 切 tab/滚段/高亮；unresolved 降级提示。
- FR-13: 提供「查阅文书原文」「查看原始病历」入口，复用同一面板。
- FR-14: 病案概览面板全量复刻（二期）。

**不变项**
- FR-15: 计价/汇总（`UnifiedFinding`、积分、三档徽章）逻辑不变。

---

## 5. Non-Goals (Out of Scope)

- **专家评审全链路**：认同/改判/驳回、评语、我的/其他专家审核、历史 verdict + 批注 —— 一律不搬。
- **改 Javert 仓**：不新增/修改 Javert 端点或代码（Javert 现定位为内部专家训练/推理平台）。
- **读 142 临床表 / 重新 ETL 灌库**：本期一律以本地 CSV 为源。
- **数据中台字段映射本身**：本期只预留可换源适配层接口，不实现中台。
- **「显示干净（CLEAN）」**：CLEAN 不流入、不展示、不提供 toggle。
- **xlsx「导出此病人」**（2c 已有任务级导出）、多专家/审核员仪表盘、照搬 Javert vanilla CSS。
- **改 2c 计价/订单/钱包/鉴权**逻辑。

---

## 6. Design Considerations

- 复用 2c shadcn/ui（accordion / tabs / collapsible / table / badge / sheet / scroll-area / tooltip）搭建概览、分组、原文面板。
- 原文滑出面板不遮挡左侧卡片（对照模式）；判定配色沿用现有 VIOLATION=rose / INCONCLUSIVE=amber。
- 高亮分级兜底、bucket 分组排序、命中归一逻辑参照 Javert `app.js`（`_highlightWithFallback`/`_applyAnchorInScope`）、`routes_workbench.py`（notes 分桶）、`hit_resolver.py`，逐字端口。

---

## 7. Technical Considerations

- **改动范围**：US-001~005 在 `bff/`（新数据访问层 + overview/hit 端口 + 原文端点 + 任务结果接入）；US-006~013 在 `app/`。**Javert 仓零改动**。
- **数据文件不入 git**：6 个 CSV/XLS 共 ~750MB，留在 `Javert/data`，BFF 经配置路径读取（`.gitignore` 已排除大文件）。
- **性能**：`sy_检验.csv` 392M 首次访问需 chunk 流读建索引（端口 Javert 的做法）；overview/hits 在任务完成时算一次并落库，详情页不重算。
- **字段映射异构**：文书 `住院号`（中文、精确）/ 费用 `bah`（英文、复合串、包含匹配）/ 检验检查 `zyh`；费用检验检查列英文、文书列中文 —— 必须封进单一适配层。
- **MSSQL 红线**：布尔过滤 `== True/False`；改动用 `sqlcmd` 复核；真起服务 + 真请求验证（sqlite 验不出差异）。
- **前端归属**：旧记忆「前端归用户/勿改 src/」针对旧 `src/platform` 结构，本次用户明确要搬前端、结构已迁 `app/`，故 `app/` 纳入范围（已确认）。

---

## 8. Success Metrics

- 对一个真 Javert 任务，2c 详情页的 概览 + 违规 + 命中 + 原文跳转 与 Javert workbench 同病案页**逐块对得上**（专家评审除外）。
- 点任一可解析命中项目，原文面板在右侧高亮到对应片段（命中率与 Javert 一致；unresolved 明确提示）。
- 切换数据源（将来数据中台）只需改字段映射适配层，不动业务/前端代码。
- `npx tsc -b`、BFF pytest 全绿；阶段 B 首期可独立上线（不依赖阶段 C 概览）。

---

## 9. Open Questions

- ~~OQ-1：hit_resolver 依赖审核结果的 `evidence` + `tool_calls`~~ **已核实（绿灯）**：实时路径 `native_result = run-batch 完整 result dict`（含 evidence+tool_calls，`routes_audit.py:155-156`）；预计算路径存 `app_precompute_result.raw_json`（引擎原始 AuditResult，同形）。命中项目可算，无数据缺口。实施 US-003 时仅需抽查一条真实 `raw_json` 确认未被裁剪。
- **OQ-2**：overview/hits 持久化体积 —— 全量 overview（含费用明细 + stored_spokes）较大，是否限制落库行数？
- **OQ-3**：原文 raw 是否也持久化（大病案 notes 可能很大），还是每次从 CSV 现切 + 短 TTL 缓存即可？
- **OQ-4**：`BFF_CLINICAL_DATA_DIR` 默认指向 `Javert/data` 的相对/绝对路径约定；多环境（本地/服务器）如何配置。
- **OQ-5**：「隐藏缺文书」判定口径 —— 完全按 `gate_tag` 还是另有标记？需对齐 Javert `verdict_gate` 实际 tag 值。
