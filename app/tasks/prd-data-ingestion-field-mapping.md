# PRD：客户数据自助上传与字段映射接入（Data Ingestion & Field Mapping）

> 关联主 PRD：`app/tasks/prd-yibao-audit-platform.md`
> 迁移来源：`Javert/` 的 `onboarding/` 数据接入工作室（manifest 驱动 ETL + 可视化映射）
> 工作分支：`data-import`（git worktree）

## 1. Introduction / Overview

医保智能审核平台（2c）目前只能在**预置的 6 个 demo 病案**上跑审核：用户选引擎 → 从硬编码的 `app_demo_patient` 里挑病案 ID。客户无法把自己的真实病案数据接进来。

本特性把 Javert 已经成熟的「数据接入工作室」能力——**拖文件上传 → 自动归类 → 字段映射 → 连接预检 → 一键入库**——迁移并改造进 2c 平台，让客户能**自助、实时**上传自己的医保数据（费用/文书/诊断/手术/化验/检查），经过可视化字段映射后落入 142 数据库，并**立即**可用于 Javert 审核与 DRG-Reconfirm 编码复核两个引擎。

**与 Javert 现有实现的三点关键改造**（不能照搬的原因）：

| 维度 | Javert 现状 | 2c 改造目标 |
|---|---|---|
| 落地 | ETL 产出本地 CSV 文件（`data_import/`） | 落 142 数据库新 `app_` 表，多租户隔离 |
| 接入会话 | 进程内内存态、单用户、不落盘 | 持久化到 DB，多客户各自的数据集 + 映射配置 |
| 前端 | Vanilla JS + Jinja2 模板 | React19 + Vite SPA（新页面，本特性内自建） |

## 2. Goals

- 客户能在 Web 上自助上传 CSV/Excel 文件，无需工程师手动导数。
- 上传文件能被**自动归类**为对应的数据类别（spoke），并**自动预填**字段映射（国标别名 fuzzy 命中）。
- 提供**完整版**可视化映射 UI：ER 流向图 + 拖拽映射 + 连接预检 🟢🟡🔴 + 日期歧义弹窗。
- 映射后的数据**落 142 新表**，按租户隔离持久化。
- 入库后病案**立即**（A+C：自助 + 低延迟）出现在引擎点菜列表，可用于 **Javert** 与 **DRG-Reconfirm** 两个引擎。
- 接入会话持久化：客户可中途离开、回来续接，不丢映射配置。

## 3. 数据流总览（核心架构）

```
客户上传文件(CSV/Excel)
   │ ① 上传 + 抽列 + 采样
   ▼
app_dataset / app_dataset_file  ←── 接入会话（持久化，替代 Javert 进程内态）
   │ ② 自动归类(classifier) + 列剖析(profiler)
   ▼
app_field_mapping  ←── 字段映射配置（源列→语义字段，key_mode/bridge/date_decisions）
   │ ③ 连接预检(join_preflight) → 🟢🟡🔴
   │ ④ 一键入库：三层 ETL（列映射 + manifest驱动 + 键归一 + 日期ISO化）
   ▼
┌──────────────────────────────────────────────┐
│ app_patient（病案登记，多租户版 demo_patient）  │
│   + current_filing(主诊断+手术) → reconfirm 取  │
│ app_ingest_record（病案明细统一表，喂引擎取数） │
└──────────────────────────────────────────────┘
   │ ⑤ 引擎供数桥 A′：物化成 overlay CSV + 调 reload 钩子（跨仓，见 §7）
   ▼
Javert（读 data_import overlay CSV）   DRG-Reconfirm（读 data CSV，启动载内存）
   /api/audit/run-batch {patient_id}    /api/drg-reconfirm {current_filing}
```

**关键约束（来自代码勘查）**：两个外部引擎都只接收 `patient_id`，再从各自的 **CSV 文件** 按 ID 取病案明细（非 142 表）。因此上传数据除了落 `app_` 表，还必须物化成引擎读的 overlay CSV 并触发 reload——这是本特性唯一的跨仓依赖（§7 详述）。

