"""支付路由（US-008 / US-009，capability: payment）。

- POST /api/payments              创建支付意图（需鉴权 + 订单归属校验）
- POST /api/payments/{id}/callback 支付回调（模拟网关 webhook，无鉴权，靠 verify_callback 验真）
- GET  /api/payments/{id}         查询支付（需鉴权 + 归属校验）
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Account, Order, Payment
from app.routers.deps import current_principal
from app.schemas.api import CreatePaymentRequest, PaymentCallbackRequest, PaymentView
from app.services import orders as orders_svc
from app.services import payments as payments_svc

router = APIRouter(prefix="/api/payments", tags=["payments"])


def _to_view(p: Payment) -> PaymentView:
    return PaymentView(
        id=p.id,
        order_id=p.order_id,
        provider=p.provider,
        intent_id=p.intent_id,
        status=p.status,
        amount_rmb=float(p.amount_rmb),
        currency=p.currency,
        created_at=p.created_at,
        paid_at=p.paid_at,
    )


@router.post("", response_model=PaymentView)
def create_payment(
    req: CreatePaymentRequest,
    acc: Account = Depends(current_principal),
    db: Session = Depends(get_db),
) -> PaymentView:
    order = orders_svc.get_order(db, req.order_id, acc)
    if order is None:
        raise HTTPException(status_code=404, detail="订单不存在")
    try:
        payment = payments_svc.create_payment(db, order=order, provider_name=req.provider)
    except (payments_svc.PaymentError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return _to_view(payment)


@router.post("/{payment_id}/callback", response_model=PaymentView)
def payment_callback(
    payment_id: str,
    req: PaymentCallbackRequest,
    db: Session = Depends(get_db),
) -> PaymentView:
    payment = payments_svc.get_payment(db, payment_id)
    if payment is None:
        raise HTTPException(status_code=404, detail="支付单不存在")
    payment = payments_svc.handle_callback(db, payment=payment, success=req.success, raw=req.raw)
    return _to_view(payment)


@router.get("/{payment_id}", response_model=PaymentView)
def get_payment(
    payment_id: str,
    acc: Account = Depends(current_principal),
    db: Session = Depends(get_db),
) -> PaymentView:
    payment = payments_svc.get_payment(db, payment_id)
    if payment is None:
        raise HTTPException(status_code=404, detail="支付单不存在")
    # 归属校验：支付单的订单须属于当前账户
    order = db.get(Order, payment.order_id)
    if order is None or order.account_id != acc.id:
        raise HTTPException(status_code=404, detail="支付单不存在")
    return _to_view(payment)
