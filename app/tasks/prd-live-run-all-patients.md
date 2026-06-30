# PRD: 全量患者实时跑通（Javert + zadig_agent 实时审核）

> 关联：本平台总 PRD `app/tasks/prd-yibao-audit-platform.md` / `app/prd.json` / `bff/README.md`。
> 本 PRD 聚焦其中**引擎实时运行**这条切面，是总 PRD 的增量切片，不重述鉴权/钱包/订单等已验收能力。

## 1. Introduction / 概述

平台已经具备「BFF ↔ 双引擎（Javert 审核 `:8090`、zadig_agent DRG-Reconfirm `:18080`）」的完整链路：`create_task` 命中预计算则**秒出**（零 GPU 拼装），否则走 `source="live"` 入 `WorkerPool` 调真引擎 SSE。但当前**患者只藏在每个引擎的 `menu_schema` 表单选项里**（`_patient_options` → `app_demo_patient` 的十几个种子病案），没有独立的「患者花名册」接口，前端也没有一个「列出所有患者 → 点一个 → 实时跑出来」的入口。

本特性要做的事：**把引擎本地 CSV 里所有已导入的患者（≈3000）暴露成一个可点选列表，前端随便点一个患者就能（在引擎在线时）实时跑出结果**。先用「能跑通」作为唯一目标——演示阶段实时跑免费、不挑患者、不依赖预计算是否存在。患者来源直接**复用 Javert / zadig_agent 读取的同一批本地 CSV**（`shi_fee.csv` + `case_notes.csv`），不碰 142 DB——未来统一到数据中台表结构这段暂放。

**核心场景**：运营/演示者打开患者列表 → 看到全量患者（demo/已预计算的打徽章）→ 点某患者的「实时审核」按钮 → 看到 SSE 进度条 → 看到引擎原生结果（Javert 审核明细 / reconfirm 编码复核报告）。

## 2. Goals / 目标

- **G1 暴露全量患者**：新增 `GET /api/patients`，**复用引擎本地 CSV**（`case_notes.csv` 住院号 + `shi_fee.csv` bah）返回**所有可跑的已导入患者（≈3000）**，每个标注 `is_demo` / `has_precompute`（按引擎）/ `runnable_engines`。
- **G2 一键实时跑**：前端患者列表中任一患者，点按钮即创建任务并实时跑（沿用「有预计算先秒出，否则实时」逻辑，**不强制 force-live**），SSE 出进度 + 原生结果。
- **G3 全量可跑性验证**：提供一个验证脚本/清单，遍历全部患者 × 引擎，确认每个都能跑出非空结果（或给出明确的「该患者该引擎不可跑」原因），交付一张「跑通率」表。
- **G4 演示免费 + 引擎在线门**：本阶段实时跑**不扣费/不被余额拦截**；引擎离线时按钮置灰并给明确错误，**不做 mock 兜底**（结果必须来自真引擎）。

## 3. User Stories / 用户故事

### US-001: 复用引擎本地 CSV 作为患者花名册来源（BFF）
**Description:** As a developer, I want the patient roster to come from the SAME local CSVs the engines read (not the 142 DB) so every exposed patient is genuinely runnable, and the future data-middle-platform swap stays a one-class change.

**已查实（实现直接用，无需再探）：**
- **权威 patient_id = 短码**（如 `J66252` / `K03341`），三处一致：① `case_notes.csv` 的 `住院号` 列；② `shi_fee.csv` 的 `bah`（`H31010600042-J66252`）去 `H...-` 前缀后的后缀；③ 现有 BFF `DemoPatient` id。zadig_agent 用 `str.contains(patient_id)` 匹配 bah。
- **文书表** `case_notes.csv`：列 `住院号,事件时间,阶段,子阶段,内容,来源文件`（UTF-8 BOM），distinct 住院号 **≈ 3062** → 这是「干净短码」全集，作 roster 主键来源。
- **费用表** `shi_fee.csv`：患者键 `bah`，distinct **≈ 3309**；canonical 副本字节一致（md5 `4c843c04…`）：`zadig_agent/data/patients/shi_fee.csv` = `Javert/data/shi_fee.csv` = `Zadig/data/patients/shi_fee.csv`（`Javert/data_import/shi_fee.csv` 是另一份，不用）。
- **引擎配置参照**：zadig_agent `src/paths.py`（`data/patients/shi_fee.csv` + `data/case_notes/case_notes.csv`）；Javert `configs/llm.yaml`（`fees_file: shi_fee.csv` / `notes_file: case_notes.csv`）。
- **病案首页 GT（供 reconfirm 拼 `current_filing`）**：`shi_zd.csv`（主诊断 `maindiag_flag=1` + `diag_code`/`diag_name`/`ba_id`）+ `shi_ss.csv`（主手术 `main_oprn_flag=1` + `oprn_oprt_code`/`name`/`ba_id`）；位置 `Zadig/data/ground_truth/`（= `Javert/data_import/`）。**已查实覆盖：主诊断 100%（3062/3062）、主手术 94.5%（167 内科患者无手术，`surgeries:[]` 合法）**。

