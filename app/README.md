# 医保智能审核平台 — 前端（app）

2C SaaS 平台前端：把 **Javert 规则审核引擎** + **zadig_agent(DRG Reconfirm)** 整合进一个可运行的产品壳。
React 19 + Vite + Tailwind + shadcn。本目录是**前端**；后端在 `../bff/`。

## 架构

```
app (前端 :3000) ──/api 代理──> BFF (:8088) ──> Javert (:8090) / zadig_agent (:18080)
                                    └──> SQL Server 142 zadig (app_ 表 + 复用 javert_users)
```

页面（package-audit-flow 模型）：登录(账号/体验码/注册) · **商城**(两层目录：自定义组合勾选细项 / 预设套餐打折) · **收银台**(套餐 + 份数 N → 支付 → 签发激活码 `AUTH-XXXXXXXX`) · **任务中心**(输激活码建任务) · **任务详情**(四阶段 Tab：数据上传/脱敏对齐 → 跑批进度(按购买分类) → 病案结果(单患者多引擎合并：概览/审核明细/编码复核 + 原文抽屉) → 批次统计仪表盘) · **账户**(激活码份数钱包)。

> **计价/钱包模型已切换**：弃用「积分余额 + 算力费/疑点价值费分层」，改为**按份/包 flat + 激活码份数配额**（每份单价 = Σ勾选细项 × 折扣；1 患者跑完扣 1 份）。登录/鉴权与 142 既有患者通道不变。

## 运行

> 前端依赖后端。**先起 BFF（必须连 142）**，再起前端。后端完整说明见 `../bff/README.md`。

```bash
# 1) 后端（另一终端）—— 必须 mssql，否则没有用户/数据登不进
cd ../bff && uv sync --extra mssql
BFF_DB_BACKEND=mssql \
  BFF_JAVERT_URL=http://192.168.31.62:8090 \
  BFF_RECONFIRM_URL=http://192.168.31.62:18080 \
  NO_PROXY=127.0.0.1,192.168.31.62,192.168.31.142 \
  PYTHONPATH=. uv run uvicorn app.main:app --port 8088

# 2) 前端
npm install
npm run dev          # http://localhost:3000（vite 代理 /api → :8088）
npm run build        # 产物 dist/
```

## 演示部署（62，自包含 Mock）

无后端的自包含演示——构建期 `VITE_DEMO_MODE=1` **跳过 BFF 登录**（注入「演示用户」）、隐藏依赖后端的「病案库/数据接入」、内置示例数据（激活码 `AUTH-DEMO0001` + 示例数据集 + 病案种子），任何人打开即可点透全流程。本地 `npm run dev` 不受影响（仍走真登录）。

- **访问**：http://192.168.31.62:8082 （局域网开放，Docker nginx 容器 `2c-demo`，`restart unless-stopped`）
- **改完前端一键重发**：`bash deploy/deploy.sh`（`VITE_DEMO_MODE=1` 构建 → tar 推 62 → 重启容器；配置见 `deploy/nginx.conf` SPA fallback）

## 登录

| 入口 | 说明 |
|---|---|
| **账号登录**（默认） | 用 Javert 工作台的账号密码（校验 142 `javert_users`，bcrypt 同库零迁移）。16 个 Javert 用户已导入 |
| 体验码 | 演示码 `TRIAL-PKDP-F3VC-VTQB`（试用账户，含 demo 病案范围） |
| 注册 | 免码注册新 SaaS 账户 |

> 把 Javert 用户搬进来：`cd ../bff && BFF_DB_BACKEND=mssql PYTHONPATH=. uv run python scripts/import_javert_users.py`

## 计价（前台，package-audit-flow）

**按份/包 flat**：套餐每份单价 = Σ勾选细项单价 × 折扣；购买 N 份 → 总价 = 单价 × N。一个患者跑完套餐全部细项 = 扣 **1 份**，与 token / 疑点数无关。激活码 = {套餐细项集, 份数 N, 已用, 单价, 有效期}，钱包按激活码列表展示剩余/总份数。
> 细项/套餐单价、折扣（9/85/75 折）为占位（OQ-2，DB 驱动后定档）。DRG/DIP 标「即将上线」用 Mock 占位。

## Mock / 真接口边界（混合实现）

前端先行：页面与 click-through 全跑通，新数据流走 **Mock（`src/lib/packageMock.ts`，localStorage，纯前端无模型）**，但经 `src/lib/api.ts` 的 `pkgApi` 单点契约暴露，BFF 就绪后逐个替换、调用方零改动。

| 能力 | 现状 | 待 BFF（真接口位见 `src/lib/api.ts` `pkgApi` TODO + `../bff/README.md`）|
|---|---|---|
| 登录/鉴权、142 患者通道 | **真** BFF `/api/auth` | 不变 |
| 激活码签发/校验、份数钱包、份数扣减 | Mock | `POST /api/activation-codes`、`.../validate` |
| 上传 EDA + 规则脱敏 | **真前端**（确定性，无模型） | 可选后端 profile |
| 跑批多引擎编排（Javert 多规则 + reconfirm + 统计） | Mock 模板 | `POST /api/batch-tasks/:id/run` |
| 批次聚合统计 | Mock 派生 | `GET /api/batch-tasks/:id`（CMI/盈亏需后端 DRG 分组+费率表） |

逻辑自检：`npx vite-node src/lib/packageMock.selfcheck.ts`（哈希确定性 / EDA PII 识别 / 脱敏 / 份数计价）。

## 代码结构

```
src/lib/api.ts          BFF API client（token + SSE）+ pkgApi（package-audit-flow 契约，Mock→BFF 单点）
src/lib/packageMock.ts  份数钱包/跑批/EDA脱敏 Mock 实现（localStorage + useSyncExternalStore）
src/data/mockData.ts    两层目录(细项↔引擎诚实映射) + 预设套餐 + 跑批/多引擎结果模板
src/types/index.ts      ServiceCategory/SubItem(EngineBinding)/ActivationCode/BatchTask/PatientDetail
src/types/api.ts        BFF 契约类型（含 native_result：Javert result[] / reconfirm review）
src/pages/              Login/Store/Payment/TaskCenter/TaskDetail/Account
src/components/package/  IngestPanel(上传/EDA/脱敏/对齐) · RunProgress · ResultsTab · BatchStatsTab
src/components/         JavertResultPanel / ReconfirmReportPanel / PatientOverviewPanel / SourceComparePanel（去引擎闸复用）
```

## 文档

- 实施与验证逐条记录：`tasks/prd-yibao-audit-platform.md`（正向 PRD）+ `prd.json`（27 故事，notes 有验证证据）
- 后端运行/连通性校验：`../bff/README.md`
- `PRD.md` 是**旧的逆向 Mock 说明，已被上面正向 PRD 取代**
