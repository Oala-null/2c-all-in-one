"""订单服务（US-007，capability: order）。

订单状态机：created → pending_payment → paid →（refunded）/ cancelled / expired
- 订单号服务端生成且唯一；空单 / 金额 0 被拒
- 状态流转受 _ALLOWED 校验，非法流转抛 OrderError
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Account, CreditPack, Order, OrderItem


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _new_id(prefix: str) -> str:
    return f"{prefix}_" + uuid.uuid4().hex[:16]


def _order_no() -> str:
    """服务端生成订单号：ORD + UTC 时间 + 4 hex（唯一约束兜底防撞）。"""
    return "ORD" + _now().strftime("%Y%m%d%H%M%S") + uuid.uuid4().hex[:4].upper()


# 合法状态流转
_ALLOWED: dict[str, set[str]] = {
    "created": {"pending_payment", "cancelled", "expired"},
    "pending_payment": {"paid", "cancelled", "expired"},
    "paid": {"refunded"},
    "refunded": set(),
    "cancelled": set(),
    "expired": set(),
}


class OrderError(ValueError):
    """订单业务错误（路由层转 400）。"""


def create_order_from_pack(db: Session, *, account: Account, pack_id: str) -> Order:
    """据积分包建单（status=created）。空包 / 金额 0 被拒。"""
    pack = db.get(CreditPack, pack_id)
    if pack is None or not pack.active:
        raise OrderError("积分包不存在或已下架")
    amount = float(pack.rmb_price)
    if amount <= 0:
        raise OrderError("订单金额必须大于 0")
    credits_total = pack.credits + pack.bonus_credits

    order = Order(
        id=_new_id("order"),
        order_no=_order_no(),
        account_id=account.id,
        tenant_id=account.tenant_id,
        kind="credit_pack",
        status="created",
        amount_rmb=amount,
        credits_total=credits_total,
        currency="CNY",
        meta={"pack_id": pack_id},
        expires_at=_now() + timedelta(hours=2),
    )
    db.add(order)
    db.flush()
    db.add(OrderItem(
        id=_new_id("oi"),
        order_id=order.id,
        item_type="credit_pack",
        ref_id=pack_id,
        name=pack.name,
        quantity=1,
        unit_price_rmb=amount,
        credits=credits_total,
    ))
    db.commit()
    db.refresh(order)
    return order


def get_order(db: Session, order_id: str, account: Account) -> Order | None:
    """取本账户的订单；不存在或越权返回 None。"""
    o = db.get(Order, order_id)
    if o is None or o.account_id != account.id:
        return None
    return o


def list_orders(db: Session, account: Account) -> list[Order]:
    return list(
        db.scalars(
            select(Order).where(Order.account_id == account.id).order_by(Order.created_at.desc())
        )
    )


def transition(db: Session, order: Order, to_status: str) -> Order:
    """状态流转（校验 + 落库）。非法流转抛 OrderError。"""
    if to_status not in _ALLOWED.get(order.status, set()):
        raise OrderError(f"非法订单状态流转 {order.status} -> {to_status}")
    order.status = to_status
    if to_status == "paid":
        order.paid_at = _now()
    db.commit()
    db.refresh(order)
    return order
