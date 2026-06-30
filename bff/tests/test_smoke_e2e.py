"""端到端冒烟（US-026）：进入→充值→建任务→出结论→结算 全链路 + 对账。"""
from __future__ import annotations


def _auth(t: str) -> dict:
    return {"Authorization": f"Bearer {t}"}


def test_full_chain_smoke(client, db, trial_token):
    """一条龙：体验码进入 → 买积分包 → 建任务 → 出疑点 → 结算落账 → 钱包对账。"""
    from app.models import UsageSettlement

    H = _auth(trial_token)

    # 0) 初始余额
    bal0 = client.get("/api/wallet", headers=H).json()["balance_tokens"]

    # 1) 充值：买标准包 ¥499 = 5500 积分
    order = client.post("/api/orders", json={"pack_id": "pack_499"}, headers=H).json()
    assert order["status"] == "created"
    pay = client.post("/api/payments", json={"order_id": order["id"]}, headers=H).json()
    cb = client.post(f"/api/payments/{pay['id']}/callback", json={"success": True}).json()
    assert cb["status"] == "succeeded"
    bal1 = client.get("/api/wallet", headers=H).json()["balance_tokens"]
    assert bal1 - bal0 == 5500 * 1000  # 充值到账

    # 2) 建任务：javert 点菜 J66252 × R101+RD12（命中预计算秒出）
    task = client.post("/api/tasks", headers=H, json={
        "engine_id": "javert", "config": {"patient_id": "J66252", "rules": ["R101", "RD12"]},
    }).json()
    assert task["status"] == "completed"
    # 3) 出结论：真实三档 + 疑点
    assert task["summary_counts"]["confirmed_issue"] == 2
    assert len(task["findings"]) == 2
    assert all("verdict" in f and "evidence" in f for f in task["findings"])

    # 4) 结算落账：app_usage_settlement 有该任务一条
    st = db.query(UsageSettlement).filter(UsageSettlement.task_id == task["id"]).one()
    assert st.total_credits == st.base_credits + st.value_credits
    assert task["consumed_tokens"] == st.total_credits * 1000

    # 5) 钱包对账：扣减 == 结算额
    bal2 = client.get("/api/wallet", headers=H).json()["balance_tokens"]
    assert bal1 - bal2 == task["consumed_tokens"]

    # 6) 流水齐全：至少 1 笔 topup + 1 笔 consume
    txns = client.get("/api/wallet/transactions", headers=H).json()
    reasons = [t["reason"] for t in txns]
    assert "topup" in reasons and "consume" in reasons

    # 7) 导出报告可下载（含 task/findings/settlement）
    exp = client.get(f"/api/tasks/{task['id']}/export?token={trial_token}")
    assert exp.status_code == 200
    body = exp.json()
    assert body["task"]["id"] == task["id"]
    assert len(body["findings"]) == 2
    assert body["settlement"]["confirmed_count"] == 2


def test_health_reports_dependencies(client):
    """健康检查反映依赖（db 必真；引擎按可达性）。"""
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["dependencies"]["db"] is True
    assert "javert" in body["dependencies"]
    assert "reconfirm" in body["dependencies"]