## 4. User Stories

> 顺序即建议实施顺序。后端故事（US-1xx）我做；前端故事（US-2xx）本特性破例也我做（新页面）。

### 数据模型与接入会话

#### US-101：新增接入相关 ORM 模型与 142 建表脚本
**Description:** 作为开发者，我需要持久化接入会话与入库数据的表结构，以替代 Javert 的进程内内存态。

**Acceptance Criteria:**
- [ ] 在 `bff/app/models.py` 新增 5 张表（详见 §5）：`app_dataset`、`app_dataset_file`、`app_field_mapping`、`app_patient`、`app_ingest_record`
- [ ] 在 `bff/scripts/sql/create_app_schema.sql` 追加对应建表 SQL（幂等 `OBJECT_ID` 判存在，仅增不改既有表）
- [ ] 所有表带 `tenant_id` + `account_id` 列与索引，满足多租户隔离
- [ ] 表名、列类型与 ORM 严格对齐（中文 `NVARCHAR` / 标识 `VARCHAR` / JSON `NVARCHAR(MAX)`）
- [ ] `seed.py` 不破坏；sqlite 本地与 mssql 142 两种后端都能建表
- [ ] Typecheck / 现有 pytest 通过

#### US-102：移植 schema_manifest 为 BFF 内部数据模型真相源
**Description:** 作为开发者，我需要把 Javert 的 6 个 spoke 定义（费用/文书/诊断/手术/化验/检查）搬进 BFF，作为 UI/ETL/校验三处共读的唯一真相源。

**Acceptance Criteria:**
- [ ] 把 `Javert/configs/schema_manifest.yaml` 移植为 BFF 内资源（`bff/app/ingestion/manifest.yaml` + 加载器）
- [ ] 保留每个 spoke 的字段定义：`key/name/required/targets/is_date`、`id_form`(compound/bare)、`via_bridge`、`output_schema`
- [ ] 提供 `get_manifest()` 加载 + 缓存，供 classifier / profiler / etl 共用
- [ ] 单测：加载 manifest，断言 6 个 live spoke 的必填字段数量正确
- [ ] Typecheck 通过

### 上传与自动归类

#### US-103：文件上传 API + 抽列采样
**Description:** 作为客户，我要上传 CSV/Excel 文件，系统秒速抽出列名和样本行。

**Acceptance Criteria:**
- [ ] `POST /api/datasets`（创建数据集）+ `POST /api/datasets/{id}/files`（上传文件，multipart）
- [ ] 支持 CSV（UTF-8，分隔符嗅探）与 Excel（.xlsx/.xls）
- [ ] 抽取列名、行数、前 N 行样本，写入 `app_dataset_file`
- [ ] 原始文件持久化（142 blob 列或对象存储路径，本特性二选一并固定）
- [ ] 上传只读取表头 + 采样，大文件（百 MB 级）不全量载入内存
- [ ] 租户隔离：只能上传到自己的数据集
- [ ] 单测覆盖 CSV + Excel 两种格式

#### US-104：移植自动归类器（classifier）
**Description:** 作为客户，上传文件后系统自动猜它是哪一类数据（费用/文书/…），省去手动选择。

**Acceptance Criteria:**
- [ ] 移植 `Javert/src/javert/onboarding/classifier.py` 逻辑到 `bff/app/ingestion/classifier.py`
- [ ] 用「必填字段别名覆盖率 + 患者键硬门槛」启发式判定 spoke
- [ ] 移植 `field_alias.yaml` 国标别名库，支持精确 + 包含 fuzzy 匹配
- [ ] 归类结果（spoke、是否歧义、候选、理由）写入 `app_dataset_file.classify_meta`
- [ ] `POST /api/datasets/{id}/classify` 端点可重新归类
- [ ] 单测：用 Javert 现有样例数据断言归类命中

