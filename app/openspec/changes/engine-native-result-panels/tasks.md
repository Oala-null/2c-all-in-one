## 1. DB 迁移（142 MSSQL）

- [x] 1.1 在 `create_app_schema.sql` 幂等新增 `app_task.native_result`（`NVARCHAR(MAX)`，存 JSON 字符串，对齐 `app_demo_patient.current_filing` 既有做法）
- [x] 1.2 在 142 用 `sqlcmd` 执行并独立复核列已建（红线：sqlite 测不出 MSSQL 差异）— 已建 `nvarchar(-1=MAX)`、nullable=1

## 2. BFF 持久化与透传

- [x] 2.1 `app/models.py`：`Task` 模型加 `native_result`（JSON），默认空
- [x] 2.2 任务编排：`run()` 返回的引擎原始结果落 `native_result`（live 路径）；确认离线 `PrecomputeResult.raw` 已存原生并接通（新增 `precompute_svc.assembled_native`）
- [x] 2.3 TaskView schema + 任务详情 API 透传 `native_result`，无值时返回 null 不报错
- [x] 2.4 校验 Javert `native_result` 落全量（含 CLEAN 条目），与 `_result_payload` 字段一致（`assembled_native` javert 返回全部 raw_json）

## 3. BFF reconfirm 翻转为 review 复核

- [x] 3.1 `reconfirm.py build_request`：把 `current_filing` 主诊断+手术映射成 `Recommendations`（非 `{}`），并把 `current_filing` 作审计回显字段传入（纯函数 `filing_to_recommendations` + `run()` 构造 + `--real` 预计算同源）
- [x] 3.2 `reconfirm.py menu_schema`：病案下拉只列有 `current_filing` GT 的患者（J66252/K03341/J18906）
- [x] 3.3 `normalizers.py`：删 `normalize_reconfirm` 的 phase1-vs-filing 盲评 diff；改为读 `review` 产编码复核报告（逐条 ACCEPT/REJECT + note_based_reasoning + evidence_chain，REJECT 高亮）
- [x] 3.4 `reconfirm.py meta/normalize`：定位文案改为"AI 编码复核报告"；REJECT 不计疑点价值费
- [x] 3.5 `app_pricing_catalog`/seed：reconfirm 档位改纯算力费（vconf/vrev/vinfo=0）
- [x] 3.6 `precompute/mock_data.py`：给 3 个 GT 患者补 `mock_review`（ACCEPT/REJECT 快照），供离线 demo 渲染报告
- [x] 3.7 `uv run pytest` 全绿（64 passed；调整 reconfirm 相关 golden/断言）

## 4. 前端原生面板

- [x] 4.1 `src/types/api.ts`：`TaskView` 加 `native_result`；补 Javert result / reconfirm review 的类型
- [x] 4.2 新增 `JavertResultPanel`：审核明细表（规则/判定/置信度/reasoning/证据/tool_calls），**只渲染非 CLEAN**
- [x] 4.3 新增 `ReconfirmReportPanel`：编码复核报告表（主诊断 + N 手术逐条 ACCEPT/REJECT，REJECT 高亮，展开 note_based_reasoning + 证据链）
- [x] 4.4 `TaskDetailPage.tsx`：按 `engine_id` 分流（javert/drg_reconfirm/default FindingCard），旧任务 `native_result` 为空时回退 FindingCard
- [x] 4.5 `npx tsc -b && npm run build` 通过

## 5. 端到端验证（连 142 真请求，非 sqlite/mock）

- [x] 5.1 BFF `BFF_DB_BACKEND=mssql` 起服务（:8089 临时实例，新代码连 142）；`curl /api/health` 全 true（db/javert/reconfirm）
- [x] 5.2 跑 J66252 reconfirm 任务 → `native_result.review` 主诊断+手术均 ACCEPT、`findings=[]`（无编码差异疑点）、consumed=6000（纯算力费，价值费 0）
- [x] 5.3 跑 Javert 任务 [R101,R191,R210] → `native_result` 含全量 3 行（含 CLEAN R191）、findings 仅 R101/R210（CLEAN 落库不入 findings）、summary 1 确诊+1 待核、consumed 71000（javert 价值费未回归）
- [x] 5.4 dip_grouping live 任务 → completed、`native_result` 为 dict（前端回退 FindingCard）、findings=[info]、钱包扣减 2000（登录/钱包/worker+SSE 无回归）

## 6. Ops：修复 /api/audit/run-batch 404（部署轨道，需授权）

<!-- 部署轨道（D6，需用户授权的生产动作）：用户选择"自行执行"。已确认生产 Javert@62:8090
     仍对 /api/audit/run-batch 返回 404；命令已交付（runbook §10 step 1-4：tar src → scp → unpack → kill-9 重拉）。-->
- [ ] 6.1 部署含 run-batch 的当前 Javert 构建到 192.168.31.62，按 `Javert/docs/deployment_192_62.md` 重启 systemd `javert-web` — 命令已交付用户执行
- [ ] 6.2 验证：`curl --max-time 10 -N -X POST http://192.168.31.62:8090/api/audit/run-batch -H 'Content-Type: application/json' -d '{"patient_id":"J66252","rules":["R191"]}'` 返回 SSE（start/trace/result），不再 404 — 命令已交付，待用户跑后回执
- [ ] 6.3 经 BFF javert 适配器端到端跑通点菜审核（live 路径不再"审核失败"）— 6.2 通过后我本地起临时 BFF 驱动验证
