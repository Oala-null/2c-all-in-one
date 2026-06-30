"""分层结算单测（US-010）：算力费 + 价值费 → 台账落账。"""
from __future__ import annotations


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def test_settlement_base_plus_value(client, db, trial_token):
    """javert R101+RD12（2 确诊）：算力费 + 价值费拆分正确，写台账。"""
    from app.models import UsageSettlement

    r = client.post("/api/tasks", headers=_auth(trial_token), json={
        "engine_id": "javert", "config": {"patient_id": "J66252", "rules": ["R101", "RD12"]},
    })
    assert r.status_code == 200, r.text
    task = r.json()

    st = db.query(UsageSettlement).filter(UsageSettlement.task_id == task["id"]).one()
    assert st.output_tokens == 2500          # 1200 + 1300
    assert st.confirmed_count == 2
    assert st.base_credits == 4              # ceil(2500/1000 × 1.5)
    assert st.value_credits == 100           # 2 确诊 × 50
    assert st.total_credits == 104
    # 钱包扣减 = 结算积分 × credit_ratio
    assert task["consumed_tokens"] == 104 * 1000


def test_settlement_per_task_row(client, db, trial_token):
    """每个任务一条结算台账。"""
    from app.models import UsageSettlement

    before = db.query(UsageSettlement).count()
    client.post("/api/tasks", headers=_auth(trial_token), json={
        "engine_id": "drg_reconfirm", "config": {"patient_id": "J66252"},
    })
    db.expire_all()
    assert db.query(UsageSettlement).count() == before + 1
