"""订单路由（US-007，capability: order）。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Account, Order
from app.routers.deps import current_principal
from app.schemas.api import CreateOrderRequest, OrderItemView, OrderView
from app.services import orders as orders_svc

router = APIRouter(prefix="/api/orders", tags=["orders"])


def _to_view(order: Order) -> OrderView:
    return OrderView(
        id=order.id,
        order_no=order.order_no,
        kind=order.kind,
        status=order.status,
        amount_rmb=float(order.amount_rmb),
        credits_total=order.credits_total,
        currency=order.currency,
        created_at=order.created_at,
        paid_at=order.paid_at,
        expires_at=order.expires_at,
        items=[
            OrderItemView(
                item_type=it.item_type,
                ref_id=it.ref_id,
                name=it.name,
                quantity=it.quantity,
                unit_price_rmb=float(it.unit_price_rmb),
                credits=it.credits,
            )
            for it in order.items
        ],
    )


@router.post("", response_model=OrderView)
def create_order(
    req: CreateOrderRequest,
    acc: Account = Depends(current_principal),
    db: Session = Depends(get_db),
) -> OrderView:
    try:
        order = orders_svc.create_order_from_pack(db, account=acc, pack_id=req.pack_id)
    except orders_svc.OrderError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return _to_view(order)


@router.get("", response_model=list[OrderView])
def list_orders(
    acc: Account = Depends(current_principal),
    db: Session = Depends(get_db),
) -> list[OrderView]:
    return [_to_view(o) for o in orders_svc.list_orders(db, acc)]


@router.get("/{order_id}", response_model=OrderView)
def get_order(
    order_id: str,
    acc: Account = Depends(current_principal),
    db: Session = Depends(get_db),
) -> OrderView:
    order = orders_svc.get_order(db, order_id, acc)
    if order is None:
        raise HTTPException(status_code=404, detail="订单不存在")
    return _to_view(order)