#### US-105：移植列剖析 + 日期格式探测（profiler）
**Description:** 作为客户，我要看每列的数据画像（空值率、样本），系统识别日期列的格式（D/M vs M/D）。

**Acceptance Criteria:**
- [ ] 移植 `profiler.py` 到 `bff/app/ingestion/profiler.py`
- [ ] `POST /api/datasets/{id}/profile`：返回选定列的空值率、唯一值、样本分布
- [ ] 日期格式族自动识别；歧义日期（1–12 双义）标记待用户确认
- [ ] `POST /api/datasets/{id}/date-ambiguities`：扫出需用户裁决 D/M vs M/D 的列
- [ ] 单测覆盖 ISO / D-M-Y / M-D-Y 三种格式识别

### 字段映射与预检

#### US-106：字段映射读写 API（自动预填 + 持久化）
**Description:** 作为客户，我要把源列对应到平台语义字段，系统先自动预填，我再微调并保存。

**Acceptance Criteria:**
- [ ] `GET/PUT /api/datasets/{id}/mapping`：读/写 `app_field_mapping`
- [ ] 首次进入按 `field_alias` 自动预填（标记 `auto=true`），用户改动后 `auto=false`
- [ ] 支持每个 spoke 的 `key_mode`：synth（合成复合键）/ asis（原样）/ bridge（桥表归一）
- [ ] bridge 模式可声明桥表文件 + source_col + canonical_col
- [ ] 日期裁决（`date_decisions`）随映射一并持久化
- [ ] 映射变更整体重渲染（返回全量 to_dict，对齐 Javert 会话语义，消灭增删边界 bug）
- [ ] 单测：自动预填命中率 + 保存/回读一致

#### US-107：移植连接预检（join_preflight）🟢🟡🔴
**Description:** 作为客户，入库前我要知道各表的患者键能不能对上，避免脏数据入库。

**Acceptance Criteria:**
- [ ] 移植 `join_preflight.py` 到 `bff/app/ingestion/preflight.py`
- [ ] `POST /api/datasets/{id}/preflight`：按形态感知（compound 包含匹配 / bare 精确匹配）算患者键覆盖率
- [ ] 三态输出：🟢 ≥95% / 🟡 70–95% / 🔴 <70%，附可执行诊断文案
- [ ] 预检结果快照入库（`app_dataset` 上的 JSON 列或 mapping 表），供前端缓存展示
- [ ] 必填字段未齐 → 直接挡住（不进预检）
- [ ] 单测：构造 compound + bare 混合键，断言不被形态差误判

#### US-108：移植三层 ETL 引擎并落 142 新表
**Description:** 作为客户，点「载入数据」后，系统把映射好的源数据转换、归一、写入平台数据库。

**Acceptance Criteria:**
- [ ] 移植 `etl_engine.py` 三层转换到 `bff/app/ingestion/etl.py`：
      Layer1 列映射 + 文书段落拆分；Layer2 manifest 驱动 + 常量列；Layer3 键归一(synth/asis/bridge) + 日期 ISO 化
- [ ] `POST /api/datasets/{id}/ingest`：两道闸（必填齐 + 预检非 🔴）→ 跑 ETL → 写 `app_patient` + `app_ingest_record`
- [ ] 病案首页（诊断 maindiag + 手术）汇聚成 `app_patient.current_filing`（reconfirm 用）
- [ ] 每行明细按 spoke 落 `app_ingest_record`，带 dataset_id/tenant_id/patient_id/spoke 索引
- [ ] 幂等：重跑同一数据集先清旧记录再写（对齐 Javert clear-output）
- [ ] 入库进度通过 SSE 推送（复用 `TaskBus` 或新增轻量进度流）
- [ ] 单测：用 Javert 样例端到端跑通，断言 `app_ingest_record` 行数 + current_filing 正确

#### US-109：上传病案接入引擎点菜列表（多租户）
**Description:** 作为客户，入库后我上传的病案要立刻出现在 Javert / Reconfirm 的选病案下拉里。

