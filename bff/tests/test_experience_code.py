"""体验码单测（任务 8.x）。"""
from datetime import timedelta

import pytest

from app.models import _now
from app.services import experience_code as ec_svc
from app.services import wallet as w


def _make(db, **kw):
    defaults = dict(
        created_by="acc_internal",
        customer_name="测试客户",
        customer_role="yljg",
        scope_engines=["javert"],
        patient_whitelist=["J66252"],
        quota_tokens=5000,
        valid_days=7,
    )
    defaults.update(kw)
    ec = ec_svc.create_code(db, **defaults)
    db.commit()
    return ec


def test_create_and_activate(db):
    ec = _make(db)
    assert ec.status == "inactive"
    got = ec_svc.validate_for_entry(db, ec.code)
    assert got.status == "active"  # 首次进入激活


def test_expired_rejected(db):
    ec = _make(db)
    ec.expires_at = _now() - timedelta(days=1)
    db.commit()
    with pytest.raises(ec_svc.CodeError) as e:
        ec_svc.validate_for_entry(db, ec.code)
    assert e.value.status == "expired"


def test_out_of_scope_engine_rejected(db):
    ec = _make(db, scope_engines=["javert"])
    with pytest.raises(ec_svc.CodeError) as e:
        ec_svc.check_scope(ec, engine_id="drg_reconfirm", patient_id="J66252")
    assert e.value.status == "out_of_scope"


def test_out_of_scope_patient_rejected(db):
    ec = _make(db, patient_whitelist=["J66252"])
    with pytest.raises(ec_svc.CodeError) as e:
        ec_svc.check_scope(ec, engine_id="javert", patient_id="J18906")
    assert e.value.status == "out_of_scope"


def test_quota_exhaustion_used_up(db):
    ec = _make(db, quota_tokens=1000)
    ec_svc.validate_for_entry(db, ec.code)  # active
    w.deduct(db, ec.wallet_id, 1000)  # 耗尽
    db.commit()
    ec_svc.mark_used_up_if_empty(db, ec)
    assert ec.status == "used_up"
