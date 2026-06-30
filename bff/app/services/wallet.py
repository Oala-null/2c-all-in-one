"""token 钱包 + 计量（任务 7.1-7.4，capability: token-wallet）。

计费按 output token。每条预算结果带 cost_tokens；消费时按记录值扣。
SaaS 账户与体验码共用同一钱包原语，只是 source 不同（充值 topup vs 授予 grant）。
前台展示换算成积分（1 积分 = N token，N 可配）。
"""
from __future__ import annotations

import uuid

from sqlalchemy import update
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import TokenWallet, WalletTxn


class InsufficientBalanceError(Exception):
    """余额不足：任务在执行前被拦截，钱包不部分扣减。"""


def create_wallet(db: Session, *, balance_tokens: int, source: str) -> TokenWallet:
    """新建钱包。source ∈ {topup, grant}。"""
    wallet = TokenWallet(id="w_" + uuid.uuid4().hex[:16], balance_tokens=balance_tokens, source=source)
    db.add(wallet)
    db.flush()
    return wallet


def get_balance(db: Session, wallet_id: str) -> int:
    wallet = db.get(TokenWallet, wallet_id)
    return wallet.balance_tokens if wallet else 0


def deduct(db: Session, wallet_id: str, amount: int, *, reason: str = "consume",
           task_id: str | None = None) -> None:
    """原子扣减。余额不足抛 InsufficientBalanceError（不部分扣）。

    用条件 UPDATE（balance >= amount）保证原子性；SQLite 写串行天然防竞态。
    """
    if amount < 0:
        raise ValueError("扣减金额不能为负")
    if amount == 0:
        return
    result = db.execute(
        update(TokenWallet)
        .where(TokenWallet.id == wallet_id, TokenWallet.balance_tokens >= amount)
        .values(balance_tokens=TokenWallet.balance_tokens - amount)
    )
    if result.rowcount != 1:
        raise InsufficientBalanceError(f"钱包 {wallet_id} 余额不足，需 {amount}")
    db.add(WalletTxn(
        id="tx_" + uuid.uuid4().hex[:16],
        wallet_id=wallet_id,
        delta_tokens=-amount,
        reason=reason,
        task_id=task_id,
    ))
    db.flush()


def record_demo_free(db: Session, wallet_id: str, *, task_id: str | None = None) -> None:
    """演示免单（US-004）：记 0 流水留痕，不动余额。"""
    db.add(WalletTxn(
        id="tx_" + uuid.uuid4().hex[:16],
        wallet_id=wallet_id,
        delta_tokens=0,
        reason="demo_free",
        task_id=task_id,
    ))
    db.flush()


def credit(db: Session, wallet_id: str, amount: int, *, reason: str = "topup",
           order_id: str | None = None, task_id: str | None = None) -> None:
    """充值 / 授予。order_id 关联充值订单（US-009 对账）。"""
    db.execute(
        update(TokenWallet)
        .where(TokenWallet.id == wallet_id)
        .values(balance_tokens=TokenWallet.balance_tokens + amount)
    )
    db.add(WalletTxn(
        id="tx_" + uuid.uuid4().hex[:16],
        wallet_id=wallet_id,
        delta_tokens=amount,
        reason=reason,
        order_id=order_id,
        task_id=task_id,
    ))
    db.flush()


def list_transactions(db: Session, wallet_id: str, limit: int = 50) -> list[WalletTxn]:
    """钱包流水（倒序），充值 + 消费台账。"""
    from sqlalchemy import select
    return list(
        db.scalars(
            select(WalletTxn)
            .where(WalletTxn.wallet_id == wallet_id)
            .order_by(WalletTxn.created_at.desc())
            .limit(limit)
        )
    )


def tokens_to_credits(tokens: int) -> float:
    """token → 积分（1 积分 = N token，N 可配）。"""
    ratio = get_settings().credit_ratio
    return round(tokens / ratio, 2)


def credits_to_tokens(credits: int) -> int:
    """积分 → token（充值落账用，1 积分 = N token）。"""
    return int(credits) * get_settings().credit_ratio
