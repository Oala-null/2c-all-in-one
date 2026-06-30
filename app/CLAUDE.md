# CLAUDE.md — 医保智能审核平台（app + bff）

**Language**: 全中文开发。本项目 = 把 Javert(规则审核) + zadig_agent(DRG反查) 整合进可运行 2C SaaS。
**单一 git 仓库 `26er/2c平台原型/`**：前端在 `app/`，后端在 `../bff/`，旧逆向 Mock 原型归档在 `../legacy-prototype/`，**是一个产品**。数据全落 142 SQL Server `zadig` 库（`app_` 前缀 19 表 + 复用 `javert_users`）。worktree 并行开发：`git worktree add ../2c平台原型-<feat> -b <feat>`。

```
app (React/Vite :3000) ──/api 代理──> bff (FastAPI :8088) ──> Javert(:8090) / zadig_agent(:18080)
                                          └──> 142 zadig (app_* + javert_users)
```

## 红线 / 踩坑警示（违反就出事，必须看）

- **BFF 必须 `BFF_DB_BACKEND=mssql` 连 142** 才有用户/数据。默认 sqlite 是空库→登不进（用户曾因此"进不去"）。
- **`NO_PROXY` 必须含内网主机** `127.0.0.1,192.168.31.62,192.168.31.142`，否则 httpx/前端代理走系统 HTTP 代理对内网返 **502**。自测脚本用 `httpx.Client(trust_env=False)`。
- **MSSQL 布尔过滤用 `== True/False`，禁用 `.is_(True/False)`**——后者渲染成非法 `IS 1/0` 语法错。**sqlite 测试抓不到，只在真连 142 暴露**。
- **`BFF_ENGINE_TIMEOUT≥900`**：reconfirm 复核 live 路径冷缓存含 note_diagnosis 长尾达 6 分钟；L2 命中后 ~28s。
- **Javert 菜单空 / reconfirm 卡几分钟 = 142 预计算/策展没跑全**。142 `app_menu_rule` 有 fixture 外漂移规则(R103 等)，旧 seed 跑到 javert 预计算会 `KeyError` 中断(没到策展门)→菜单空（已加 guard 跳过漂移规则）。菜单空→重跑 `app.seed` 或 `precompute_svc.curate_menu`(把有 VIOLATION 命中的规则 `in_menu=1` 上架)。reconfirm 菜单只列有预计算的 GT 病案(J66252/K03341/J18906)→秒出；缺预计算才走 6 分钟 live。
- **Javert `/api/audit/run-batch` 是本平台依赖的契约**（BFF javert 适配器点菜调用）。改其 SSE 字段先同步 `bff/app/engines/javert.py`。该端点是本项目新建，生产 Javert@62:8090 仍 **404**（已确认），需部署含此端点的代码（部署轨道，runbook `Javert/docs/deployment_192_62.md`）。
- macOS **没有 `timeout` 命令**，用 `curl --max-time`。
- BFF pytest 用**独立 sqlite 测试库**（conftest 每测试种子），往 142 加真数据**不影响测试**。
- 改完必须**真起服务 + 真请求验证**（sqlite/mock 验不出 MSSQL 差异）；DB 改动用 `sqlcmd` 独立复核。

## 命令速查

```bash
# BFF（连 142，含真引擎）
cd ../bff && uv sync --extra mssql
BFF_DB_BACKEND=mssql BFF_JAVERT_URL=http://192.168.31.62:8090 \
  BFF_RECONFIRM_URL=http://192.168.31.62:18080 \
  NO_PROXY=127.0.0.1,192.168.31.62,192.168.31.142 \
  PYTHONPATH=. uv run uvicorn app.main:app --port 8088
uv run pytest                                   # 全绿（sqlite）

# 前端
npm install && npm run dev                      # :3000，vite 代理 /api→:8088
npx tsc -b && npm run build                     # typecheck + 构建
bash deploy/deploy.sh                            # 演示部署到 62（VITE_DEMO_MODE 自包含 Mock → http://192.168.31.62:8082）

# 142 建表 / 种子 / 导入 Javert 用户（均幂等）
sqlcmd -S 192.168.31.142,1433 -U machendong -P '***' -d zadig -C -N -i ../bff/scripts/sql/create_app_schema.sql
BFF_DB_BACKEND=mssql PYTHONPATH=. uv run python -m app.seed                    # 在 bff 目录
BFF_DB_BACKEND=mssql PYTHONPATH=. uv run python scripts/import_javert_users.py  # 16 用户搬进来

# 连通性（应全 true）
curl -s http://127.0.0.1:8088/api/health
```

## 计价（分层）

`总积分 = 算力费 ceil(output_tokens/credit_ratio × markup) + 疑点价值费 Σ档位单价(确诊/待核/提示)`，扣 token = 总积分 × credit_ratio(1000)。
定价目录 **DB 驱动**（`app_pricing_catalog`，改值不改码）。**数值是占位（OQ-1）**，待 Javert 加 token 计量后定档。
**reconfirm 档纯算力费**（价值档 vconf/vrev/vinfo=0，REJECT 不计价值费）。前端展示主体是任务级 `native_result`（引擎原生结果，按 `engine_id` 分流原生面板），`UnifiedFinding` 降级为计价/汇总徽章——详见 `bff/README.md`。

> **前端计价已切（package-audit-flow）**：前端弃用「积分+分层」展示，改「按份 flat + 激活码份数配额」（每份单价 = Σ细项 × 折扣，跑完扣 1 份）。BFF `app_pricing_catalog` 仍分层，属后端轨道（待接份数接口，见 `openspec/changes/package-audit-flow/design.md` 后端清单）。

## 登录

主入口「账号登录」`POST /api/auth/login` → 校验 142 `javert_users`(bcrypt 同库) → 首次自动建 `acc_jv_<sha1>` 账户+钱包。体验码(`TRIAL-PKDP-F3VC-VTQB`)/免码注册为次要入口。

## 文档指针

| 看什么 | 在哪 |
|---|---|
| 逐故事实施+验证记录（27 故事） | `tasks/prd-yibao-audit-platform.md`(正向 PRD) + `prd.json`(notes 有验证证据) |
| 后端运行/接口/连通性/环境变量 | `../bff/README.md` |
| 前端运行/页面/登录/演示部署 | `README.md` |
| 按份/激活码前端改造 + 后端待办清单 | `openspec/changes/package-audit-flow/`（proposal/design/specs/tasks） |
| `PRD.md` | ⚠️ 旧逆向 Mock 说明，已被正向 PRD 取代 |
| 工作区全局（142/sglang/各项目） | `../../CLAUDE.md` |