**Acceptance Criteria:**
- [ ] `JavertAdapter._patient_options` 与 `ReconfirmAdapter._gt_patient_options` 改为：demo 病案 ∪ 当前租户 `app_patient`
- [ ] reconfirm 的 `_fetch_current_filing` / `filing_to_recommendations` 能读 `app_patient.current_filing`
- [ ] 病案选项受租户隔离 + 体验码白名单约束（沿用现有 `ctx.patient_whitelist`）
- [ ] 入库完成后无需重启，下一次 `menu_schema` 调用即可见（实时性 C）
- [ ] 单测：上传一个病案 → 出现在两个引擎的 options，且跨租户不可见

### 前端（破例自建，新页面）

#### US-201：数据接入向导页面骨架 + 数据集列表
**Description:** 作为客户，我要一个「数据接入」入口，看到我的历史数据集，并能新建接入。

**Acceptance Criteria:**
- [ ] 新增 React 路由 `/ingestion`（不改动既有页面）
- [ ] 数据集列表：名称、状态（上传中/映射中/已入库/失败）、病案数、时间
- [ ] 「新建接入」进入向导；点已有数据集可续接（读持久化会话）
- [ ] 调用 US-103 的数据集 API
- [ ] Typecheck / lint 通过
- [ ] 使用 dev-browser skill 在浏览器中验证

#### US-202：拖拽上传 + 自动归类结果展示
**Description:** 作为客户，我拖文件进去，右侧立刻显示抽出的列和系统猜的类别。

**Acceptance Criteria:**
- [ ] 拖拽 / 点选上传，多文件
- [ ] 每个文件展示：文件名、行数、列清单、归类 spoke（含歧义提示 + 候选）
- [ ] 可手动改归类
- [ ] Typecheck / lint 通过
- [ ] 使用 dev-browser skill 在浏览器中验证

#### US-203：ER 流向图 + 拖拽字段映射画布（完整版）
**Description:** 作为客户，我要在可视化画布上把源列连到平台语义字段，自动预填后微调。

**Acceptance Criteria:**
- [ ] ER 风格流向图：左侧上传文件节点 → 右侧平台 spoke 节点，连线表示映射
- [ ] 节点可拖拽，位置持久化（对齐 Javert `node_positions`）
- [ ] 每个 spoke 的字段映射面板：自动预填项标记、必填项高亮、未映射告警
- [ ] 声明患者键模式（synth/asis/bridge）；bridge 模式可配桥表
- [ ] 调 US-106 映射 API，变更后整体重渲染
- [ ] Typecheck / lint 通过
- [ ] 使用 dev-browser skill 在浏览器中验证

#### US-204：连接预检面板 + 日期歧义弹窗
**Description:** 作为客户，入库前我要看到 🟢🟡🔴 预检结果，并一次性确认歧义日期格式。

**Acceptance Criteria:**
- [ ] 「预检」按钮 → 调 US-107，展示各 spoke 三态徽章 + 覆盖率 + 诊断文案
- [ ] 日期歧义 modal：列出双义列，让用户选 D/M 还是 M/D，保存进 date_decisions
- [ ] 🔴 或必填未齐时，「载入数据」按钮禁用并提示原因
- [ ] Typecheck / lint 通过
- [ ] 使用 dev-browser skill 在浏览器中验证

#### US-205：一键入库 + 进度反馈 + 完成跳转
**Description:** 作为客户，我点「载入数据」，看到入库进度，完成后能直接去跑审核。

**Acceptance Criteria:**
- [ ] 「载入数据」调 US-108 ingest 端点，SSE 展示进度条
- [ ] 完成后展示入库汇总（病案数、各 spoke 行数）
- [ ] 提供「去审核」入口，跳到引擎点菜并预选刚入库的病案（闭环验证实时性 C）
- [ ] 失败展示错误并允许重试
- [ ] Typecheck / lint 通过
- [ ] 使用 dev-browser skill 在浏览器中验证

