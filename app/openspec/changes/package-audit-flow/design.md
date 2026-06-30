## Context

现网前端（`App.tsx` → BFF）跑的是「积分充值 + 引擎市场 + 算力费(token)/疑点价值费分层计价 + 选单个患者点菜实时出结果」。团队对齐的原型是另一套：自定义组合/预设套餐 → 激活码（预付份数）→ 自助上传批量病案 → 脱敏 → 按套餐细项跑批 → 单患者合并详情 + 批次总览。`mockData.ts` 里那套套餐/细项数据已无人引用（孤儿）。本变更把前端切到原型模型。

约束与现实：
- **引擎可打碎程度不对称**：Javert 按单规则调用（R101/R305/R508/RD12，分组 M1–M8），天然模块化、可逐条独立跑；reconfirm 是**一次** review 调用返回主诊断 + 手术 ACCEPT/REJECT，无法真拆成两次。
- **脱敏无模型边界**：Lethe `core/profile.py` 是纯 pandas（EDA 白送），但其**列分类**与**自由文本 PII span 抽取靠 LLM**。用户要「不需模型介入」。
- **现有可复用件**：Lethe profile 思路、`components/ingestion/` 四步向导、`engine-native-result-panels` 引入的 `JavertResultPanel`/`ReconfirmReportPanel`/`SourceComparePanel`/`PatientOverviewPanel`。
- 用户三项拍板：**混合实现**（前端先行+Mock+预留接口）/ **每码份数配额**（任务绑激活码）/ **两层细项**（营销分类+真规则）。

## Goals / Non-Goals

**Goals:**
- 把团队对齐的购买→上传→跑批→结果整条 click-through 在 `app/` 前端跑通、可点透。
- 计价切到「按份/包 flat + 激活码份数配额」，价格歧视靠套餐档而非信息价值。
- 商城细项**诚实**映射到真实引擎能力，跑批不露馅。
- 自助数据接入：规则脱敏（无模型）+ 三路字段对齐，逻辑通顺不打架。
- 单患者一页聚合 Javert + reconfirm 多引擎结果。
- 数据层 Mock 先行，但 `lib/api` 留可插拔契约，BFF 随后无痛接入。

**Non-Goals:**
- 不在本变更强制改 BFF（激活码签发、份数钱包扣减、批量多引擎编排、批次聚合属后端轨道，另立）。
- 不动登录/鉴权与 142 既有患者通道。
- 不实现真 DRG/DIP 分组器（stub，标「即将上线」+ Mock）。
- 不做自由文书非模式化 PII 的模型脱敏（仅留显式可选开关位）。

## Decisions

### D1. 实现策略：混合（前端先行 + Mock + 单点可插拔契约）
所有新数据流（激活码、份数钱包、脱敏画像、跑批进度、批次聚合）经 `lib/api.ts` 单点；先给 Mock 实现，类型与真接口同源同签名，BFF 就绪后逐个替换实现、不改调用方。
- **备选**：纯 Mock（永远连不上真引擎）；直接接 BFF（需先做大后端改造，慢、阻塞前端 demo）。选混合：最快拿到可点透 demo 又不锁死真接入。

### D2. 计价：按份 flat（单价 = Σ勾选细项 × 折扣），消费与 token/疑点解耦
细项单价只参与**计算套餐每份单价**与**决定跑什么**；购买后一个患者跑完 = 扣 1 份，无论该套餐含几个细项、产出几个疑点、烧多少 token。
- **调和「打碎按细项跑」与「flat 按份」**：两者不冲突——细项是**定价构成 + 跑批编排**单位，份是**消费**单位。
- **备选**：现状分层（算力费+疑点价值费）——用户明确弃用；按疑点计费——激励造假、客户不可预算。选 flat：透明、可预付、价格歧视落在套餐档。

### D3. 钱包：激活码 = 份数配额，任务绑码
```
激活码 = { code, package(细项集 subItemIds), quota_total N, quota_used, unit_price, expiry }
钱包视图 = 激活码列表（套餐名 · 剩余/总份数 · 有效期）  [+ 可选顶部总剩余份数汇总]
```
新建任务输码 → 任务继承 `package` 与 `remaining = quota_total - quota_used`；导入患者数 `P > remaining` → 报错「剩 M 份，超出 P−M，请购买」+[去商城]。跑完扣 `quota_used += 跑成功份数`。
- **备选**：全局份数余额（弱化激活码存在感，与截图 0/100 份+有效期不符）；¥金额钱包（与「显示份数余额」设想偏离）。选每码配额：贴合截图、超额语义清晰、天然支持多套餐并存。

### D4. 两层细项目录：营销分类（Layer1）→ 真规则细项（Layer2）→ 引擎
每个 Layer2 细项诚实绑定一个可独立跑的引擎能力；自定义组合按 Layer2 勾选，预设套餐跨分类捆绑打折。

