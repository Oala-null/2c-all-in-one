## Why

公司已有多个面向 B 端交付的医疗 AI 产品(Javert 医保智能审核 + 规则引擎、DRG-Reconfirm 编码反查、GdParse 指南解析…),但每个都是重交付、内网部署、各自的输出格式。缺一个**面向客户的产品化平台**,把这些产品特性以「自助试用 → 转化」的方式推到客户(医保局 / 医疗机构)手里。

本 change 提出该平台(代号 2c 平台,即 `design.md` 中的「智能审核平台」)的 **v1 架构骨架**。核心立意一句话:

> 平台不是「某个产品的 C 端版」,而是一个**引擎无关的疑点中台 + 体验码点菜壳** —— 把每个产品包装成一个「引擎」,所有引擎的输出都归一化成同一种「疑点(`UnifiedFinding`)」,C 端只认这个统一结构。

v1 锚定**两个引擎**以证明引擎无关抽象成立:

- **Javert 智能审核**:用户点菜勾选规则子集 → 跑审核 → 取 `VIOLATION` / `INCONCLUSIVE` 疑点(丢弃 `CLEAN`)
- **DRG-Reconfirm**:空推荐盲评 → 取 `phase1_independent`(AI 独立编码)→ 与病案首页 `current_filing` diff 出编码差异疑点

并对标 zadig_agent `drg_reconfirm_api` 的干净对接契约(同步 HTTP + 版本号 + 审计 + golden 测试)作为引擎适配标准。

## What Changes

- **新建 BFF / 编排层(Python/FastAPI)** —— 平台大脑,含下列 7 个新 capability
- **引擎无关抽象 `EngineAdapter`(6 方法)+ 注册表** —— 新接一个产品 = 实现 6 方法,平台其余零改;`menu_schema()` 驱动前端动态表单
- **统一疑点层 `UnifiedFinding`(三档:`confirmed_issue` / `needs_review` / `info`)** —— 即「把 Javert/reconfirm 冗长输出统一抽取」的 JSON analyzer;只留疑点
- **体验码(点菜的产物)** —— 码绑客户 + token 额度 + 有效期 + 可访问范围(引擎/病案白名单);点菜是进去后的任务动作;可选预装一盘菜
- **token 钱包计量** —— 计费按 output token;预计算时记录每条结果 `cost_tokens`,消费时按记录值扣;客户端包装成积分/Credits
- **全量预计算** —— 离线把(demo 病案 × `validated`+`ready` 的 P0/P1 规则)跑一遍存库;点菜=拼装+过滤预算结果,运行时**零 GPU、毫秒级**;预计算一跑兼作规则验证门(只把干净命中的子集上菜单)
- **异步任务 + SSE** —— 统一执行模型;轻量 DB job 表 + worker 池,不引入 MQ
- **双入口** —— 免码注册(SaaS)+ 体验码(trial),**共用 token 钱包**
- **前端**沿用现有 React/Vite/shadcn 原型 + `design.md`,改造接 BFF

## Capabilities

### New Capabilities

- `engine-adapter` —— 引擎适配器契约 + 注册表 + Javert/Reconfirm 两个适配器
- `unified-finding` —— `UnifiedFinding` 三档 schema + Normalizer(含 reconfirm diff 派生)
- `experience-code` —— 体验码生成/校验/范围绑定/状态机/可选预装菜
- `token-wallet` —— token 计量 + `cost_tokens` 扣减 + 积分展示
- `precompute` —— 离线预计算 + 运行时拼装/过滤 + 策展验证门
- `task-orchestration` —— 异步任务生命周期 + worker 池 + SSE
- `tenancy-and-access` —— 双入口(注册 + 体验码)+ 角色 + 租户隔离

### Modified Capabilities

- **(外部依赖 · Javert 仓库)** Javert Web API 需新增 `POST /run-batch`(点菜多规则,复用现成 `_run_parallel`)+ runner 累加 `completion_tokens` 入 `AuditResult`。本 change **不**含 Javert 侧 spec delta,应在 Javert openspec 起独立 change(见 design.md Open Questions Q6)。
- **(外部依赖 · zadig_agent 仓库)** Reconfirm 近乎零改;可选在 `metadata` 暴露 `completion_tokens` 供计量。

## Impact

- **前端**(`src/`,改造):引擎市场(2 卡片)/ 任务向导(schema 驱动)/ 任务详情(疑点卡片 + 三档徽章 + 双链证据)/ 演示控制台(生成码)/ 积分钱包 / 双入口登录
- **BFF**(全新代码,主要工作量):auth + 体验码 + token 钱包 + 任务编排 + 适配器注册表 + Normalizer + 预计算库 + 结果持久化
- **Javert 侧**(小改,外部 change):`/run-batch` ~130 行 + token 采集
- **Reconfirm 侧**:近乎零改
- **离线预计算脚本**(新建,借鉴 Zadig `precompute_demo.py`):约 10 病案 × 119 规则 = **1190 次单规则跑** + 10 次 reconfirm 盲评(一次性离线,唯一吃 GPU 环节)
- **数据安全 / 部署**:v1 用预置 demo 病案,**无 Ingestion**;部署拓扑(独立演示实例 vs 复用生产)与 demo 病案脱敏 —— 见 Open Questions,本 change 未定
- **零破坏**:不改 Javert `audit_runs` schema、不改 reconfirm API schema、不改任何 LLM 网关(`192.168.31.62:30000`)
