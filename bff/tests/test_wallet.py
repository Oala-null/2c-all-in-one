"""token 钱包单测（任务 7.x）。"""
import pytest

from app.services import wallet as w
from app.services.wallet import InsufficientBalanceError


def test_deduct_success(db):
    wal = w.create_wallet(db, balance_tokens=5000, source="grant")
    db.commit()
    w.deduct(db, wal.id, 3500, reason="consume", task_id="t1")
    db.commit()
    assert w.get_balance(db, wal.id) == 1500


def test_insufficient_balance_no_partial_charge(db):
    wal = w.create_wallet(db, balance_tokens=1000, source="grant")
    db.commit()
    with pytest.raises(InsufficientBalanceError):
        w.deduct(db, wal.id, 3500)
    db.commit()
    # 未部分扣减
    assert w.get_balance(db, wal.id) == 1000


def test_credit_topup(db):
    wal = w.create_wallet(db, balance_tokens=0, source="topup")
    db.commit()
    w.credit(db, wal.id, 2000, reason="topup")
    db.commit()
    assert w.get_balance(db, wal.id) == 2000


def test_tokens_to_credits():
    # BFF_CREDIT_RATIO=1000 → 3500 token = 3.5 积分
    assert w.tokens_to_credits(3500) == 3.5