## 5. Functional Requirements（新表结构建议）

> 落 142，`app_` 前缀，多租户。可在 US-101 实施时微调列名。

- **FR-1 `app_dataset`**（接入批次 / 数据集，替代 Javert 进程内会话）
  `id, account_id, tenant_id, name, status(uploading|mapping|preflight|ingesting|ingested|failed), hospital_code, row_counts(JSON), preflight(JSON), node_positions(JSON), created_at, ingested_at`
- **FR-2 `app_dataset_file`**（数据集内每个上传文件）
  `id, dataset_id, filename, storage_ref, spoke, n_rows, columns(JSON), sample_rows(JSON), classify_meta(JSON), uploaded_at`
- **FR-3 `app_field_mapping`**（每 spoke 映射配置）
  `id, dataset_id, spoke, key_mode(synth|asis|bridge), bridge_config(JSON), field_map(JSON: {语义字段:{file,col,auto}}), date_decisions(JSON), updated_at`
- **FR-4 `app_patient`**（上传病案登记，多租户版 `app_demo_patient`）
  `patient_id, dataset_id, tenant_id, account_id, name, dept, current_filing(JSON: {main_diagnosis,surgeries}), meta(JSON), created_at`
- **FR-5 `app_ingest_record`**（病案明细统一表，喂引擎取数）
  `id, dataset_id, tenant_id, patient_id, spoke, row_json(JSON 按 spoke output_schema), event_time, created_at`；索引 `(tenant_id, patient_id, spoke)`
- **FR-6** 上传支持 CSV（分隔符嗅探）与 Excel；只抽表头 + 采样，避免大文件全量入内存。
- **FR-7** 自动归类基于「必填字段别名覆盖率 + 患者键硬门槛」；归类可被用户覆盖。
- **FR-8** 字段映射首次按 `field_alias` 自动预填，用户可改；映射、日期裁决、节点位置全部持久化。
- **FR-9** 连接预检按 `id_form` 形态感知计算覆盖率，输出 🟢🟡🔴 + 可执行诊断。
- **FR-10** ETL 三层转换：列映射（含文书段落拆分）→ manifest 驱动 + 常量列 → 键归一(synth/asis/bridge) + 日期 ISO 归一。
- **FR-11** 入库两道闸：必填齐 + 预检非 🔴；重跑幂等（先清后写）。
- **FR-12** 入库后病案并入 Javert / Reconfirm 点菜 options，受租户 + 白名单约束，无需重启即时可见。
- **FR-13** 全程多租户隔离：任何接入/数据资源按 `tenant_id` + `account_id` 过滤。

## 6. Non-Goals（本期不做）

- **不做**真正的流式接入（消息队列 / 持续推流 / 增量 CDC）；"实时"指自助上传 + 低延迟可审（A+C），仍是批量文件。
- **不做**外部引擎的重型改造——但路线 A′ 需在 Javert / zadig_agent 两仓各加**一个轻量 `POST /reload` 端点**（刷新 overlay 缓存），这是双引擎实时的必要配对改动（§7），不属本 bff 仓但在特性范围内。
- **不做**数据库直连导入（JDBC / SQL 拉取）；本期仅文件上传。
- **不做**化验 / 检查（labs / examinations）的端到端审核闭环（spoke 定义保留，但引擎工具接入不在本期）。
- **不做**上传数据的权限分级 / 审批流 / 脱敏；先打通主链路。
- **不做**Javert 的工作台（`/workbench`）样式迁移。
- **不复用** Javert 的 Vanilla JS 前端，全部用 React 新写。

## 7. Technical Considerations

