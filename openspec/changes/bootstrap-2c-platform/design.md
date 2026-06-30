## Context

本 change 的架构是与团队**逐轮确认**得出的(4 轮、16 项决定)。三个被接入/对标的现有系统:

- **Javert**(`/Users/shane/26er/Javert`):LLM 医保违规审核 + 规则引擎。逐 `(规则, 病案)` 独立产出 `AuditResult`(`verdict ∈ {VIOLATION, CLEAN, INCONCLUSIVE}` + `confidence` + `reasoning` + `evidence[]` + `tool_calls[]` + `gate_tag`)。已有 FastAPI + SSE(`:8090`),CLI 已支持 `--rules R191,R161` 点菜;但 Web API 仅单规则 `/api/audit/run`,**缺批量端点**。156 条规则,`status ∈ {ready, drafting}`(无 validated/abandoned),`priority P0-P3`。
- **DRG-Reconfirm**(`/Users/shane/26er/zadig_agent`):`POST /api/drg-reconfirm`,同步 HTTP,空推荐即可拿 `phase1_independent`(AI 独立编码盲评)。**作为引擎适配的干净契约范本**(版本号 + 审计双写 + L1/L2 缓存 + golden 测试)。
- **前端原型**(本仓库 `src/` + `design/design.md`):React/Vite/TS/shadcn,已设计引擎市场 / 任务向导 / 任务详情 / 演示控制台 / 体验码状态机 / 四种账号模式 / 疑点展示。**前端蓝图已就绪,本 change 主攻后端 + 接入 + 统一层。**

**已知约束**:LLM 网关 `192.168.31.62:30000`(Qwen3.5-35B,sglang)单 GPU,并发约 3-5,与 zadig_agent 共用;Javert 数据(69 万费用 / 35 万文书)是内网真实病患数据,无鉴权。

## Goals / Non-Goals

**Goals:**
- 用两个异构引擎(Javert 点菜审核 + Reconfirm 盲评)证明「引擎无关疑点中台」抽象成立
- 点菜「迅速检查」做到**字面秒开**(预计算 + 运行时零 GPU)
- 体验码 + token 计量驱动「试用 → 转化」GTM
- 统一抽取层(JSON analyzer)把各引擎冗长输出归一成 `UnifiedFinding`,C 端只认一种结构

**Non-Goals(v1 明确不做):**
- ❌ 病案 Ingestion —— v1 只用预置 demo 病案
- ❌ Reconfirm「带外部推荐反查」模式 —— v1 只做空推荐盲评(见 Q7)
- ❌ 真·个人消费者(患者)入口 —— 终端用户是客户机构
- ❌ Javert/reconfirm 引擎内核改动 —— 仅 Javert 加 `/run-batch` + token 采集(外部 change)
- ❌ 重型消息队列(Celery/Redis)—— 轻量 DB job 表足矣
- ❌ 部署拓扑、脱敏、定价比率 —— 见 Open Questions(已 park)

## Decisions

逐项记录(选项 → 选定 → 理由)。D1–D16 为已确认决定。

### D1. 终端用户 = 客户机构自助 + 体验码试用
选项:(a) 客户机构自助 / (b) 真·个人消费者 / (c) 纯内部演示工具。**选 a**:与 `design.md` 的医保局/医院/内部员工角色 + 体验码体系吻合;病案是客户自己的数据,合规压力可控。

### D2. v1 引擎 = Javert(点菜) + DRG-Reconfirm(空推荐盲评)
选项:单引擎 / 双引擎 / 全产品。**选双引擎**:首发就验证「引擎无关统一层」对异构引擎成立(Javert 有规则、reconfirm 无规则),是抽象的试金石。

### D3. 病案来源 = 预置 demo(v1 无 Ingestion)
选项:预置 demo / 用户上传 / 对接 HIS-EMR。**选预置 demo**:直接消掉最大技术缺口(Javert 不接受临时上传,只按 `patient_id` 查预加载数据);最快跑通点菜→审核→疑点链路。