| Layer1 营销分类 | Layer2 真细项 | 引擎/实现 | 可独立跑 |
|---|---|---|---|
| 🧬 编码与分组复核 | 主诊断编码复核 / 手术操作编码复核 | reconfirm（**同一次** review） | 一次调用，展示分两块 |
|  | 高/低套分组风险 | reconfirm + 分组比对 | 随 reconfirm |
|  | DRG/DIP 分组校验 `即将上线` | dip stub → Mock | 占位 |
| 🛡 费用合规监测 | 重复收费/串换/虚构/超标准/高套身份/药品限定/耗材限定 | Javert M1·M3·M5·M4·M7·M8 单规则 | ✅ 每条独立 |
| 🩺 诊疗合理性审核 | 过度·无指征检查/过度诊疗/超量·无指征用药 | Javert M2·M6·M8 单规则 | ✅ 每条独立 |
| 📊 费用专项分析 | 费用结构/同类对比/重点监控品种 | 统计（SQL/前端聚合，无引擎） | ✅ 便宜/赠送 |

- **价格歧视杠杆**：Javert 侧天然多细项（逐条勾选越贵）；reconfirm 侧诚实做成「编码复核」单卖点（内部一次跑）；套餐折扣引导走包。
- **reconfirm 拆分是展示口径**：「主诊断/手术编码复核」两个 Layer2 共用一次 review 调用；勾选任一都触发整次 reconfirm，展示时只显示对应区块，计费 flat 不受影响。

### D5. 脱敏：纯规则（无模型）为默认，AI 深度脱敏为可选
复用 Lethe `profile.py` 思路做 EDA（dtype/n_unique/top-k 样本/正则命中：身份证 18·15 位/手机/邮箱/邮编）。列级策略仅三种纯规则：`keep` / `hash`(sha256+salt 前缀，住院号等标识) / `regex-redact`(模式化 PII 打码)。自由文书里姓名/地址等**非模式化 PII** 需模型，做成显式「AI 深度脱敏」开关，默认关并明示边界。
- **备选**：照搬 Lethe 全流程（LLM 列分类 + span 抽取）——违反「无模型」。选规则默认 + AI 可选：满足无模型诉求，又不丢真需深度脱敏的客户。

### D6. 数据接入：一条主干（脱敏必经）+ 三路字段对齐
```
上传 → ①EDA+规则脱敏（必经隐私闸）→[下载 脱敏数据+标准模板][下载 API 文档]
      → ②字段对齐三选一：
          A 模板对齐：表头与标准字段全命中（尤其用了我们模板）→ 自动解映射 → 可一键跳过
          B 字段映射：Scriv/MappingStep（✨已有自动猜）→ 部分命中时必填、预填猜测
          C API 直推：机构按文档推数据 → 不走此 UI（离线/异步）
      → ③连接预检（患者键重叠率）→ ④一键入库 → 关联任务
```
- **「Scriv 可跳过」的真义**：不是关校验，而是表头全命中时自动把映射解好、UI 显示「已自动对齐，可跳过」一键直达入库。脱敏是必经，对齐方式才分叉——三路不打架。
- **下载模板** = 一个动作下载两物：客户的脱敏后数据 + 我们的「仅表头」标准模板。**下载 API 文档** = 我们的标准字段规格。

### D7. 单患者详情：去引擎闸，多引擎结果合并为 Tab
一个套餐可同时含 Javert 细项 + reconfirm 细项 → 一个患者跑出两边 → 详情页按「买了哪些细项」决定显示哪些 Tab：
```
顶部条：患者ID · 姓名(脱敏) · 性别年龄 · 主诊断 · DRG组 · 总费用 · 风险分 · 消耗份数
[Tab] 病案概览  PatientOverviewPanel
[Tab] 审核明细  JavertResultPanel（M1–M8 违规·置信度·AI 推理·证据）   ← 含 Javert 细项才有
[Tab] 编码复核  ReconfirmReportPanel（主诊/手术 ACCEPT/REJECT）       ← 含 reconfirm 细项才有
右侧抽屉：原始文书 / 费用明细 / 检验记录  SourceComparePanel（点证据高亮跳原文）  常驻
```
- **备选**：保持「任务绑死单引擎」（现状）——一患者只能二选一，违背原型。选去闸合并：组件全现成，只去掉 engine 分流闸、改为按购买细项组装 Tab。

### D8. 跑批编排 + 进度按购买分类动态推进
任务的购买细项 → 编排为：Javert 多规则 run-batch（合并所选 M1–M8 规则）+ reconfirm 复核（若含编码细项）+ 统计聚合。进度条阶段 = 购买到的营销分类映射（数据解析→编码复核→合规审查→诊疗合理性→生成报告），未购买阶段不渲染。DRG/DIP 用 Mock 占位推进。

### D9. 与 engine-native-result-panels（活动变更）的关系
**复用**其引入的四个原生面板组件（去引擎闸后组合进 D7 的 Tab）。**取代**其计价定位：该变更把 reconfirm 设为纯算力费、Javert 走分层；本变更整体改为 flat 按份，分层计价在前端侧不再使用（后端 `app_pricing_catalog` 改按份目录属后端轨道）。两变更不冲突：一个管「引擎原生怎么展示」，一个管「怎么卖、怎么扣、怎么进来」。

## Risks / Trade-offs

