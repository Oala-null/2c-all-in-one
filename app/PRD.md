# 《医保智能审核平台》业务逻辑与需求说明书（逆向 PRD）

> ⚠️ **已过时（2026-06）**：本文件是早期纯 Mock 前端的逆向说明，仅作历史背景。
> 平台已全量落地（真后端 + 双引擎 + 142 持久化），开发依据请看 **`tasks/prd-yibao-audit-platform.md`**（正向 PRD）+ `prd.json`。
>
> 原始说明（描述的是当年的 Mock 行为，现已不成立）：来源逆向前端代码；当时为纯前端原型（Mock、无后端、无持久化），刷新即重置。

---

## 1. 核心数据字典 (Data Dictionary)

### 1.1 服务目录类（商城侧，静态配置）

| 实体 | 关键字段 | 业务含义 | 备注 |
|---|---|---|---|
| **ServiceModule** 服务模块 | id / name / description / subItems | 一级服务大类（共 5 类：编码与分组辅助、编码与分组审核、费用合规监测、诊疗合理性审核、费用专项分析） | icon 为纯 UI |
| **SubItem** 分析子项 | id / name / **pricePerCase** | 最小售卖单元，按"元/份"计价（¥2.5–¥5.0），共 21 个子项 | `selected` 字段已定义未使用 |
| **PresetPackage** 预设套餐 | id / name / subItemIds[] / **discount** | 子项打包组合 + 整包折扣（0.75/0.85/0.9） | discount 仅商城卡片展示，**结算不生效**（见 5.3） |

### 1.2 交易类

| 实体 | 关键字段 | 业务含义 | 备注 |
|---|---|---|---|
| **CartItem** 购物项 | subItem / quantity | 购物车条目 | `quantity` 实际为死字段，价格由全局 caseCount 计算 |
| **AuthorizationCode** 授权码 | code / subItems[] / **totalCases** / **usedCases** / expiryDate | 支付成功生成的"提货凭证"，承载已购子项组合、可用份数、用量、有效期 | 生成后**全程无任何页面读取/校验/核销** |

### 1.3 任务与结果类（任务中心侧）

| 实体 | 关键字段 | 业务含义 | 备注 |
|---|---|---|---|
| **Task** 审核任务 | id / name / createdAt / **totalCases** / **usedCases** / **status** / authorizationCode / **selectedSubItems[]** / results? | 一次病案批量审核作业 | status：`pending`(待上传) / `processing`(处理中) / `completed`(已完成) / `failed`(失败) |
| **TaskResult** 任务结果 | cases[] / batchStats | 单任务明细 + 汇总 | 仅 Mock 的 `task-1` 有 |
| **CaseResult** 单病案结果 | caseNo / patientName / gender / age / mainDiagnosis / drgGroup / **violationCount** / **riskScore**(0–100) / totalFee / **status**(`pass`/`warning`/`risk`) | 单份病案审核结论 | 无逐维度违规明细字段 |
| **BatchStats** 批次统计 | totalCases / violationCases / violationRate / highRiskCases / avgCmi / avgProfitLoss / 各类分布数组 | 批次级看板指标 | 静态 Mock，与 cases 明细无计算关系 |
| **User** 用户 | id / name / email / **role**(`doctor`/`institution`/`bureau`) / organization | 登录用户 | role 三选一，但**全站无按角色分权逻辑** |

---

## 2. 全局状态流转 (State Machine)

全局状态由 `useStore`（`App.tsx` 顶层实例化一次，props 下传）持有：`user / tasks / authCodes / cart / caseCount`。**全部内存态，无持久化。**

### 2.1 任务（Task）生命周期

```
[新建] --输入任意授权码--> pending --点上传区/“开始上传”--> processing --前端计时器到100%(约10s)--> completed
                                                                              └─(无路径可达)→ failed
```

| 流转 | 触发动作 | 前置条件 | 副作用 |
|---|---|---|---|
| ∅ → **pending** | 任务中心「新建任务」→ 输入授权码 →「激活并创建任务」(`addTask`) | 授权码输入框**非空**（仅此一条校验） | 强制写入 `totalCases=100`、`usedCases=0`、`selectedSubItems=['ca-1','cd-1','cm-1']`；跳转 `/task/:id` |
| pending → **processing** | 详情页点上传拖拽区或「开始上传」(`updateTaskStatus`) | status==='pending' | 启动前端进度条计时器（+2%/200ms） |
| processing → **completed** | 进度条到 100%（`useEffect` 定时器） | status==='processing' | 改状态、切「病案结果」Tab。**不写 results、不更新 usedCases** |
| → **failed** | **无任何代码路径触发** | — | 「重新分析」按钮 onClick 为空 |

### 2.2 授权码 / 订单（AuthorizationCode）生命周期

```
商城选品(cart) --确认订单--> 收银台 --立即支付(1.5s延时, 必然成功)--> 生成authCode(usedCases=0, 有效期=今+1年)
                                                                  └─(无失败/取消分支)
```

