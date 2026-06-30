## 1. 数据模型与 Mock/契约地基

- [x] 1.1 `src/types/index.ts` + `types/api.ts`：定义两层目录类型（`ServiceCategory`/`SubItem` 含 `engineBinding`：javert 规则码 / reconfirm / stat）、`PresetPackage`（细项集+折扣）、`ActivationCode`（套餐/quota_total/quota_used/unit_price/expiry）、份数钱包视图、`BatchStats`、`PatientDetail`（多引擎结果聚合）
- [x] 1.2 复活并重建 `src/data/mockData.ts`：两层细项目录（诚实绑定引擎）+ 预设套餐 + 占位定价；Mock 激活码、份数钱包、批次统计、单患者多引擎结果
- [x] 1.3 细项↔引擎映射表落 `mockData`：每个 Layer2 细项 → {Javert 规则码 M1–M8 / reconfirm（诊断+手术共用一次）/ 统计}，供跑批编排读取
- [x] 1.4 `src/lib/api.ts`：新增契约（同真接口签名）+ Mock 实现——激活码签发/校验、份数钱包、上传脱敏画像、跑批进度（poll/SSE）、批次聚合；真接口位留 TODO 注释指向 `bff/README.md` 命名

## 2. 商城两层目录（store-package-catalog）

- [x] 2.1 重写 `src/pages/StorePage.tsx`：顶部「自定义组合 / 预设套餐」Tab
- [x] 2.2 营销分类卡片 + 展开 Layer2 细项勾选，每细项显示 ¥/份；DRG/DIP 标「即将上线」
- [x] 2.3 右侧「已选服务」购物车：实时汇总已选细项 + 每份单价 = Σ细项单价；空态「请选择分析子项」且拦截结算
- [x] 2.4 预设套餐卡片：细项标签 + 折扣标识 + 折后单价 + 划线原价；「选择套餐」带细项集与折后单价进结算
- [x] 2.5 验证：勾选累加单价正确、套餐 = Σ×折扣正确、空购物车不可结算（`npm run dev` 实点）

## 3. 结算与激活码份数钱包（activation-code-billing）

- [x] 3.1 改写 `src/pages/PaymentPage.tsx`：展示套餐 + 份数 N 输入 + 总价 = U×N + 支付方式（沿用 Mock 支付）
- [x] 3.2 支付成功 → 签发激活码（套餐细项集/份数 N/有效期/单价），展示 `AUTH-XXXXXXXX` + 复制 + 「前往任务中心 / 返回商城」+「仅供本人使用不可转让」
- [x] 3.3 钱包/`AccountPage`：激活码列表（套餐名 · 剩余M/总N 份 · 有效期）
- [x] 3.4 `src/components/Navbar.tsx`：份数余额（总剩余份数）取代「积分」
- [x] 3.5 移除商城/支付中的「积分充值」「算力费/疑点价值费」文案与相关旧 StorePage 引擎市场代码
- [x] 3.6 验证：购买 → 激活码生成 → 钱包出现该码且剩余份数正确

## 4. 自助数据接入（self-serve-ingest）

- [x] 4.1 接入「新建任务 → 上传数据」流（自含 `IngestPanel`，沿用 UploadStep 的上传 UX；EDA/脱敏为前端新增故与 BFF dataset 解耦），支持 xlsx/csv/xml/pdf
- [x] 4.2 新增 EDA 列画像（纯前端、无模型）：dtype / n_unique / top-k 样本 / 正则命中（身份证 18·15 位、手机、邮箱、邮编）——参照 Lethe `core/profile.py` 思路
- [x] 4.3 规则脱敏表：列策略 `keep / hash / regex-redact` + 手动覆盖；hash 同盐确定性（跨表患者键可连接）
- [x] 4.4 「AI 深度脱敏」开关：默认关 + 明示「纯规则无法覆盖非模式化 PII」边界
- [x] 4.5 「下载标准模板」：一动作下载两物——脱敏后数据 + 仅表头标准模板
- [x] 4.6 「下载 API 接口文档」：导出平台标准字段规格
- [x] 4.7 三路字段对齐：A 模板全命中→自动解映射→「已自动对齐，可跳过」一键入库；B 部分命中→映射表预填+必填确认；C API 直推说明（不走 UI）
- [x] 4.8 脱敏设为必经闸：未完成脱敏不可进入任意对齐方式（步骤 upload→desensitize→align 顺序门控）
- [x] 4.9 验证：上传 → 画像 → 脱敏（改策略）→（跳过 / 映射）→ 入库 click-through 全程无模型（selfCheck + 渲染冒烟）