- **[Mock 与真 BFF 漂移]** → `lib/api.ts` 单点契约，Mock 实现与 TS 类型同源；真接口同签名替换，调用方零改动；契约字段对齐 `bff/README.md` 既有命名。
- **[规则脱敏漏非模式化 PII]**（自由文书里的姓名/地址）→ 明示边界文案 + 提供「AI 深度脱敏」可选开关；规则侧覆盖身份证/手机/邮箱/邮编（redact）+ 住院号（hash）。
- **[reconfirm 不可真打碎]** → 诊断/手术两细项共用一次 review；展示分两区块、计费 flat 不受影响；文案不暗示「分别跑」。
- **[按份 flat 与真实成本倒挂]**（个别患者文书极长、token 爆）→ 定价目录留单价调节位；后端接入时可加「按规模档」或限制单份文书量；本期 Mock 不暴露成本。
- **[多引擎扣份口径]** → 约定 1 患者跑成功 = 扣 1 份（套餐价已含全部细项），不按引擎/细项次数叠扣，避免客户困惑。
- **[与现网并存]** → 路由层切换，新流程不破坏登录/142 通道；可灰度。

## Migration Plan

1. 前端 Mock 先行：复活/改造 `mockData.ts` 为「细项↔引擎映射 + 定价 + 激活码 + 批次」数据源；`lib/api.ts` 加 Mock 实现。
2. 按页面落地（商城→结算/激活码→任务中心→上传/脱敏/对齐→跑批→结果/总览），每页可独立 click-through。
3. `lib/api.ts` 真接口逐个替换 Mock（后端轨道就绪后），调用方不动。
4. **回滚**：本变更是前端独立改动（不动 BFF/142），`git revert` 即回现网积分模型；并存期路由可切回。

## Open Questions

- **份数定义**：默认「1 份 = 1 患者（含套餐全部细项）」。需确认是否存在「按细项叠扣」诉求（当前设计否）。
- **最终定价数字**：细项/套餐单价为占位（DB 驱动），待业务定档；折扣档（9/85/8 折）可调。
- **激活码叠加**：默认单码绑单任务；是否允许一个任务消耗多码拼份数？（当前否，超额引导再买）
- **批次总览数据源**：CMI/例均盈亏依赖 DRG 分组 + 费率/权重表，本期 Mock；真值需后端补分组器与费率配置。
- **DRG/DIP「即将上线」呈现**：是灰显不可勾，还是可勾但跑批 Mock 占位？（实现取灰显不可勾、价格 — + 即将上线徽章）

## 后端轨道待办清单（前端已落地 Mock，供后续对接）

前端经 `src/lib/api.ts` 的 `pkgApi` 单点暴露契约，Mock 实现在 `src/lib/packageMock.ts`（localStorage）。替换为下列 BFF 接口时调用方零改动，命名对齐 `bff/README.md` 既有风格（`app_*` 表）：

| 接口 | 入参 / 出参 | 落库（建议 `app_*` 表） | 替换的 Mock |
|---|---|---|---|
| `POST /api/activation-codes` | {pkg 细项集, 份数 N, 单价} → ActivationCode | `app_activation_code`(code,pkg,quota_total,quota_used,unit_price,expiry,account_id) | `issueActivationCode` |
| `GET /api/activation-codes` | → ActivationCode[] | 同上（按账户过滤） | `useActivationCodes` |
| `POST /api/activation-codes/validate` | {code} → {ok, code\|reason} | 校验存在+未过期+有余份 | `validateCode` |
| `POST /api/batch-tasks` | {code, name} → BatchTask | `app_batch_task`(继承 code 的 subItemIds) | `createBatchTask` |
| `POST /api/batch-tasks/:id/ingest` | {patient_count P} → 200/422 | 写 P；P>剩余份数 422 | `setIngested` |
| `POST /api/batch-tasks/:id/run` | → BatchTask(SSE 进度) | 编排 Javert run-batch(多规则合并) + reconfirm review(诊断/手术共用一次) + 统计；**按成功患者数 flat 扣份**（每患者 1 份，事务内 `quota_used += K`） | `completeBatch` |
| `GET /api/batch-tasks/:id` | → BatchTask{cases, stats} | 批次聚合 | `getTask` / `genStats` |
| 单患者详情 | → PatientDetail(多引擎) | 复用任务级 `native_result`（Javert {results,overview} + reconfirm review + source） | `getPatientDetail` |

补充工作：
- **计价目录改按份**：`app_pricing_catalog` 从「算力费+疑点价值费分层」改为「细项每份单价 + 套餐折扣」目录（OQ-2 待业务定档）。
- **批次总览真值**：CMI / 例均盈亏依赖 DRG 分组器 + 费率/权重表（当前 Mock `avgCmi=1.28`、`feeStructure` 占位）。
- **脱敏入库**：前端规则脱敏（确定性，哈希同盐可连接）已足够；自由文书非模式化 PII（姓名/地址）需「AI 深度脱敏」模型，当前仅留开关位。
- **份数扣减并发**：`run` 扣份须事务/行锁，避免多任务并发同码超扣（MSSQL 布尔过滤注意 `== True` 不用 `.is_(True)`，见 `app/CLAUDE.md` 红线）。