| 流转 | 触发 | 前置 | 副作用 |
|---|---|---|---|
| 选品 → 结算 | 商城「确认订单」(`handleCheckout`) | `selectedItems.size > 0` | 跳 `/payment`（不传订单对象，依赖共享 cart） |
| 结算 → 支付成功 | 收银台「立即支付」(`handlePay`) | 已登录 | 1.5s 后 `addAuthCode(usedCases:0, expiry=今+1年)` → `clearCart` → 展示授权码 |
| 支付成功 → ？ | 「前往任务中心」/「返回商城」 | — | 仅路由跳转。**授权码此后无任何消费方** |

### 2.3 会话（User）生命周期

| 流转 | 触发 | 校验 | 结果 |
|---|---|---|---|
| 未登录 → 登录 | LoginPage 提交 | 仅邮箱/密码**非空**，不验正确性 | `login()` 恒返回 mockUser，跳 `/` |
| 未注册 → 注册 | RegisterPage 提交 | 非空 + 两次密码一致 + ≥6 位 | 用输入覆盖 mockUser 的 name/email/role（密码丢弃），跳 `/` |
| 登录 → 登出 | Navbar 登出 | — | `user=null`，跳 `/login` |

> 路由守卫：`/`、`/task/:id`、`/payment`、`/account` 要求 `user` 存在，否则重定向 `/login`；**`/store` 无守卫**（未登录可浏览选品）。

---

## 3. 页面核心业务流 (Page Business Flows)

### 3.1 服务商城 `/store`
- **前置条件**：无需登录可进。
- **核心交互**：双 Tab（`自定义组合`手风琴勾选子项 / `预设套餐`一键选整包）；勾选 `toggleItem` 同时双写本地 `selectedItems(Set)` 与全局 `cart`；选套餐 `selectPackage` 清空 cart 后按原价加回（**丢折扣**）；份数 `caseCount` 步进 ±10，下限 10、无上限。
- **后置逻辑**：`确认订单`（`selectedItems` 非空）→ `/payment`。价格 = Σ(pricePerCase) × caseCount。

### 3.2 支付收银台 `/payment`
- **前置条件**：已登录；数据来源为共享 `cart` + `caseCount`（不读取任何"待支付订单"实体）。
- **核心交互**：选支付方式（微信/支付宝/银行卡，逻辑完全等价）→ `立即支付`。
- **后置逻辑**：固定 1.5s **必然成功** → 生成授权码、有效期=今+1年、写入 authCodes、清空 cart → 成功页（授权码可复制）。**无支付失败/超时/取消/库存分支。**

### 3.3 任务中心 `/`
- **前置条件**：已登录。
- **核心交互**：顶部 4 项统计卡；按名称/授权码搜索；任务按 status 分组列表；「新建任务」弹窗输入授权码。
- **后置逻辑**：点任务卡 → `/task/:id`；`激活并创建任务`授权码非空即创建 `pending` 任务（份数/子项**硬编码**，不解析授权码）→ 跳详情；`failed` 任务的「重新分析」**无逻辑**。

### 3.4 任务详情 `/task/:id`
- **前置条件**：已登录；`id` 命中 tasks，否则「任务不存在」。
- **核心交互**：四步 Tab（上传数据→分析进度→病案结果→批次统计）。上传点击区→status 置 processing（不校验文件）；进度纯前端计时器满 100% 自动 completed；病案结果左右分栏（左列表按 风险分/费用/违规数 排序+搜索，右展示选中病案的"监测维度"，维度来自 `task.selectedSubItems`，是否"异常"由字符串匹配启发式伪造）；患者姓名默认脱敏 `X**` 可一键明文；批次统计 6 项 KPI + 4 张图。
- **后置逻辑**：导出按钮仅 `alert()`；下载模板/导出报告/重新分析无 handler；Tab 仅 completed 时可切结果/统计。

### 3.5 账户设置 `/account`
- **前置条件**：已登录。
- **核心交互**：编辑姓名/邮箱/机构、修改密码、「保存设置」。
- **后置逻辑**：`handleSave` **仅**切 2 秒"已保存"提示，**不调任何 store action，改动不落地**；用户类型只读。

### 3.6 登录/注册 `/login`、`/register`
- 见 2.3，均为"非空即通过"的伪鉴权。

---

## 4. 核心验收标准 (Acceptance Criteria)

**AC-1 商城选品与计价**
- Given 商城自定义组合，已选 N 个子项、份数 C
- When 查看价格
- Then 单价=Σ子项单价，应付=单价×C；When 已选数=0，「确认订单」不可跳转。

**AC-2 套餐折扣（当前为缺陷用例）**
- Given 选择标注"7.5折"的全能分析包
- When 进入收银台结算
- Then **期望**按 0.75 折后价收款；**实际**按子项原价合计收款（折扣丢失）。

**AC-3 支付生成授权码**
- Given 购物车非空、已登录
- When 点「立即支付」
- Then 1.5s 后必然成功，生成有效期"今+1年"的授权码并清空购物车。**当前无支付失败分支。**

