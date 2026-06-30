# 医保智能审核平台（2c-all-in-one）

把两套临床引擎 —— **Javert（规则审核）** + **zadig_agent（DRG/编码反查 Reconfirm）** —— 整合进**一个可运行的 2C SaaS 产品壳**：登录鉴权 · 商城下单 · 激活码份数钱包 · 数据自助上传脱敏 · 跑批编排（SSE）· 多引擎结果合并展示。

- **前端** `app/`：React 19 + Vite + Tailwind + shadcn，跑在 `:3000`
- **后端 / BFF** `bff/`：FastAPI + SQLAlchemy（Python 3.11+，uv 管理），跑在 `:8088`
- **是一个产品、一个 git 仓库**。数据落 142 SQL Server `zadig` 库（`app_` 前缀表 + 复用 `javert_users` 登录）。

> 接手必读顺序：**本文件 → `app/CLAUDE.md`（红线/踩坑）→ `app/README.md`（前端）→ `bff/README.md`（后端）**。
> 想最快看到东西：直接跳到 [3 分钟看演示](#3-分钟看演示零后端)。

---

## 目录

- [它长什么样（架构）](#它长什么样架构)
- [仓库结构](#仓库结构)
- [前置依赖](#前置依赖)
- [3 分钟看演示（零后端）](#3-分钟看演示零后端)
- [本地开发（前端 + sqlite 后端）](#本地开发前端--sqlite-后端)
- [全功能（连 142 + 真引擎）](#全功能连-142--真引擎)
- [🚨 红线 / 踩坑（改之前必读）](#-红线--踩坑改之前必读)
- [登录账号](#登录账号)
- [计价模型（已切「按份」）](#计价模型已切按份)
- [Mock / 真接口边界](#mock--真接口边界)
- [关键环境变量](#关键环境变量)
- [外部依赖与连通性校验](#外部依赖与连通性校验)
- [演示部署](#演示部署)
- [测试](#测试)
- [文档地图](#文档地图)
- [给接手 agent 的提示](#给接手-agent-的提示)

---

## 它长什么样（架构）

```
┌──────────────┐   /api 代理    ┌──────────────┐   HTTP/SSE   ┌─────────────────────────┐
│  app (前端)   │ ────────────▶ │  bff (BFF)    │ ───────────▶ │ Javert      :8090        │ 规则审核
│  React/Vite   │               │  FastAPI      │              │  /api/audit/run-batch    │
│  :3000        │ ◀──── SSE ────│  :8088        │ ───────────▶ │ zadig_agent :18080       │ DRG 编码反查
└──────────────┘               └──────┬───────┘              │  /api/drg-reconfirm      │
                                       │                      └─────────────────────────┘
                                       └──────────────▶ SQL Server 142 `zadig`
                                                         （app_* 表 + 复用 javert_users）
```

- 前端只跟 BFF 说话（`/api/*`，vite 开发期代理到 `:8088`）。
- BFF 是**引擎无关的编排中台**：点菜调用 Javert / zadig_agent，合并结果，落库，按份扣减，SSE 推进度。
- 两引擎共用一台 sglang LLM 网关（`192.168.31.62:30000`，仅离线预计算吃 GPU，运行时零 GPU）。

---

## 仓库结构

```
2c-all-in-one/
├── README.md                ← 你在这（总入口）
├── CLAUDE.md                ← 给 AI agent 的精简上手卡（指向各处）
├── .gitignore               ← node_modules / venv / *.db / .env 已忽略
├── app/                     前端（React 19 + Vite）
│   ├── CLAUDE.md            ★ 红线/踩坑/命令速查（改代码前必读）
│   ├── README.md            前端运行 / 页面 / 登录 / 演示部署
│   ├── src/
│   │   ├── pages/           Login / Store / Payment / TaskCenter / TaskDetail / Account
│   │   ├── components/package/  IngestPanel(上传/脱敏) · RunProgress · ResultsTab · BatchStatsTab
│   │   ├── components/      JavertResultPanel / ReconfirmReportPanel / 原文对照 等原生面板
│   │   ├── lib/api.ts       BFF API client（token + SSE）+ pkgApi（Mock→BFF 单点契约）
│   │   ├── lib/packageMock.ts   份数钱包/跑批/脱敏 Mock（localStorage，纯前端无模型）
│   │   ├── data/mockData.ts 两层商城目录 + 预设套餐 + 多引擎结果模板
│   │   └── types/           index.ts(领域类型) + api.ts(BFF 契约类型)
│   ├── deploy/             演示部署脚本（deploy.sh + nginx.conf）
│   ├── tasks/              正向 PRD（逐故事实施+验证记录）
│   ├── prd.json            27 故事，notes 含验证证据
│   └── openspec/changes/package-audit-flow/  「按份」改造的 proposal/design/specs/tasks
├── bff/                     后端 / 编排层（FastAPI + uv）
│   ├── README.md           ★ 后端运行 / 接口 / 连通性 / 环境变量
│   ├── app/                main.py · routers/ · services/ · engines/ · ingestion/ · clinical/ · models.py
│   ├── scripts/            import_javert_users.py · verify_*.py（连通性自检）· sql/create_app_schema.sql
│   ├── tests/              pytest（独立 sqlite 库，Mac 无 ODBC 也能跑）
│   ├── precompute/         离线预计算快照
│   ├── .env.example        复制成 .env 后改密码
│   └── pyproject.toml      依赖（含 optional-extra `mssql`）
└── openspec/               平台级 spec（bootstrap-2c-platform：租户/钱包/任务编排/统一疑点…）
```

---

## 前置依赖

| 工具 | 用途 | 装法 |
|---|---|---|
| **Node ≥ 20** + npm | 前端 | `brew install node` / nvm |
| **uv** | 后端 Python 依赖管理 | `curl -LsSf https://astral.sh/uv/install.sh \| sh` |
| Python 3.11+ | 后端运行时 | uv 会自动拉 |
| **ODBC Driver 18 for SQL Server**（可选） | 仅「连 142 全功能」需要 | `brew install unixodbc msodbcsql18` |

> 只看前端演示 → 只需 Node。本地开发（sqlite）→ Node + uv。连 142 真引擎 → 再加 ODBC。

---

## 3 分钟看演示（零后端）

自包含 Demo 模式：构建期注入「演示用户」跳过登录、内置示例激活码/数据集/病案，**不依赖任何后端**，点开即走通全流程。

```bash
cd app
npm install
VITE_DEMO_MODE=1 npm run dev      # 打开 http://localhost:3000，直接进，无需登录
```

内置演示数据：激活码 `AUTH-DEMO0001` + 示例数据集 + 病案种子。
> 注意：Demo 模式下「病案库 / 数据接入」等强依赖后端的入口会被隐藏；新数据流走前端 Mock（`src/lib/packageMock.ts`，localStorage）。

---

## 本地开发（前端 + sqlite 后端）

适合改代码、跑测试、不连内网。sqlite 是**空库**（无真实用户/患者），登录走免码注册即可。

```bash
# 终端 1 —— 后端（sqlite，无需 ODBC）
cd bff
uv sync
uv run pytest                                            # 应全绿
BFF_DB_BACKEND=sqlite uv run uvicorn app.main:app --reload --port 8088

# 终端 2 —— 前端（真登录走 BFF，/api 代理到 :8088）
cd app
npm install
npm run dev                                              # http://localhost:3000
```

构建 / 类型检查：

```bash
cd app && npx tsc -b && npm run build      # 产物 dist/
```

---

## 全功能（连 142 + 真引擎）

有真实用户、真实患者数据、真跑 Javert / reconfirm。需内网可达 `192.168.31.142`（DB）、`192.168.31.62`（引擎/LLM）。

```bash
cd bff
uv sync --extra mssql                  # 装 pyodbc，需系统已有 ODBC Driver 18
cp .env.example .env                    # 按需改 BFF_MSSQL_PASSWORD

# 首次建表 + 种子（幂等）
sqlcmd -S 192.168.31.142,1433 -U machendong -P '<密码>' -d zadig -C -N -i scripts/sql/create_app_schema.sql
BFF_DB_BACKEND=mssql PYTHONPATH=. uv run python -m app.seed
# 把 Javert 工作台的 16 个用户搬进来（幂等）
BFF_DB_BACKEND=mssql NO_PROXY=192.168.31.142 PYTHONPATH=. uv run python scripts/import_javert_users.py

# 启动（指向真引擎；内网主机务必进 NO_PROXY，否则 httpx 走系统代理 502）
BFF_DB_BACKEND=mssql \
  BFF_JAVERT_URL=http://192.168.31.62:8090 \
  BFF_RECONFIRM_URL=http://192.168.31.62:18080 \
  NO_PROXY=127.0.0.1,192.168.31.62,192.168.31.142 \
  PYTHONPATH=. uv run uvicorn app.main:app --port 8088

# 前端同上：cd app && npm run dev
```

健康检查（db/javert/reconfirm 三项应 `true`）：`curl -s http://127.0.0.1:8088/api/health`

---

## 🚨 红线 / 踩坑（改之前必读）

> 这些是真摔过的坑，**违反就出事**。完整版见 `app/CLAUDE.md`。

1. **BFF 必须 `BFF_DB_BACKEND=mssql` 连 142 才有用户/数据**。默认 sqlite 是空库 → 登不进（曾因此「进不去」）。
2. **`NO_PROXY` 必须含内网主机** `127.0.0.1,192.168.31.62,192.168.31.142`，否则 httpx / 前端代理走系统 HTTP 代理对内网返 **502**。自测脚本用 `httpx.Client(trust_env=False)`。
3. **MSSQL 布尔过滤用 `== True/False`，禁用 `.is_(True/False)`** —— 后者渲染成非法 `IS 1/0`。**sqlite 测试抓不到，只在真连 142 暴露**。
4. **`BFF_ENGINE_TIMEOUT ≥ 900`**：reconfirm 复核 live 冷缓存长尾可达 6 分钟；L2 命中后约 28s。
5. **Javert 菜单空 / reconfirm 卡几分钟 = 142 预计算没跑全**。菜单空 → 重跑 `app.seed` 或 `precompute_svc.curate_menu`。reconfirm 只对有预计算的 GT 病案（J66252 / K03341 / J18906）秒出，缺预计算才走 6 分钟 live。
6. **Javert `/api/audit/run-batch` 是本平台依赖的契约**。改其 SSE 字段先同步 `bff/app/engines/javert.py`。**该端点是本项目新建，生产 Javert@62:8090 当前仍 404**，需部署含此端点的代码（部署轨道）。
7. macOS **没有 `timeout` 命令**，用 `curl --max-time`。
8. 改完必须**真起服务 + 真请求验证**（sqlite/mock 验不出 MSSQL 差异）；DB 改动用 `sqlcmd` 独立复核。

---

## 登录账号

三个入口，均返回 bearer token（`Authorization: Bearer <token>`）：

| 入口 | 接口 | 说明 |
|---|---|---|
| **账号登录**（主） | `POST /api/auth/login` | 用户名+密码，直接校验 142 `javert_users`（bcrypt 同库零迁移）；首次登录自动建 `acc_jv_<sha1>` 账户 + 钱包。16 个 Javert 用户已可导入 |
| 体验码 | `POST /api/auth/experience-code` | 演示码 `TRIAL-PKDP-F3VC-VTQB`（试用账户，含 demo 病案范围）|
| 免码注册 | `POST /api/auth/register` | 新 SaaS 账户（本地 sqlite 开发用这个）|

---

## 计价模型（已切「按份」）

> 前端已从「积分余额 + 分层算力/疑点费」切换到 **按份 / 激活码份数配额**（openspec change `package-audit-flow`，前端先行 Mock）。

- 商城两层目录：自定义组合勾选细项 / 预设套餐打折。**每份单价 = Σ勾选细项单价 × 折扣**。
- 收银台：选套餐 + 份数 N → 支付 → 签发激活码 `AUTH-XXXXXXXX`（= {套餐细项集, 份数 N, 已用, 单价, 有效期}）。
- **一个患者跑完套餐全部细项 = 扣 1 份**，与 token / 疑点数无关。
- 账户页 = 激活码份数钱包（按激活码列出剩余 / 总份数）。
- 单价、折扣（9/85/75 折）为占位（待 DB 驱动定档）；DRG/DIP 标「即将上线」用 Mock 占位。

> BFF 侧 `app_pricing_catalog` 仍是旧的分层定价 —— 属**后端轨道待办**（待接份数接口）。清单见 `app/openspec/changes/package-audit-flow/design.md` 的「后端轨道待办清单」。

---

## Mock / 真接口边界

前端先行：页面与点透流程全跑通，新数据流走 **Mock（`app/src/lib/packageMock.ts`）**，但都经 `app/src/lib/api.ts` 的 `pkgApi` 单点契约暴露，BFF 就绪后逐个替换、调用方零改动。

| 能力 | 现状 | 待 BFF |
|---|---|---|
| 登录/鉴权、142 患者通道 | **真** BFF `/api/auth` | 不变 |
| 激活码签发/校验、份数钱包、份数扣减 | Mock | `POST /api/activation-codes`、`.../validate` |
| 上传 EDA + 规则脱敏 | **真前端**（确定性，无模型）| 可选后端 profile |
| 跑批多引擎编排 | Mock 模板 | `POST /api/batch-tasks/:id/run` |
| 批次聚合统计 | Mock 派生 | `GET /api/batch-tasks/:id`（CMI/盈亏需后端 DRG 分组 + 费率表）|

前端逻辑自检（哈希确定性 / PII 识别 / 脱敏 / 份数计价）：

```bash
cd app && npx vite-node src/lib/packageMock.selfcheck.ts
```

---

## 关键环境变量

后端 `BFF_*`（见 `bff/.env.example`）：

| 变量 | 说明 |
|---|---|
| `BFF_DB_BACKEND` | `sqlite`（开发）/ `mssql`（142）|
| `BFF_MSSQL_*` | 142 host/port/db/user/password/driver |
| `BFF_JAVERT_URL` | Javert Web（`:8090`）|
| `BFF_RECONFIRM_URL` | zadig_agent（本地 `:8080` / 生产 `:18080`）|
| `BFF_ENGINE_TIMEOUT` | 引擎超时（**默认 900s**，reconfirm 冷缓存长尾）|
| `BFF_CLINICAL_DATA_DIR` | 本地临床原始 CSV/XLS 目录（病案概览/原文对照用，不读 142）|
| `NO_PROXY` | **务必含内网引擎/DB 主机**，否则 502 |

前端：`VITE_DEMO_MODE=1` = 自包含演示构建（跳登录 + 内置数据）。

---

## 外部依赖与连通性校验

本平台依赖三台内网服务。接手第一件事：确认它们可达。

```bash
# 142 SQL Server（应回 zadig）
sqlcmd -S 192.168.31.142,1433 -U machendong -P '<密码>' -d zadig -C -N -Q "SELECT DB_NAME()"

# sglang LLM 网关（两引擎共用）
curl -s http://192.168.31.62:30000/v1/models

# Javert 批接口（BFF 点菜调用 —— 注意生产 :8090 当前可能 404，见红线 6）
curl -s -o /dev/null -w "%{http_code}\n" -X POST http://192.168.31.62:8090/api/audit/run-batch \
  -H 'Content-Type: application/json' -d '{"patient_id":"J66252","rules":["R191"]}'

# zadig_agent DRG Reconfirm
curl -s http://192.168.31.62:18080/api/health

# BFF 自身依赖探活（db/javert/reconfirm 三项应 true）
curl -s http://127.0.0.1:8088/api/health
```

`bff/scripts/verify_*.py` 是逐项连通性自检脚本（login / mssql / javert_live / reconfirm_live / clinical / all_patients_runnable）。

---

## 演示部署

无后端的自包含演示，部署到 62（Docker nginx，端口 8082）。改完前端一键重发：

```bash
cd app
bash deploy/deploy.sh        # VITE_DEMO_MODE=1 构建 → tar 推 62 → 重启容器 2c-demo
# 访问 http://192.168.31.62:8082（SPA fallback 见 deploy/nginx.conf）
```

---

## 测试

```bash
# 后端：独立 sqlite 测试库，Mac 无 ODBC 也能跑
cd bff && uv run pytest
cd bff && uv run pytest tests/test_smoke_e2e.py     # 端到端冒烟：进入→建任务→出结论→结算→对账→导出

# 前端：类型检查 + lint + Mock 逻辑自检
cd app && npx tsc -b && npm run lint
cd app && npx vite-node src/lib/packageMock.selfcheck.ts
```

---

## 文档地图

| 看什么 | 在哪 |
|---|---|
| **改代码前的红线/踩坑/命令速查** | `app/CLAUDE.md` |
| 前端运行 / 页面 / 登录 / 演示部署 | `app/README.md` |
| 后端运行 / 接口 / 连通性 / 环境变量 | `bff/README.md` |
| 逐故事实施 + 验证记录（27 故事）| `app/tasks/prd-yibao-audit-platform.md` + `app/prd.json` |
| 「按份/激活码」改造 + 后端待办清单 | `app/openspec/changes/package-audit-flow/` |
| 平台级 spec（租户/钱包/任务编排/统一疑点）| `openspec/changes/bootstrap-2c-platform/` |
| `app/PRD.md` | ⚠️ 旧逆向 Mock 说明，**已被正向 PRD 取代** |

---

## 给接手 agent 的提示

- 这是**全中文开发**项目：注释、日志、文档都用中文。
- 改前端：先读 `app/CLAUDE.md` 的红线，再看 `app/src/lib/api.ts`（所有后端交互的单点）。新数据流先动 `pkgApi` 契约，不要绕开。
- 改后端：先 `cd bff && uv run pytest` 确认基线全绿；改完**真起服务 + 真请求验证**，sqlite/mock 验不出 MSSQL 差异。
- 不确定某能力是「真」还是「Mock」→ 查上面 [Mock / 真接口边界](#mock--真接口边界) 表。
- 后端还有一条独立的「待接份数接口」轨道，清单在 `app/openspec/changes/package-audit-flow/design.md`。
</content>
</invoke>
