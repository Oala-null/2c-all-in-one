"""端到端 / 验收（任务 10.x / 12.3 / 12.4）。

体验码进入 → 点菜 → 秒出疑点 → 积分扣减，全链路；跨引擎三档汇总。
"""
import json
import math


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _expected_consumed(client, engine_id: str, output_tokens: int, findings: list) -> int:
    """据定价目录 + 实际 findings 算分层结算应扣 token（US-010）。"""
    cat = client.get("/api/pricing/catalog").json()
    ratio = cat["credit_ratio"]
    pr = next(it for it in cat["items"] if it["engine_id"] == engine_id)
    base = math.ceil(output_tokens / ratio * pr["token_markup"])
    value = (
        sum(1 for f in findings if f["verdict"] == "confirmed_issue") * pr["value_credit_confirmed"]
        + sum(1 for f in findings if f["verdict"] == "needs_review") * pr["value_credit_review"]
        + sum(1 for f in findings if f["verdict"] == "info") * pr["value_credit_info"]
    )
    return (base + value) * ratio


def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["dependencies"]["db"] is True


def test_engine_market_scoped_to_code(client, trial_token):
    r = client.get("/api/engines", headers=_auth(trial_token))
    assert r.status_code == 200
    ids = {e["id"] for e in r.json()}
    assert ids == {"javert", "drg_reconfirm", "dip_grouping"}  # demo 码范围内三个引擎（含 dip_grouping）
    # 卡片配色：Javert 紫 / DRG 青
    colors = {e["id"]: e["color"] for e in r.json()}
    assert colors["javert"] == "#8b5cf6"
    assert colors["drg_reconfirm"] == "#06b6d4"


def test_menu_schema_drives_form(client, trial_token):
    r = client.get("/api/engines/javert/menu-schema", headers=_auth(trial_token))
    assert r.status_code == 200
    schema = r.json()
    assert [f["key"] for f in schema["fields"]] == ["patient_id", "rules"]
    # reconfirm 仅选病案
    r2 = client.get("/api/engines/drg_reconfirm/menu-schema", headers=_auth(trial_token))
    assert [f["key"] for f in r2.json()["fields"]] == ["patient_id"]


def test_e2e_javert_point_menu_assembled(client, trial_token):
    # 钱包初值
    w0 = client.get("/api/wallet", headers=_auth(trial_token)).json()["balance_tokens"]
    # 点菜 R101 + RD12（均在 J66252 上 VIOLATION）
    r = client.post("/api/tasks", headers=_auth(trial_token), json={
        "engine_id": "javert", "config": {"patient_id": "J66252", "rules": ["R101", "RD12"]},
    })
    assert r.status_code == 200, r.text
    task = r.json()
    assert task["status"] == "completed"   # 命中预计算，秒出
    assert task["source"] == "assembled"   # 零 GPU、不入队列
    verdicts = [f["verdict"] for f in task["findings"]]
    assert verdicts.count("confirmed_issue") == 2
    # 分层结算：算力费(output 2500 token) + 价值费(2 确诊)；扣减额 == 结算额
    expected = _expected_consumed(client, "javert", 2500, task["findings"])
    assert task["consumed_tokens"] == expected
    w1 = client.get("/api/wallet", headers=_auth(trial_token)).json()["balance_tokens"]
    assert w0 - w1 == expected


def test_e2e_reconfirm_review_report(client, trial_token):
    """reconfirm 翻转为 review 复核：J66252 首页与文书一致 → 全 ACCEPT、无疑点、纯算力费。"""
    r = client.post("/api/tasks", headers=_auth(trial_token), json={
        "engine_id": "drg_reconfirm", "config": {"patient_id": "J66252"},
    })
    assert r.status_code == 200, r.text
    task = r.json()
    assert task["status"] == "completed"
    # 纯算力费：reconfirm 档位价值费为 0；全 ACCEPT → 无 needs_review 疑点
    assert task["consumed_tokens"] == _expected_consumed(client, "drg_reconfirm", 4000, task["findings"])
    assert not any(f["verdict"] == "needs_review" for f in task["findings"])
    # 原生复核响应落 native_result，含逐条 review（主诊断 + 手术均 ACCEPT）
    nr = task["native_result"]
    assert nr and nr["review"]["main_diagnosis"]["decision"] == "ACCEPT"
    assert all(s["decision"] == "ACCEPT" for s in nr["review"]["surgeries"])
    # 价值费为 0（纯按 token 计价）
    cat = client.get("/api/pricing/catalog").json()
    pr = next(it for it in cat["items"] if it["engine_id"] == "drg_reconfirm")
    assert pr["value_credit_confirmed"] == 0 and pr["value_credit_review"] == 0 and pr["value_credit_info"] == 0


