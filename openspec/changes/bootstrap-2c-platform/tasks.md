## 1. BFF 脚手架(FastAPI)

- [x] 1.1 新建 BFF 工程(`bff/`,uv 管理,FastAPI),与 Javert/reconfirm 同栈
- [x] 1.2 配置层:LLM 网关地址、Javert API(`:8090`)、reconfirm API(`:8080`)、DB 连接
- [x] 1.3 DB 选型与建表脚本(job 表 / token 钱包 / 体验码 / UnifiedFinding 结果 / 预计算库)
- [x] 1.4 `/api/health` + 依赖探活(Javert / reconfirm / DB 可达)

## 2. 引擎适配器契约 + 注册表(capability: engine-adapter)

- [x] 2.1 定义 `EngineAdapter` 协议 6 方法:`meta / menu_schema / build_request / run / normalize / count_units`
- [x] 2.2 注册表 `EngineRegistry`:按 `engine id` 解析,未知 id 报错
- [x] 2.3 `FormSchema` 类型 + 前端动态表单契约(menu_schema 产出)
- [x] 2.4 单测:注册/解析/未知 id 拒绝

## 3. Javert 适配器(capability: engine-adapter)

- [x] 3.1 `meta()`(名/图标/紫色)+ `menu_schema()`(规则多选树,按 M1-M8 分组)
- [x] 3.2 `build_request()` 校验点菜规则集 → `{rules:[...]}`
- [x] 3.3 `run()`:调 Javert `POST /run-batch`(SSE 中继)—— **依赖 Q6 外部 change**(按约定契约实现 + mock 契约测试;Javert 侧 `/run-batch` 尚未上线)
- [x] 3.4 `count_units()` = Σ 各规则 `cost_tokens`
- [x] 3.5 契约/集成测试(mock Javert 返回 → 校验)

## 4. Reconfirm 适配器(capability: engine-adapter + unified-finding)

- [x] 4.1 `menu_schema()` = 仅选病案(空推荐,无配置项)
- [x] 4.2 `run()`:调 `POST /api/drg-reconfirm`,`recommendations:{}`(空推荐盲评)
- [x] 4.3 `normalize()`:`current_filing` vs `phase1_independent` diff → 编码差异疑点
- [x] 4.4 `count_units()` = 该次盲评 `cost_tokens`

## 5. UnifiedFinding + Normalizer(capability: unified-finding)

- [x] 5.1 定义 `UnifiedFinding` schema(engine/finding_id/patient_id/verdict 三档/rule/summary/reasoning/evidence[]/gate_tag/cost_tokens/raw_ref/trace?)
- [x] 5.2 Javert Normalizer:`VIOLATION→confirmed_issue`、`INCONCLUSIVE→needs_review`、丢 `CLEAN`(保留聚合计数)
- [x] 5.3 Reconfirm Normalizer:diff 派生疑点 → `needs_review`
- [x] 5.4 单测:三档映射 + CLEAN 丢弃 + cost_tokens/raw_ref 必填

## 6. 离线预计算 + 策展验证门(capability: precompute)

- [x] 6.1 预计算脚本(借鉴 Zadig `precompute_demo.py`):for(demo 病案 × 菜单规则)→ Javert 单规则 → 存 `AuditResult + cost_tokens + UnifiedFinding`(`--mock` 无 GPU 跑通;`--real` 真实 GPU 为操作步骤)
- [x] 6.2 reconfirm 盲评预算:for 病案 → `phase1_independent + cost_tokens` 入库(同上 mock/real)
- [x] 6.3 运行时拼装:点菜子集 → 取预算结果 → 过滤 `verdict ∈ {confirmed_issue, needs_review}`(零 GPU)
- [x] 6.4 策展验证门:跑完 119×10 后人工/半自动扫描 → 干净命中子集进菜单 + 回标 Javert `validated`(策展引擎 + CLI 已建并经 mock 验证;真实 119×10 扫描为操作步骤)
- [x] 6.5 快照失效机制:规则/模型版本变 → 标记重算

## 7. token 钱包 + 计量(capability: token-wallet)

- [x] 7.1 `TokenWallet` 模型(balance / 来源:充值|授予)+ 扣减(原子)
- [x] 7.2 消费:任务涉及结果 Σ `cost_tokens` → 钱包扣;余额不足拦截
- [x] 7.3 SaaS 账户与体验码共用同一钱包原语
- [x] 7.4 积分展示换算(1 积分 = N token,比率可配)

## 8. 体验码服务(capability: experience-code)

- [x] 8.1 `ExperienceCode` 模型(code/created_by/scope{engines,patient_whitelist}/quota/expires/status/lead?/preset_menu?)
- [x] 8.2 生成(演示控制台,内部员工)+ 人类可读口令
- [x] 8.3 状态机:未激活→体验中→已用完/已过期→已转化
- [x] 8.4 校验门:过期/超范围(引擎或病案不在白名单)拒绝
- [x] 8.5 可选 `preset_menu`(预装一盘菜,Q4 决定是否 v1)

## 9. 双入口 auth + 租户(capability: tenancy-and-access)

- [x] 9.1 注册入口(SaaS)→ 创建账户 + token 钱包
- [x] 9.2 体验码入口(trial)→ 创建 trial session + 留资(lead)
- [x] 9.3 角色:医保局 / 医疗机构 / 内部员工;`演示控制台` = 内部员工专属
- [x] 9.4 租户隔离:客户 A 不可见客户 B 的任务/结果

## 10. 任务编排 + SSE(capability: task-orchestration)

- [x] 10.1 `Task` 模型 + DB job 表(待运行→运行中→完成/失败)
- [x] 10.2 worker 池(并发上限 = GPU 容量,仅实时跑相关)
- [x] 10.3 SSE 进度流:订阅 → 进度 + 最终 `UnifiedFinding[]`
- [x] 10.4 命中预计算 → 直接拼装返回(不入 worker 队列)

## 11. 前端改造(沿用现有原型 + design.md)

- [ ] 11.1 引擎市场:2 卡片(Javert 紫 / DRG-DIP 青)
- [ ] 11.2 任务向导:按 `menu_schema()` 动态渲染表单
- [ ] 11.3 任务详情:疑点卡片 + 三档徽章 + 双链证据 + 规则命中分析 + PDF 导出
- [ ] 11.4 演示控制台:生成体验码(+可选预装菜)
- [ ] 11.5 积分钱包展示(顶栏 + 额度管理页)
- [ ] 11.6 双入口登录(注册 / 体验码)
- [ ] 11.7 接 BFF API(替换原型 mock 数据)

## 12. 验收

- [x] 12.1 `openspec validate bootstrap-2c-platform --strict` 通过
- [x] 12.2 golden 测试:Javert 点菜 + reconfirm 盲评各一条,验 `UnifiedFinding` 输出稳定(对标 reconfirm `tests/golden/` 做法)
- [ ] 12.3 端到端:体验码进入 → 点菜 → 秒出疑点 → 积分扣减,全链路跑通(BFF 层 e2e 已绿;前端全链路待 §11)
- [ ] 12.4 跨引擎统计:任务详情能把 Javert + reconfirm 疑点用同一三档徽章汇总(BFF `summary_counts` 已出;前端展示待 §11)