**Acceptance Criteria:**
- [ ] 新增 `PatientRosterProvider`（BFF 内一个**可替换抽象**，后续数据中台只换实现）：读 `case_notes.csv` 的 `住院号` 为 canonical patient_id 全集；left-join `shi_fee.csv`（bah 去前缀）补 `has_fee` 标记
- [ ] CSV 路径走配置（env `BFF_ROSTER_NOTES_CSV` / `BFF_ROSTER_FEE_CSV` / `BFF_ROSTER_ZD_CSV` / `BFF_ROSTER_SS_CSV`），默认指向 canonical 副本绝对路径；文件缺失/未配置时**回退到现有 sqlite demo 集**（`demo_patients.json` + `EXTRA_DEMO_PATIENTS`）不崩
- [ ] provider 暴露 `build_current_filing(patient_id)`：从 `shi_zd`(主诊断) + `shi_ss`(主手术) 拼 `{main_diagnosis, surgeries[]}`，无手术返回 `surgeries:[]`（喂 reconfirm review 模式，替代 `DemoPatient.current_filing`）
- [ ] patient_id 规范化函数：`bah` → 去 `^[^-]*-` 前缀取短码，确保与 `case_notes.住院号` / 引擎运行入参 / `DemoPatient.patient_id` 三者一致（含 `J66252`/`K03341`）
- [x] 只读探查脚本 `bff/scripts/probe_patient_roster.py`：打印 notes/fee distinct + 交集 + GT 覆盖 + 样例，写 `out/patient_roster.csv` + `out/no_surgery_patients.txt`，断言 demo 锚点 + 主诊断 100%（exit 码可 CI 断言）
- [ ] 单测：provider 在 fixture 下返回非空、含短码 id、含 `has_fee` 标记
- [ ] Typecheck / lint passes

**已实测（2026-06-17 跑 probe 脚本，exit 0）：**
- **master 可跑全集（文书∩费用）= 3061**（≠ 单表数：247 个有费用无文书、1 个有文书无费用 → 跑不了，已排除）。
- master 内：主诊断 **3061 / 100%**；主手术 **2894 / 94.5%**；**无主手术 167（5.5%）= 内科/保守患者**，名单已落 `out/no_surgery_patients.txt`。
- 故 **Javert 可跑 3061 全量；reconfirm 也可跑 3061**（主诊断恒有；167 个 `surgeries:[]` 合法只复核诊断）。三个 demo 锚点齐。

### US-002: 新增 `GET /api/patients` 全量患者花名册接口（BFF）
**Description:** As a frontend, I want a single endpoint that lists every imported patient with run-relevant flags so I can render a pickable patient list.

**Acceptance Criteria:**
- [x] `GET /api/patients` 返回 `PatientView[]`，字段含 `patient_id`(短码) / `name`(仅 demo/种子有，其余空) / `dept`(从 fee `bilg_dept_name` 取首条) / `is_demo`(在 `app_demo_patient` 中) / `has_fee` / `has_main_diagnosis` / `has_main_surgery` / `has_precompute`(按 `engine_id`，join `app_precompute_result`) / `runnable_engines`(数据层面可跑引擎)
- [x] 数据源用 US-001 的 `PatientRosterProvider`（本地 CSV，3061），**不再受 demo 白名单裁剪**
- [x] 鉴权沿用 `current_principal`；trial 体验码账户仍按其 `patient_whitelist` 过滤（保持现有范围门语义）
- [x] 支持 `?limit/offset` 分页或一次性返回（默认全量）；`runnable_engines` 仅含已建模引擎（javert/drg_reconfirm，不臆断 stub）
- [x] 新增 `bff/tests/test_patients.py`（6 例：CSV 路径 master∩、空手术合法、端点、分页、demo 回退、trial 白名单）+ fixture CSV
- [x] pytest 全绿（70 passed）；本项目无 ruff/mypy，pytest 即门