### D4. Javert 接入 = BFF 网关调现有 API + 新增 `/run-batch`
选项:网关调现有 API / 新建专用 C-Gateway / 引擎 in-process。**选网关**:改动最小(复用现成 SSE + `_run_parallel`),Javert 留内网与平台解耦。

### D5. Reconfirm 用法 = 空推荐 → `phase1_independent` → 与 `current_filing` diff
选项:空推荐盲评 / 预置外部推荐反查 / 用户手填编码。**选空推荐盲评**:零外部依赖、demo 最友好。Reconfirm 自身**不** diff `current_filing`(判断时忽略它),**diff 由 BFF Normalizer 补**,产出「编码差异疑点」—— 这是统一层的派生能力,不只是透传。

### D6. 统一层 = `UnifiedFinding` 引擎无关三档
选项:引擎无关三档 / 保留各引擎原生 verdict / 二档。**选三档** `confirmed_issue` / `needs_review` / `info`。映射:Javert `VIOLATION→confirmed_issue`、`INCONCLUSIVE→needs_review`、`CLEAN→丢弃`;Reconfirm `REJECT→confirmed_issue`、编码差异`→needs_review`、`ACCEPT→丢弃/info`。C 端徽章/筛选/跨引擎统计只认三档。

### D7. 执行模型 = 异步任务 + SSE
选项:异步+SSE / 同步等待 / 混合。**选异步+SSE**:吸收两引擎延迟差异(Javert 点菜秒级、reconfirm 首次 30-330s);`design.md` 已有进度动画。注:D12 预计算后,线上几乎无实时跑,SSE 主要服务离线/补跑场景。

### D8. BFF 栈 = Python/FastAPI
选项:FastAPI / Node。**选 FastAPI**:与两引擎同栈,直接复用 reconfirm 的 Pydantic schema 与对接经验,Normalizer 可写成共享纯函数。

### D9. 引擎扩展 = `EngineAdapter` 6 方法 + `menu_schema()` 动态表单
`meta / menu_schema / build_request / run / normalize / count_units`。新接产品 = 实现这 6 个,平台其余零改。前端任务向导按 `menu_schema()` 动态渲染(Javert=规则多选树;reconfirm=仅选病案)。

### D10. 体验码 = 码绑客户 + 范围;点菜是进去后的任务动作;可选预装菜
选项:一码一方案 / 一码一引擎 / **一码绑客户(进去再选)**。**选第三**。与 PM 原话「选规则生成口令」的调和:码=客户+token额度+有效期+可访问范围(引擎/病案白名单),**点菜不固化进码**,是进去后每次任务的动作;内部员工**可选**给某个码预装一盘菜当首屏 demo,接住 PM 原意。

### D11. 双入口 = 注册(SaaS) + 体验码(trial),共用 token 钱包
选项:强留资 / 匿名直进 / **免码注册+体验码并存**。**选并存**:注册走 SaaS 正式账户,体验码走 trial;两者都是 **token 钱包**,只是额度来源不同(充值 vs 授予)。计量原语统一。

### D12. demo 结果 = 全量预计算,点菜=拼装+过滤,秒出零 GPU
选项:全量预计算 / 实时跑 / 混合。**选全量预计算**。关键事实:Javert 逐规则**独立**审核(gate 降级也逐条独立),故任意点菜子集 = 预算的逐规则结果的**拼装**。离线把(demo 病案 × 菜单规则)跑一遍存库,运行时只拼装+过滤,**零 GPU、毫秒级**。代价:结果是快照,规则/模型升级需重跑(对 demo 可接受)。

### D13. 任务编排 = 轻量 DB job 表 + worker 池,无 MQ
GPU 并发就 3-5,真正需要的是「限流排队」而非高吞吐 MQ;预计算后线上几乎无重活。不引入 Redis/Celery。

