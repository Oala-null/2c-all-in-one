"""订单 / 支付 / 充值单测（US-007 / US-008 / US-009）。"""
from __future__ import annotations


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _balance(client, token: str) -> int:
    return client.get("/api/wallet", headers=_auth(token)).json()["balance_tokens"]


def _create_order(client, token: str, pack_id: str = "pack_499"):
    return client.post("/api/orders", json={"pack_id": pack_id}, headers=_auth(token))


def test_create_order(client, trial_token):
    """据积分包建单：金额/积分正确，订单号服务端生成。"""
    r = _create_order(client, trial_token, "pack_499")
    assert r.status_code == 200, r.text
    o = r.json()
    assert o["status"] == "created"
    assert o["amount_rmb"] == 499.0
    assert o["credits_total"] == 5500          # 5000 + 500 赠送
    assert o["order_no"].startswith("ORD")
    assert len(o["items"]) == 1
    assert o["items"][0]["credits"] == 5500


def test_bad_pack_rejected(client, trial_token):
    """不存在的积分包 → 400（防空单）。"""
    r = _create_order(client, trial_token, "pack_nope")
    assert r.status_code == 400


def test_payment_success_tops_up_wallet(client, trial_token):
    """支付成功 → 订单 paid + 钱包充值（5500 积分 × 1000 = 5,500,000 token）。"""
    before = _balance(client, trial_token)
    order = _create_order(client, trial_token, "pack_499").json()

    pay = client.post("/api/payments", json={"order_id": order["id"]}, headers=_auth(trial_token))
    assert pay.status_code == 200, pay.text
    pid = pay.json()["id"]
    assert pay.json()["status"] == "pending"

    cb = client.post(f"/api/payments/{pid}/callback", json={"success": True})
    assert cb.status_code == 200, cb.text
    assert cb.json()["status"] == "succeeded"

    # 订单已 paid
    o2 = client.get(f"/api/orders/{order['id']}", headers=_auth(trial_token)).json()
    assert o2["status"] == "paid"
    # 钱包 +5,500,000
    assert _balance(client, trial_token) == before + 5500 * 1000


def test_callback_idempotent_no_double_credit(client, trial_token):
    """重复回调只加一次币（幂等）。"""
    before = _balance(client, trial_token)
    order = _create_order(client, trial_token, "pack_99").json()  # 1000 积分
    pid = client.post("/api/payments", json={"order_id": order["id"]}, headers=_auth(trial_token)).json()["id"]

    # 连发 3 次成功回调
    for _ in range(3):
        cb = client.post(f"/api/payments/{pid}/callback", json={"success": True})
        assert cb.status_code == 200
        assert cb.json()["status"] == "succeeded"

    # 只充一次：+1000 积分 × 1000 = 1,000,000 token
    assert _balance(client, trial_token) == before + 1000 * 1000


def test_payment_failure_no_credit(client, trial_token):
    """支付失败 → payment failed + 订单 cancelled + 钱包不动。"""
    before = _balance(client, trial_token)
    order = _create_order(client, trial_token, "pack_499").json()
    pid = client.post("/api/payments", json={"order_id": order["id"]}, headers=_auth(trial_token)).json()["id"]

    cb = client.post(f"/api/payments/{pid}/callback", json={"success": False})
    assert cb.status_code == 200
    assert cb.json()["status"] == "failed"

    o2 = client.get(f"/api/orders/{order['id']}", headers=_auth(trial_token)).json()
    assert o2["status"] == "cancelled"
    assert _balance(client, trial_token) == before    # 未充值