**DONE 2026-06-17**：`config.py`(+4 roster env) + `services/roster.py`(`PatientRosterProvider`，CSV 懒加载+缓存，缺文件回退 DemoPatient) + `schemas/api.py`(`PatientView`) + `routers/patients.py` + `main.py` 挂载。**真起服务实测**（sqlite + register token）`GET /api/patients` → **3061 条**，主诊断 3061 / 主手术 2894 / 无手术 167，与 probe 一致；`J66252` dept=甲状腺乳腺科病房、`runnable_engines=[javert,drg_reconfirm]`（已修 stub dip_grouping 泄漏）。

### US-003: 放开患者选择范围，保证任一患者可创建实时任务（BFF）
**Description:** As a user, I want to create a task for ANY imported patient (not just whitelisted demo patients) so the run isn't artificially limited.

**Acceptance Criteria:**
- [x] `create_task` 接受花名册内任一 `patient_id`；无预计算 → `source="live"`（沿用「有预计算先秒出否则实时」）
- [x] javert `_patient_options` + reconfirm `_gt_patient_options` 改读 `PatientRosterProvider`（去掉只读 `DemoPatient` 硬限制），与 `/api/patients` 一致
- [x] reconfirm `_fetch_current_filing` 改用 `roster.build_current_filing`（回退 DemoPatient），全量患者可拼首页码
- [x] 花名册外 `patient_id` → `ValueError`（路由转 400），文案「不在可跑花名册（引擎无文书/费用数据）」
- [x] pytest 覆盖：花名册外患者建任务 400；javert 菜单列花名册；reconfirm 空手术合法
- [x] Typecheck passes（pytest 76 全绿）

**DONE 2026-06-17**：`engines/javert.py`+`engines/reconfirm.py`（下拉/首页码改走 roster）+ `services/tasks.py`（create_task 加花名册门）。

### US-004: 演示阶段实时跑免费（不扣费 / 不被余额拦截）（BFF）
**Description:** As an operator, I want live runs in this demo phase to be free so "make everything runnable" isn't blocked by wallet balance.

**Acceptance Criteria:**
- [x] `BFF_DEMO_FREE_LIVE`（config 默认 `True`，app 运行时开），开启时：跳过余额预检 + 结算计 0 + 钱包记 `demo_free` 0 流水留痕
- [x] 秒出 + 实时两条路径**一致免单**（`_complete_assembled` / `_run_live_blocking` 都传 `free`）
- [x] 关闭开关回到分层计费（测试默认关，现有计费用例全绿不破）
- [x] pytest：开 → 任务 `consumed_tokens=0` + 台账 0 + `demo_free` 流水；关 → 原 402 语义
- [x] Typecheck passes

**DONE 2026-06-17**：`config.py`(开关) + `services/settlement.py`(`free` 分支) + `services/wallet.py`(`record_demo_free`) + `services/tasks.py`(跳预检 + 传 free)。**实测**：开关开时 J66252 一键 javert → `consumed_tokens=0`。

### US-005: 健康/连通门——引擎在线才放行实时跑（BFF）
**Description:** As a user, I want clear engine-online status and a hard gate so I never get a fake result when an engine is offline.

**Acceptance Criteria:**
- [x] 新增 `GET /api/engines/health`：`{engine_id: {online, latency_ms, checked_at}}`，TTL 10s 缓存，探活 javert/reconfirm
- [x] live 任务执行前 `engine_health.is_online` 硬门：离线 → `failed` + 文案「…引擎离线，请确认其服务可达…（不返回模拟结果）」，**绝不 mock**
- [x] **设计调整**：`runnable_engines`(US-002) 保持「数据层面可跑」（确定性、不每患者探活）；**在线状态由 `/api/engines/health` 单独给，前端 AND**（避免 list 端点 3061× 探引擎）。已在 PRD 记录此偏离
- [x] pytest：monkeypatch `is_online=False` → `_run_live_blocking` 后任务 `failed` 且文案含「离线」
- [x] Typecheck passes