### D14. 计费 = output token;预计算记录 `cost_tokens`,消费时按记录值扣
选项:预计算记录 token 消费时扣 / 仅实时跑计费 / token 仅后台指标。**选第一**。每条预算结果带「成本标签」`cost_tokens`,客户点菜消费哪条扣哪条。token 是天然的跨引擎统一口径(无需纠结「1 条」在两引擎含义不同),与真实算力挂钩。**实现影响**:Javert `AuditResult` 现只存 `duration_ms/model`,需在 runner agent 循环累加 `completion_tokens`;reconfirm 同理。

### D15. 额度展示 = 包装成积分/Credits
选项:积分 / 裸 token / 折算成「条」。**选积分**(1 积分 = N token)。后台 token 计量,前台显示积分,直观可定价;`design.md` 顶栏「剩余 X/Y」改成积分。

### D16. 规则菜单 = `validated`+`ready` ∩ P0/P1 → 预计算当验证门策展
选项:validated+ready P0/P1 / 全 ready / 全 156。**选 validated+ready P0/P1**。**现实核查**:Javert 中 `validated` 一条都没标(全是 `ready`),故该口径实际 = `ready ∩ P0/P1 = 119 条`(矩阵:drafting 全 P2 被正确挡掉;ready P0=57/P1=62/P2=24),**这 119 条未经人工验证**,与「只放已验证规则、避免演示翻车」有落差。**解法**:反正要跑 119×10 预计算,**这一跑兼作验证门** —— 人工/半自动扫结果,只把在 demo 病案上「干净、正确命中」的子集上菜单(估 ~20-40 条)并回标 `validated`;误判/空命中的暂不上。预计算 = 预算 + 验证 + 策展一趟搞定。

## Risks / Trade-offs

- **[R1] 单 GPU 吞吐天花板** → Mitigation: D12 预计算让线上零 GPU,平台可用性与生产 GPU 解耦(demo 场景);唯一吃 GPU 的是离线预计算(~1190 次,一次性,数小时可接受)。
- **[R2] PHI / 部署边界未定** → Javert 内网真实病患数据 + 公网平台触达是合规硬点。Mitigation: v1 仅预置 demo 病案、无 Ingestion;部署拓扑与脱敏 park 到 Q1/Q2。
- **[R3] `validated` 质量门是空的,119 条 ready 未验证** → 演示翻车风险。Mitigation: D16 预计算当验证门,人工策展干净子集上菜单。
- **[R4] 预计算是快照** → 规则/模型升级后过期。Mitigation: 预计算脚本可重跑;`system_version` 类标记触发失效重算。
- **[R5] reconfirm diff 派生疑点可能有噪声** → `current_filing` 与 `phase1_independent` 的差异未必都是「错填」。Mitigation: 归一为 `needs_review`(待核)而非 `confirmed_issue`,交人复核;demo 选 diff 明显且正确的病案。
- **[R6] token↔积分定价未定** → 影响商业。Mitigation: 计量层与定价层解耦,比率是可配置参数(Q3)。

## Open Questions(已 park,留待后续讨论)

- **Q1**:部署拓扑 —— 独立演示实例(与生产内网隔离,公网可达)vs 复用生产实例 + 病案白名单?GPU 与生产共享与否?(团队已明确「先不定」)
- **Q2**:demo 病案是否需脱敏 —— 即便演示环境,真实病患数据上公网仍是合规点。
- **Q3**:积分↔token 折算比率与定价模型。
- **Q4**:「预装一盘菜」(D10)进 v1 还是 v1.1。
- **Q5**:AI 对话面板(`design.md` 已设计)是否进 v1 —— 又要吃 GPU。
- **Q6**:Javert `/run-batch` + token 采集应在 Javert openspec 起**独立 change**(本 change 仅声明为外部依赖),何时启动。
- **Q7**:Reconfirm「带外部推荐反查」模式(REJECT + 文书证据)何时上 —— v1 只做空推荐盲评。