- **引擎供数桥（已定：路线 A′ — overlay CSV + reload 钩子）**：勘查证实**两个引擎都从 CSV 文件读病案数据，不是 142 表**：
  - Javert 读 `data/case_notes.csv`、`data/patients/shi_fee.csv`、`shi_zd.csv`、`shi_ss.csv`——懒加载 + 进程缓存，**支持 `data_import/` overlay**。
  - Reconfirm 读 `data/case_notes/case_notes.csv`、`data/patients/shi_fee.csv`——**启动时全量载入内存**。
  - 142 SQL Server 只有 `intake_*`（中转桥）+ `Javert_audit_runs` / `drg_reconfirm_audit`（审计结果），**没有引擎读的病案表**。
  - 方案：`app_ingest_record`（BFF 规范存储）入库时**物化成每 spoke 的 CSV，写进两个引擎的 overlay 目录**，并**调各引擎一个轻量 reload 端点刷新缓存**。CSV 列对齐 `output_schema`，患者键形态遵循 `id_form`。
  - **实时性(C)关键**：Reconfirm 启动载入内存，不 reload 就看不到新病案——故 reload 钩子是双引擎实时的必要条件（Javert 懒加载+overlay 近实时，缓存也需失效）。
  - **跨仓配对改动**：Javert 仓 + zadig_agent(reconfirm) 仓各加一个 `POST /reload` 端点（与 `engines/javert.py` 已标注的 `run-batch` Q6 外部 change 同类）。bff 侧可先用 mock reload 端点开发测试。
  - 已否决：A″ 纯文件 overlay 不碰引擎（Reconfirm 非实时，不满足双引擎实时）；C′ 引擎加完整收数 API（跨仓改动最大）。
- 复用现有基础设施：`TaskBus`（SSE）、`EngineContext`、租户隔离过滤、SQLAlchemy 同步 Session 范式、`InsufficientBalanceError` 式异常 → HTTP 映射。
- 新依赖：`pandas`（CSV/Excel 解析）、`openpyxl`/`xlrd`（Excel）；评估是否引入 `python-multipart`（FastAPI 文件上传）。
- 原始文件存储：142 `VARBINARY(MAX)` blob 列 vs 服务器/对象存储路径——US-103 内二选一并固定。
- manifest / field_alias / classifier / profiler / preflight / etl 六个模块是「逻辑移植」：算法照搬，IO 从「读 CSV 文件 / 写本地 CSV」改为「读上传文件 / 写 DB」。
- `app_patient` 与现有 `app_demo_patient` 的关系：本期新增 `app_patient` 承载上传病案，引擎 options 取两者并集；不动 demo 表，保证既有演示不回归。

## 8. Success Metrics

- 客户从「上传文件」到「病案可在引擎点菜里选」全程无需工程师介入。
- 用 Javert 现有真实样例（如 song 4701 患者数据）端到端跑通：上传 → 映射（自动预填命中 ≥ 必填字段）→ 预检 🟢 → 入库 → 在两个引擎里选到该病案并出审核结果。
- 接入会话可中断续接（刷新/重登不丢映射）。
- 入库 → 可审核延迟在秒级（命中 live 路径即可跑，无需离线预计算）。
- 跨租户零泄漏：A 租户看不到 B 租户的数据集 / 病案。

## 9. Open Questions

1. ~~引擎供数桥走哪条路线？~~ **已定：路线 A′（overlay CSV + reload 钩子）。** 勘查纠正：引擎读 CSV 文件非 142 表；Reconfirm 启动载入内存故需 reload 才实时。需 Javert/zadig_agent 两仓各加 `POST /reload`（见 §7）。
2. **原始上传文件存哪？** 142 blob 列 vs 对象存储 / 服务器目录。
3. **`app_ingest_record` 用统一 JSON 行表，还是按 spoke 拆 6 张规范表？** 统一表贴合"一张新表"诉求、灵活；拆表对引擎查询性能更友好。本 PRD 默认统一表，可在 US-101 复议。
4. **labs / examinations 两个 spoke**：本期落库但不接审核工具，确认可接受？
5. **入库幂等粒度**：按数据集整体覆盖，还是按 (patient_id, spoke) 增量 upsert？
6. **体验码白名单**：上传病案是否自动并入当前体验码的 `patient_whitelist`，还是上传账户默认可见全部自有病案？