**DONE 2026-06-17**：`services/engine_health.py`（探活+TTL 缓存）+ `routers/engines.py`(`/health`) + `services/tasks.py`(live 门)。**实测**：reconfirm 离线时 `/api/engines/health` 返回 `online=False`，前端 reconfirm 按钮置灰、巡检脚本标 `skip(引擎离线)`。

### US-006: 前端「患者列表页」——展示全量患者 + 徽章 + 引擎在线状态
**Description:** As an operator, I want a page listing all imported patients with badges so I can pick one to run.

**Acceptance Criteria:**
- [x] 新增 `app/src/pages/PatientsPage.tsx` + 路由 `/patients` + Navbar「病案库」入口（**仅新增页，不动既有页面/组件**，符合 §11 限定例外）
- [x] 每行展示 `patient_id` / `name` / `dept` + 徽章：`Demo` / `可秒出` / `含主手术`-or-`内科·无手术`；顶部引擎在线状态
- [x] `app/src/lib/api.ts` 新增 `patients()` + `enginesHealth()`；`types/api.ts` 加 `PatientView`/`EngineHealth`
- [x] 引擎离线 → 对应运行按钮置灰 + hover 文案；javert 无规则也置灰（防空 rules 400）
- [x] Typecheck/lint passes（`tsc -b` + `vite build` 全绿）
- [x] **浏览器路径已验证**（无 dev-browser，用 vite dev 代理实测）：SPA 加载、`/api/patients` 经代理返 3061、引擎健康 javert 在线/reconfirm 离线渲染正确

### US-007: 前端「一键实时跑」——点按钮创建任务 + SSE 进度 + 原生结果
**Description:** As an operator, I want to click a run button on any patient and watch it run to completion so I can demo real-time auditing.

**Acceptance Criteria:**
- [x] 患者行按 `runnable_engines` 渲染「Javert 审核」/「编码复核」按钮；点击 `POST /api/tasks` 后 `navigate(/task/:id)`
- [x] 结果展示复用现有 `TaskDetailPage`（跳转过去，其已有 SSE 进度 + `native_result` 原生面板），**不在新页内重造**
- [x] Javert 默认规则集 = `GET /api/engines/javert/menu-schema` 的全部 `in_menu` 规则（实测 6 条 R101/R210/R305/R508/R705/RD12）
- [x] 失败（离线/无数据/无规则）→ 按钮置灰或内联红字错误，不卡 loading
- [x] Typecheck/lint passes
- [x] **实测一键运行（经 vite 代理）**：J66252 点 Javert → 任务 `completed`·`assembled`(秒出)·`consumed_tokens=0`·4 findings → 跳 TaskDetailPage

**DONE 2026-06-17**：US-006/007 同在 `PatientsPage.tsx` 实现（列表 + 一键运行 + 跳转复用 TaskDetailPage）。**注意**：非 demo 患者走真 live，当前 javert `/api/audit/run-batch` 在部署引擎上返 **502/404**（部署轨道未上该端点，见 app/CLAUDE.md），故**真·实时跑要等引擎端部署**；秒出路径已端到端验证。

### US-008: 全量可跑性验证脚本 + 跑通率清单（验收闸）
**Description:** As a developer, I want an automated sweep that runs every patient through every engine so we have proof that all existing patient data can run.

**Acceptance Criteria:**
- [x] 脚本 `bff/scripts/verify_all_patients_runnable.py`：遍历 `/api/patients` × `{javert, drg_reconfirm}`，建任务→等终态→断言「completed 且 `native_result` 非空」或记失败原因
- [x] 输出表 `patient × engine → ✅完成(秒出/实时) | ❌失败(原因) | skip(离线/无规则/无数据)` + 各引擎跑通率，写 `out/runnable_report.md`
- [x] `--limit/--all/--engines/--timeout` + 登录/临时注册；**无静默截断**（打印「抽样 N / 全量 M」）
- [x] 离线引擎标 `skip(引擎离线)` 绝不 mock；演示免单开时不耗余额；退出码 0/1/2 可 CI 断言
- [x] **实测**（seeded BFF）：正确抽样 2/3061、reconfirm 离线→skip、javert live→如实记 `502`（部署轨道引擎未上 `/run-batch`，非脚本 bug）