**AC-4 授权码激活任务（当前为缺陷用例）**
- Given 任务中心输入某授权码
- When 点「激活并创建任务」
- Then **期望**校验授权码存在/未过期/未用尽，并据其 subItems、totalCases 创建任务；**实际**只要非空即创建，份数固定 100、子项固定 `ca-1/cd-1/cm-1`，与授权码内容无关。

**AC-5 任务分析闭环（当前为缺陷用例）**
- Given 一个 `pending` 任务
- When 触发上传并等进度条满
- Then **期望**生成 results（cases+batchStats）、扣减 usedCases；**实际**仅 status→completed，无 results、usedCases 恒为 0，结果页空白。

---

## 5. ⚠️ 业务逻辑断层与待确认清单

> 代码层面已确证的逻辑裂缝，按重新落地时需澄清的优先级排列。

### 5.1 【致命】购买与任务执行完全脱钩
授权码（含已购子项、份数、有效期）支付后写入 `authCodes`，但**全站无任何页面读取它**；任务中心激活时把份数写死 100、子项写死 `['ca-1','cd-1','cm-1']`，忽略授权码内容。
**待确认**：① 激活时是否应**按码反查**已购子项与份数填充任务？② 是否校验码存在/过期/用尽/他人已用？错误文案？③ 一码可激活几个任务、份数如何核销？

### 5.2 【致命】分析完成不产出结果、份数不核销
`processing→completed` 仅改状态：**不生成 results、不更新 usedCases**。新建任务完成后结果/统计页永远空白（仅 Mock task-1 有数据）。
**待确认**：完成后应产出哪些结果？usedCases/授权码余额何时按什么口径扣减？batchStats 与逐份 cases 是否应有真实勾稽（当前两套独立 Mock，violationCases=42 但 cases 仅 5 条）？

### 5.3 【高】套餐折扣只展示不结算
商城套餐卡片显示折后价（`calculatePackagePrice`），但 `selectPackage` 按原价加车、收银台合计也不含折扣。用户所见 ≠ 所付。
**待确认**：折扣是否应真实生效？自定义组合是否也有阶梯折扣？份数是否享折扣？

### 5.4 【高】"监测维度是否异常"为伪造启发式
Mock 病案无逐维度违规数据。详情页用 `violationCount>0 && 维度ID包含('cd'或'cm')` 字符串匹配臆断哪个维度异常，与真实 violationCount/status 无因果关系。
**待确认**：是否需要"逐病案 × 逐子项"违规明细结构（命中规则、政策依据、建议）？riskScore/violationCount 计算口径？

### 5.5 【高】支付无异常分支、无订单/库存实体
支付恒成功（1.5s 延时），无失败/超时/取消/重复支付防护；三种支付方式逻辑零差异；无订单实体与库存/限购；空购物车直接进 `/payment` 可"支付 ¥0"并生成空 subItems 授权码。
**待确认**：失败/取消/超时兜底？是否需要订单号与状态机（待支付/已支付/已退款）？是否限购？空单拦截？

### 5.6 【中】`failed` 状态不可达、恢复链路为空
类型与 UI 都定义了 `failed` 与「重新分析」，但无路径置为 failed，按钮无逻辑。
**待确认**：何条件判失败（解析失败/份数不足/超时）？重试是否消耗份数？

### 5.7 【中】账户编辑不落地、鉴权为空壳
账户页保存为纯 UI 假象（不写 store）；登录/注册"非空即过"，密码丢弃，无重复邮箱校验、无真实会话；改密无效果。
**待确认**：账户资料、改密是否需持久化？真实鉴权（含找回密码、机构审核）范围？

### 5.8 【中】角色三选一但全站无差异
注册可选 doctor/institution/bureau，但无一处按角色分权（功能、数据范围、价格均一致）。
**待确认**：三类角色权限/可见数据/价格是否应不同？医保局用户是否有跨机构监管视图？

### 5.9 【中】双数据源易失步 + 无持久化
商城选品同时维护本地 `selectedItems(Set)` 与全局 `cart`，离开再返回时 selectedItems 清空而 cart 仍留存，二者口径可能不一致（收银台读 cart、商城读 selectedItems）。全局态纯内存，**刷新丢失全部任务/购物车/登录态**。
**待确认**：购物车/会话是否需持久化？是否需服务端为唯一数据源？

### 5.10 【低】零散断点
- 收银台授权码用 `Date.now()` **每次渲染重算**，落库码与成功页展示码可能不一致（因 authCodes 无人读取暂未暴露）。
- `CartItem.quantity`、`SubItem.selected` 为死字段；`src/pages/Home.tsx` 存在但**未挂任何路由**（孤儿页面）。
- 患者姓名"脱敏"仅前端 `X**` 且任意人可一键明文，明文姓名本就在 Mock 中——隐私/合规需确认。
- 导出（病案/维度/统计/模板）均为 `alert` 或空 handler。
