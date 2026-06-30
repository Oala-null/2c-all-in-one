# 医保智能审核平台 — BFF / 编排层

把 **Javert 规则审核引擎** + **zadig_agent（DRG Reconfirm）引擎** 整合进一个可运行的 2C SaaS 平台的中台：多租户鉴权 · token 积分钱包 · 订单/支付/结算 · 任务编排 + SSE · 引擎无关的统一疑点（UnifiedFinding 三档）。

> 完整需求与实施记录见 `app/PRD.md` 同级的 `app/tasks/prd-yibao-audit-platform.md` 与 `app/prd.json`。
>
> **后端轨道待办**：前端已切到「按份/激活码份数」新流程（openspec change `package-audit-flow`，前端先行落 Mock）。待 BFF 接入的接口（激活码签发/校验、批量任务多引擎编排、批次聚合、按份扣减）+ 落库建议（`app_activation_code` / `app_batch_task`）+ `app_pricing_catalog` 改按份目录，清单见 `app/openspec/changes/package-audit-flow/design.md` 的「后端轨道待办清单」。

## 架构

```
app (React/Vite :3000) ──/api 代理──> BFF (FastAPI :8088) ──> Javert      (:8090 /api/audit/run-batch SSE)
                                            │              └──> zadig_agent (:18080 /api/drg-reconfirm)
                                            │              └──> dip_grouping (stub)
                                            ├──> SQL Server 142 zadig (app_* 表)
                                            └──> 支付 Provider (Mock | 微信/支付宝 适配器)
```

- 计价：**分层定价** = 算力费 `ceil(output_tokens/credit_ratio × markup)` + 疑点价值费 `Σ 档位单价`（确诊/待核/提示）；**reconfirm 为纯算力费**（价值档=0）。
- 引擎输出：`UnifiedFinding`（三档疑点）只驱动计价/汇总徽章，前端展示主体是任务级 `native_result`（引擎原生结果）——按 `engine_id` 分流：Javert→审核明细表（只展示非 CLEAN）、reconfirm→编码复核报告（逐条 ACCEPT/REJECT），其余引擎→统一疑点卡片。
- reconfirm 走 **review 复核模式**：把病案首页 `current_filing` 已填码当 `recommendations` 喂入（非空盲评），消费返回的 `review`（REJECT 高亮为需关注项，ACCEPT 不产疑点）。
- 持久化：全部落 142 `zadig` 库，`app_` 前缀（19 张表；`app_task` 含 `native_result` JSON 列存引擎原生结果），与引擎自带表 `Javert_audit_runs`/`drg_reconfirm_audit` 共库。

## 运行

```bash
cd bff   # 仓库根 = 2c平台原型/

# 1) 本地开发（sqlite，无需 ODBC，跑测试）
uv sync
uv run pytest                       # 全绿
BFF_DB_BACKEND=sqlite uv run uvicorn app.main:app --reload --port 8088

# 2) 连 142 生产库（需 unixODBC + ODBC Driver 18）
uv sync --extra mssql
cp .env.example .env                # 按需改 BFF_MSSQL_PASSWORD
# 首次建表 + 种子（幂等）
sqlcmd -S 192.168.31.142,1433 -U machendong -P '***' -d zadig -C -N -i scripts/sql/create_app_schema.sql
BFF_DB_BACKEND=mssql PYTHONPATH=. uv run python -m app.seed
# 启动（指向真引擎；内网引擎用 NO_PROXY 避开代理）
BFF_DB_BACKEND=mssql \
  BFF_JAVERT_URL=http://192.168.31.62:8090 \
  BFF_RECONFIRM_URL=http://192.168.31.62:18080 \
  NO_PROXY=127.0.0.1,192.168.31.62,192.168.31.142 \
  uv run uvicorn app.main:app --port 8088

# 3) 前端（另一终端，/api 代理到 BFF）
cd ../app && npm install && npm run dev   # http://localhost:3000
```

## 登录 / 账号

三个入口，均返回 bearer token（`Authorization: Bearer <token>`）：

| 入口 | 接口 | 说明 |
|---|---|---|
| **账号登录**（主） | `POST /api/auth/login` | 用户名+密码，**直接校验 142 `javert_users`（bcrypt 同库零迁移）**；首次登录自动建确定性关联 `app_account`(acc_jv_<sha1>)+钱包 |
| 体验码 | `POST /api/auth/experience-code` | 试用账户（demo 码 `TRIAL-PKDP-F3VC-VTQB`）+ 留资 |
| 免码注册 | `POST /api/auth/register` | 新 SaaS 账户 |

把 Javert 用户批量搬进来（幂等，每个 1000 积分）：
```bash
BFF_DB_BACKEND=mssql NO_PROXY=192.168.31.142 PYTHONPATH=. uv run python scripts/import_javert_users.py
```

## 主要接口

| 分组 | 接口 |
|---|---|
| 鉴权 | `POST /api/auth/{login,register,experience-code}` · `GET /api/auth/me` |
| 钱包 | `GET /api/wallet` · `GET /api/wallet/transactions` |
| 定价 | `GET /api/pricing/catalog` · `GET /api/credit-packs`（公开只读） |
| 引擎 | `GET /api/engines` · `GET /api/engines/{id}/menu-schema` |
| 订单/支付 | `POST /api/orders` · `POST /api/payments` · `POST /api/payments/{id}/callback` |
| 任务 | `POST/GET /api/tasks` · `GET /api/tasks/{id}/stream`(SSE) · `GET /api/tasks/{id}/export` |
| 健康 | `GET /api/health`（db/javert/reconfirm 探活） |

## 连通性校验

```bash
# 142 SQL Server
sqlcmd -S 192.168.31.142,1433 -U machendong -P '***' -d zadig -C -N -Q "SELECT DB_NAME()"

# sglang LLM（两引擎共用）
curl -s http://192.168.31.62:30000/v1/models

# Javert 批接口（BFF 点菜调用）
curl -s -o /dev/null -w "%{http_code}\n" -X POST http://192.168.31.62:8090/api/audit/run-batch \
  -H 'Content-Type: application/json' -d '{"patient_id":"J66252","rules":["R191"]}'

# zadig_agent DRG Reconfirm
curl -s http://192.168.31.62:18080/api/health

# BFF 自身依赖探活（db/javert/reconfirm 三项应 true）
curl -s http://127.0.0.1:8088/api/health
```

## 关键环境变量（`BFF_*`，见 `.env.example`）

| 变量 | 说明 |
|---|---|
| `BFF_DB_BACKEND` | `sqlite`（开发）/ `mssql`（142） |
| `BFF_MSSQL_*` | 142 host/port/db/user/password/driver |
| `BFF_JAVERT_URL` | Javert Web（:8090） |
| `BFF_RECONFIRM_URL` | zadig_agent（:8080 本地 / :18080 生产） |
| `BFF_CREDIT_RATIO` | 1 积分 = N token（默认 1000） |
| `BFF_RMB_PER_CREDIT` | 前台展示汇率（默认 0.1） |
| `BFF_ENGINE_TIMEOUT` | 引擎调用超时（默认 900s；reconfirm 冷缓存长尾） |
| `NO_PROXY` | **务必含内网引擎/DB 主机**，否则 httpx 走代理 502 |

## 端到端冒烟

```bash
uv run pytest tests/test_smoke_e2e.py    # 进入→充值→建任务→出结论→结算→对账→导出
```