## 4. Functional Requirements / 功能需求

- **FR-1**：BFF 必须新增 `GET /api/patients`，复用引擎本地 CSV 花名册返回全量已导入患者（≈3000，受 trial 白名单约束），每条带 `is_demo` / `has_fee` / `has_precompute(按引擎)` / `runnable_engines`。
- **FR-2**：患者花名册来源必须是引擎实际读取的本地 CSV（`case_notes.csv` 的 `住院号` 作 canonical 短码主键 + `shi_fee.csv` 的 `bah` 去前缀），保证**暴露即可跑**；不查 142 DB（数据中台统一后再换实现）。
- **FR-3**：`create_task` 必须接受花名册内任一 `patient_id`（含非 demo 种子患者）并进入正确路径：有预计算→秒出拼装；无预计算→`source="live"` 调真引擎。
- **FR-4**：当 `BFF_DEMO_FREE_LIVE=true` 时，实时任务跳过余额预检、结算计 0，钱包流水标注「演示免单」；开关关闭恢复现有分层计费。
- **FR-5**：BFF 必须暴露引擎在线状态；目标引擎离线时 live 任务进入 `failed` 并给明确文案，**禁止 mock 兜底**。
- **FR-6**：前端必须有患者列表页，调 FR-1 渲染全量患者 + 徽章 + 引擎在线状态。
- **FR-7**：前端患者行的「运行」按钮必须 `POST /api/tasks` 并用 `taskStream` 订阅 SSE，展示进度与 `native_result`；引擎离线时置灰。
- **FR-8**：必须提供遍历全量患者 × 引擎的验证脚本，产出跑通率报告作为本特性验收闸。
- **FR-9**：Javert 一键运行必须带一组默认规则集（取 `in_menu` 规则或固定安全默认），避免用户被迫先点菜。

## 5. Non-Goals / 非目标

- 不做新的患者**导入/上传**机制（病案 ingestion）；只暴露引擎本地 CSV 里**已存在**的患者。
- **不做数据中台统一表结构**——本阶段直接复用引擎本地 CSV，统一表结构后续单独做（用户明确暂放）；`PatientRosterProvider` 抽象预留切换点。
- 不改引擎本身（Javert / zadig_agent 的算法、端点契约不动）；不改、不复制引擎的 CSV 数据文件（只读复用）。
- 不做 `force_live`「强制绕过预计算」开关——本阶段沿用「有预计算先秒出，否则实时」（用户已确认）。
- 不做生产计费/真实支付联调——本阶段实时跑演示免费。
- 不做引擎离线时的降级/mock 结果——离线即明确失败。
- 不做患者搜索/复杂筛选/排序等高级列表功能（仅基础列表 + 徽章 + 运行，足够演示即可）。

## 6. Design Considerations / 设计

- **复用现有原生面板**：`TaskDetailPage` 已能按 `engine_id` 分流渲染 `native_result`（Javert 审核明细 / reconfirm 编码复核），US-007 直接复用，不重造结果展示。
- **复用 SSE**：`api.ts` 已有 `taskStream(id): EventSource`（token 走 query），前端进度直接订阅。
- **徽章语义清晰**：`已预计算=秒出（零等待）`、`实时=会调引擎有进度条`，让演示者预期一致。
- **§11 前端归属——限定例外**：记忆 `2c-platform-section11-paused` 记录「前端归用户、勿改 app/src」。用户本次授权我改前端，但**严格限定为「仅新增患者列表页」**（含其路由入口 + `api.ts` 新增方法），**不得改动用户既有页面/组件/结构**。运行结果展示尽量复用现有 `TaskDetailPage`（跳转过去），不在用户页面内大改。完成后更新该记忆条目记录此限定例外。

## 7. Technical Considerations / 技术约束