def test_cross_engine_three_tier_summary(client, trial_token):
    """12.4：Javert + reconfirm 疑点用同一三档徽章汇总。"""
    client.post("/api/tasks", headers=_auth(trial_token), json={
        "engine_id": "javert", "config": {"patient_id": "J66252", "rules": ["R101", "R210"]},
    })
    client.post("/api/tasks", headers=_auth(trial_token), json={
        "engine_id": "drg_reconfirm", "config": {"patient_id": "J66252"},
    })
    tasks = client.get("/api/tasks", headers=_auth(trial_token)).json()
    # 每个任务都用同一组三档键汇总
    tiers = {"confirmed_issue", "needs_review", "info"}
    for t in tasks:
        assert tiers == set(t["summary_counts"].keys())
    # 跨引擎合计三档
    agg = {k: 0 for k in tiers}
    engines = set()
    for t in tasks:
        engines.add(t["engine_id"])
        for k, v in t["summary_counts"].items():
            agg[k] += v
    assert engines == {"javert", "drg_reconfirm"}
    assert agg["confirmed_issue"] >= 1 and agg["needs_review"] >= 1


def test_out_of_scope_patient_rejected(client, trial_token):
    # J18906 不在 demo 码白名单
    r = client.post("/api/tasks", headers=_auth(trial_token), json={
        "engine_id": "javert", "config": {"patient_id": "J18906", "rules": ["R101"]},
    })
    assert r.status_code == 403


def test_insufficient_balance_blocks(client):
    """演示控制台开小额度码 → 进入 → 点菜超额 → 402，且不部分扣。"""
    internal = client.seed_info["internal_token"]  # type: ignore[attr-defined]
    # 内部员工生成小额度码
    rc = client.post("/api/experience-codes", headers=_auth(internal), json={
        "customer_name": "小额度客户", "customer_role": "yljg",
        "scope_engines": ["javert"], "patient_whitelist": ["J66252"],
        "quota_tokens": 1000, "valid_days": 7,
    })
    assert rc.status_code == 200, rc.text
    code = rc.json()["code"]
    token = client.post("/api/auth/experience-code", json={"code": code}).json()["token"]
    # 点菜 R101+RD12 = 2500 > 1000 → 402
    r = client.post("/api/tasks", headers=_auth(token), json={
        "engine_id": "javert", "config": {"patient_id": "J66252", "rules": ["R101", "RD12"]},
    })
    assert r.status_code == 402
    # 钱包未部分扣
    assert client.get("/api/wallet", headers=_auth(token)).json()["balance_tokens"] == 1000


def test_demo_console_internal_only(client, trial_token):
    r = client.post("/api/experience-codes", headers=_auth(trial_token), json={
        "customer_name": "x", "scope_engines": ["javert"], "patient_whitelist": ["J66252"],
        "quota_tokens": 1000,
    })
    assert r.status_code == 403


def test_sse_stream_delivers_findings(client, trial_token):
    task = client.post("/api/tasks", headers=_auth(trial_token), json={
        "engine_id": "javert", "config": {"patient_id": "J66252", "rules": ["R101"]},
    }).json()
    # SSE：EventSource 不能带头，token 走 query
    r = client.get(f"/api/tasks/{task['id']}/stream", params={"token": trial_token})
    assert r.status_code == 200
    assert "done" in r.text
    # 终态事件含 findings
    assert "confirmed_issue" in r.text


def test_tenant_isolation_on_get(client, trial_token):
    task = client.post("/api/tasks", headers=_auth(trial_token), json={
        "engine_id": "javert", "config": {"patient_id": "J66252", "rules": ["R101"]},
    }).json()
    # 另一主体（SaaS 注册）访问该任务 → 403
    other = client.post("/api/auth/register", json={"phone": "1", "name": "他", "org": "他司", "role": "ybj"}).json()["token"]
    r = client.get(f"/api/tasks/{task['id']}", headers=_auth(other))
    assert r.status_code == 403