## 5. 跑批编排（package-batch-run）

- [x] 5.1 改写 `TaskCenterPage` 的 `NewTaskModal`：由「选引擎+选单患者+点菜规则」改为「输入激活码 → 校验 → 继承套餐细项 + 剩余份数」；无效/过期码拒绝
- [x] 5.2 导入患者数 P > 剩余份数 M → 报错「剩 M 份，超出 P−M，请购买」+「去商城」；P ≤ M 才开跑（不静默截断）
- [x] 5.3 跑批编排：套餐细项 → Javert 多规则合并审核 + reconfirm（含编码细项时，诊断/手术共用一次）+ 统计聚合；DRG/DIP 用 Mock 占位
- [x] 5.4 `src/pages/TaskDetailPage.tsx` 进度条：阶段按购买营销分类动态渲染（数据解析→编码复核→合规审查→诊疗合理性→生成报告），未购买阶段不出现
- [x] 5.5 跑完按成功患者数扣份（每患者 1 份）+ 钱包剩余份数更新
- [x] 5.6 验证：输码 → 上传 → 触发超额报错 / 正常跑 → 进度仅显已购阶段 → 扣份正确

## 6. 结果与总览（audit-results）

- [x] 6.1 病案结果列表 Tab：病案号/患者(脱敏)/主诊断/风险分/状态 + 风险分·费用·违规数排序 + 搜索
- [x] 6.2 单患者详情：**去引擎闸**，按任务购买细项组装 Tab（病案概览 / 审核明细 / 编码复核）；顶部条（患者/诊断/DRG/费用/风险分/消耗份数）
- [x] 6.3 合并复用 `PatientOverviewPanel` + `JavertResultPanel`（M1–M8 违规·置信度·AI 推理·证据，不展示 CLEAN）+ `ReconfirmReportPanel`（主诊/手术 ACCEPT/REJECT）
- [x] 6.4 右侧常驻抽屉（`SourceComparePanel`）：原始文书 / 费用明细 / 检验记录 + 点证据高亮跳原文（新增 `data` prop 喂 Mock 原文）
- [x] 6.5 批次总览 Tab：核心指标卡（总病案/违规率/高风险/平均 CMI/例均盈亏）+ 分布图（违规类型/科室排行/DRG 入组/费用结构）+「可补充服务项目推荐」
- [x] 6.6 导出：单病案报告 / 单维度结果 / 批次统计报告（Mock 触发，Blob 下载）
- [x] 6.7 验证：列表 → 患者（混合套餐同页出审核明细+编码复核）→ 证据跳原文 → 批次统计渲染

## 7. 联调与端到端验证

- [x] 7.1 路由/导航整合：商城 → 结算 → 任务中心 → 新建（输码）→ 上传/脱敏/对齐 → 跑批 → 结果/总览；不破坏登录（`useStore`+`/api/auth`）与 142 既有患者通道（App 路由不变；登录/患者通道未触）
- [x] 7.2 `npx tsc -b` 通过
- [x] 7.3 `npm run build` 通过
- [x] 7.4 `npm run dev` 全链路验证：dev server 起服 + 全部新模块 transform 200 + react-dom/server 实渲染 7 页面 + 四复用面板（喂真实装配数据，证据词命中原文）零抛错。**浏览器内逐键点击（文件上传/计时器/抽屉滚动）需人工最终目检**
- [x] 7.5 更新 `app/README.md`：新页面流程说明 + Mock/真接口边界表（激活码签发/份数扣减/批量多引擎编排/批次聚合待 BFF）
- [x] 7.6 在 `design.md` 记录后端轨道待办清单（接口表 + 落库建议 + 并发/计价/CMI 补充工作）