- **引擎连通前提**：Javert `http://192.168.31.62:8090`、reconfirm `http://192.168.31.62:18080`；内网需 `NO_PROXY=127.0.0.1,192.168.31.62,192.168.31.142` 避开代理。运行前 `GET /api/health` 应全绿。
- **患者花名册来源 = 引擎本地 CSV（非 DB）**：canonical `shi_fee.csv`（md5 `4c843c04…`，三处副本一致）+ `case_notes.csv`，经 env 配路径只读载入；`app_*` 平台表（task/wallet/order 等）仍走 DB（sqlite 测试 / mssql 真跑）。patient_id 短码（`J66252`）需统一：`case_notes.住院号` 原样、`shi_fee.bah` 去 `H...-` 前缀、`DemoPatient.patient_id` 原样。
- **DB 后端**：本地 sqlite 跑测试，真跑用 `BFF_DB_BACKEND=mssql` 连 142 zadig（pyodbc + ODBC Driver 18，**默认 sqlite 是空库登不进，必须 mssql** 才有用户/任务/钱包）。
- **现有 live 路径已可用**：`WorkerPool._run_live_blocking` → `adapter.run(patient_id, ...)` → 真引擎 SSE → `normalize` → `native_result`。本特性主要补「患者花名册 + 前端入口 + 免单 + 在线门 + 验证」，不重写执行内核。
- **部署验证铁律**（CLAUDE.md）：任何修复后必须重启 BFF + 用真实请求端到端验证（后端→前端显示），确认新代码在跑、输出非空且正确渲染——不假设热重载/缓存。
- **全中文开发**：注释/日志/文档中文。

## 8. Success Metrics / 成功指标

- 前端患者列表展示数量 **> 现有十几个 demo**（达到本地 CSV 实际患者量级 ≈3000）。
- 随机点选任一患者，**演示阶段 100% 能跑出结果**（有预计算秒出 / 无预计算实时出原生结果），不被余额拦截。
- US-008 跑通率报告：全量患者 × 引擎的「完成率」可量化（目标：在引擎在线下，有临床数据的患者全部 ✅；失败项均有明确归因）。
- 引擎离线时按钮置灰 + 明确错误，**0 次 mock 假结果**。

## 9. Open Questions / 待确认

- **Q1 ✅ 已定**：花名册来源 = 引擎本地 CSV（`case_notes.csv` 住院号 + `shi_fee.csv` bah），patient_id 用短码。数据中台统一表结构暂放。
- **Q2 ✅ 已定**：Javert「一键运行」默认规则集 = 全部 `in_menu` 规则（=`curate_menu` 上架的安全子集，实测 seeded 后 6 条）。菜单 0 规则时前端按钮置灰防空 rules 400。
- **Q3 ✅ 已定**：演示免单**秒出 + 实时两条路径一致免单**（已实现）。
- **Q4 ✅ 已定（够用版）**：前端一次性拉全量 + 基础搜索（病案号/科室）+ 分页「显示更多」(每页 60)；未上虚拟列表，3061 行可接受。后端已支持 `limit/offset`。
- **Q6（新，最关键的对外阻塞）**：**真·实时跑被引擎端阻塞**——部署的 javert 在 `/api/audit/run-batch` 返 502/404（该端点未上线，部署轨道）。秒出路径已通；非 demo 患者要真出实时结果，需先在引擎侧部署该端点（见 `Javert/docs/deployment_192_62.md`）。reconfirm 同理需 `:18080` 在线。
- **Q5 ✅ 已查实**：`current_filing` 对**全部 3062 患者都能拼**——主诊断 `maindiag_flag=1` 覆盖 **100%**，主手术 `main_oprn_flag=1` 覆盖 **94.5%**（167 个内科/保守患者**根本无手术**，`surgeries:[]` 是合法态非缺页）。来源 `shi_zd.csv`(主诊断) + `shi_ss.csv`(主手术)，`ba_id` 去前缀=短码。**实现要点**：① `PatientRosterProvider` 同时载入 `shi_zd.csv`/`shi_ss.csv`，按 `maindiag_flag=1`/`main_oprn_flag=1` 抽主诊断/主手术拼 `current_filing`；② reconfirm 对空手术只复核诊断编码，**不得把空手术当报错/不可复核**；③ 仍待定：是否按 `vali_flag` 过滤无效行（默认不过滤，因主诊断已 100%）。
