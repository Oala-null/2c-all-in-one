"""支付服务（US-008 创建意图 + US-009 成功充值，capability: payment）。

核心保证：
- 支付成功→钱包充值（订单积分 × credit_ratio → token）
- 幂等：同一 payment 重复/并发回调只加一次币（条件 UPDATE 原子认领 succeeded）
- 失败/取消：订单回到 cancelled，钱包不动
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import update
from sqlalchemy.orm import Session

from app.models import Account, Order, Payment
from app.services import wallet as wallet_svc
from app.services.payment_providers import get_provider


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _new_id(prefix: str) -> str:
    return f"{prefix}_" + uuid.uuid4().hex[:16]


class PaymentError(ValueError):
    """支付业务错误（路由层转 400）。"""


def create_payment(db: Session, *, order: Order, provider_name: str = "mock") -> Payment:
    """为订单创建支付意图，订单 created→pending_payment。"""
    if order.status not in ("created", "pending_payment"):
        raise PaymentError(f"订单状态 {order.status} 不可支付")
    provider = get_provider(provider_name)
    intent = provider.create_intent(
        order_id=order.id, amount_rmb=float(order.amount_rmb), currency=order.currency
    )
    payment = Payment(
        id=_new_id("pay"),
        order_id=order.id,
        provider=provider_name,
        intent_id=intent["intent_id"],
        status="pending",
        amount_rmb=order.amount_rmb,
        currency=order.currency,
    )
    db.add(payment)
    if order.status == "created":
        order.status = "pending_payment"
    db.commit()
    db.refresh(payment)
    return payment


def get_payment(db: Session, payment_id: str) -> Payment | None:
    return db.get(Payment, payment_id)


def handle_callback(db: Session, *, payment: Payment, success: bool, raw: dict | None = None) -> Payment:
    """处理支付回调。成功→订单 paid + 钱包充值（幂等）；失败→订单 cancelled。"""
    # 幂等终态：已成功/已终结，不再处理（杜绝重复加币）
    if payment.status in ("succeeded", "failed", "cancelled", "refunded"):
        return payment

    order = db.get(Order, payment.order_id)
    provider = get_provider(payment.provider)
    ok = bool(success) and provider.verify_callback({"success": success, **(raw or {})})

    if not ok:
        payment.status = "failed"
        payment.raw_callback = raw
        if order is not None and order.status == "pending_payment":
            order.status = "cancelled"
        db.commit()
        db.refresh(payment)
        return payment

    # 原子认领：仅当 payment 仍 created/pending 时置 succeeded（并发只有一个赢家）
    claimed = db.execute(
        update(Payment)
        .where(Payment.id == payment.id, Payment.status.in_(["created", "pending"]))
        .values(status="succeeded", paid_at=_now())
    ).rowcount
    if claimed != 1:
        # 并发败者：已有人处理过，绝不重复加币
        db.rollback()
        return get_payment(db, payment.id)

    db.refresh(payment)  # 同步 ORM（认领后状态=succeeded）
    payment.raw_callback = raw
    # 订单 → paid
    if order.status in ("created", "pending_payment"):
        order.status = "paid"
        order.paid_at = _now()
    # 钱包充值：订单积分 × credit_ratio → token
    acc = db.get(Account, order.account_id)
    wallet_svc.credit(
        db, acc.wallet_id, wallet_svc.credits_to_tokens(order.credits_total),
        reason="topup", order_id=order.id,
    )
    db.commit()
    db.refresh(payment)
    return payment
