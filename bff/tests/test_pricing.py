"""定价目录 / 积分包接口单测（US-005 / US-006）。"""
from __future__ import annotations


def test_pricing_catalog_public(client):
    """定价目录公开可读（无需鉴权），含 credit_ratio + 展示汇率 + 4 行目录。"""
    r = client.get("/api/pricing/catalog")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["credit_ratio"] == 1000
    assert body["rmb_per_credit"] > 0
    items = body["items"]
    assert len(items) == 4
    engines = {it["engine_id"] for it in items}
    assert engines == {"javert", "drg_reconfirm", "dip_grouping"}
    # javert 费用合规：确诊价值附加费 50 / 待核 15
    fee = next(it for it in items if it["module_id"] == "fee_compliance")
    assert fee["value_credit_confirmed"] == 50
    assert fee["value_credit_review"] == 15
    assert fee["token_markup"] == 1.5


def test_credit_packs_public(client):
    """积分包公开可读，按 sort_order 升序，total = credits + bonus。"""
    r = client.get("/api/credit-packs")
    assert r.status_code == 200, r.text
    packs = r.json()
    assert len(packs) == 3
    # 升序
    assert [p["id"] for p in packs] == ["pack_99", "pack_499", "pack_1999"]
    for p in packs:
        assert p["total_credits"] == p["credits"] + p["bonus_credits"]
    # 标准包 ¥499 = 5000 + 500 赠送
    std = next(p for p in packs if p["id"] == "pack_499")
    assert std["rmb_price"] == 499.0
    assert std["total_credits"] == 5500


def test_pricing_db_driven_change(client, db):
    """改 DB 即改价（DB 驱动，不改代码）。"""
    from app.models import PricingCatalog

    row = db.query(PricingCatalog).filter(PricingCatalog.module_id == "fee_compliance").one()
    row.value_credit_confirmed = 88
    db.commit()
    r = client.get("/api/pricing/catalog")
    fee = next(it for it in r.json()["items"] if it["module_id"] == "fee_compliance")
    assert fee["value_credit_confirmed"] == 88
