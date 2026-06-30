# CLAUDE.md — 医保智能审核平台（app + bff）

**全中文开发**。本项目 = 把 **Javert(规则审核)** + **zadig_agent(DRG 编码反查)** 整合进一个可运行的 **2C SaaS**。
前端 `app/`（React19+Vite, :3000）· 后端 `bff/`（FastAPI+uv, :8088）· 数据落 142 SQL Server `zadig`（`app_*` 表 + 复用 `javert_users`）。

```
app (前端 :3000) ──/api 代理──> bff (FastAPI :8088) ──> Javert(:8090) / zadig_agent(:18080)
                                     └──> 142 zadig (app_* + javert_users)
```

## 先读这些
- **`README.md`** —— 总入口：架构 / 三种运行模式 / 环境变量 / 连通性校验 / 文档地图。
- **`app/CLAUDE.md`** —— 前端红线/踩坑/命令速查的**完整版**（改代码前必读）。
- `app/README.md`（前端）· `bff/README.md`（后端）。

## 红线（违反就出事，完整见 app/CLAUDE.md）
1. **BFF 要连 142 才有数据**：`BFF_DB_BACKEND=mssql`，默认 sqlite 是空库登不进。
2. **`NO_PROXY` 必须含** `127.0.0.1,192.168.31.62,192.168.31.142`，否则 httpx/前端代理走系统代理 502。
3. **MSSQL 布尔过滤用 `== True/False`，禁 `.is_(True/False)`**（sqlite 测不出，只在真 142 暴露）。
4. **`BFF_ENGINE_TIMEOUT ≥ 900`**：reconfirm 冷缓存长尾达 6 分钟。
5. **Javert `/api/audit/run-batch` 是本平台依赖的契约**，改 SSE 字段先同步 `bff/app/engines/javert.py`；生产 62:8090 当前仍 404（待部署）。
6. macOS 无 `timeout`，用 `curl --max-time`。改完**真起服务 + 真请求验证**，别信热重载/缓存。

## 命令速查
```bash
# 前端演示（零后端，最快）
cd app && npm install && VITE_DEMO_MODE=1 npm run dev      # http://localhost:3000

# 后端本地（sqlite，跑测试）
cd bff && uv sync && uv run pytest
cd bff && BFF_DB_BACKEND=sqlite uv run uvicorn app.main:app --reload --port 8088

# 后端连 142 + 真引擎
cd bff && uv sync --extra mssql
BFF_DB_BACKEND=mssql BFF_JAVERT_URL=http://192.168.31.62:8090 \
  BFF_RECONFIRM_URL=http://192.168.31.62:18080 \
  NO_PROXY=127.0.0.1,192.168.31.62,192.168.31.142 \
  PYTHONPATH=. uv run uvicorn app.main:app --port 8088

curl -s http://127.0.0.1:8088/api/health   # db/javert/reconfirm 应全 true
```

## 计价（已切「按份」）
前端弃用「积分+分层」，改 **按份/激活码份数配额**（每份单价 = Σ勾选细项×折扣，1 患者跑完扣 1 份）。
BFF `app_pricing_catalog` 仍分层 → 后端轨道待办，见 `app/openspec/changes/package-audit-flow/design.md`。

## 文档指针
| 看什么 | 在哪 |
|---|---|
| 逐故事实施+验证（27 故事） | `app/tasks/prd-yibao-audit-platform.md` + `app/prd.json` |
| 后端运行/接口/环境变量 | `bff/README.md` |
| 「按份」改造 + 后端待办清单 | `app/openspec/changes/package-audit-flow/` |
| 平台级 spec | `openspec/changes/bootstrap-2c-platform/` |
</content>
