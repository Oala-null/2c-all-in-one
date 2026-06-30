"""双入口 auth + 租户隔离单测（任务 9.x）。"""
import pytest

from app.models import ExperienceCode, Lead, TokenWallet
from app.services import auth as auth_svc


def test_register_saas_creates_account_and_wallet(db):
    acc, token = auth_svc.register_saas(db, phone="138", name="王建国", org="上海医保局", role="ybj")
    db.commit()
    assert acc.kind == "saas"
    assert acc.role == "ybj"
    wal = db.get(TokenWallet, acc.wallet_id)
    assert wal.source == "topup"
    assert wal.balance_tokens > 0
    assert auth_svc.resolve_principal(db, token).id == acc.id


def test_enter_with_code_creates_trial_and_lead(db, seed_info):
    code = seed_info["demo_code"]
    acc, ec, token = auth_svc.enter_with_code(db, code=code, phone="139", organization="十院")
    db.commit()
    assert acc.kind == "trial"
    # 共用体验码授予的钱包
    assert acc.wallet_id == db.get(ExperienceCode, ec.id).wallet_id
    assert db.get(TokenWallet, acc.wallet_id).source == "grant"
    # 留资
    leads = db.query(Lead).filter(Lead.code_id == ec.id).all()
    assert len(leads) == 1 and leads[0].organization == "十院"


def test_require_internal(db):
    acc, _ = auth_svc.register_saas(db, phone="1", name="x", org="o", role="ybj")
    db.commit()
    with pytest.raises(auth_svc.AuthError):
        auth_svc.require_internal(acc)


def test_cross_tenant_denied(db):
    a, _ = auth_svc.register_saas(db, phone="1", name="A", org="orgA", role="ybj")
    b, _ = auth_svc.register_saas(db, phone="2", name="B", org="orgB", role="yljg")
    db.commit()
    # A 访问 B 的资源 → 拒绝
    with pytest.raises(auth_svc.AuthError):
        auth_svc.assert_owns(a, b.id, b.tenant_id)
    # 访问自己的 → 放行
    auth_svc.assert_owns(a, a.id, a.tenant_id)
