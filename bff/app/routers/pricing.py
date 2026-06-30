"""定价目录 / 积分包路由（US-005 / US-006，capability: pricing）。

公开只读：商城未登录也能看价目与积分包（前端 /store 无守卫）。
"""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.schemas.api import CreditPackView, PricingCatalogItem, PricingCatalogView
from app.services import pricing as pricing_svc

router = APIRouter(prefix="/api", tags=["pricing"])


@router.get("/pricing/catalog", response_model=PricingCatalogView)
def get_pricing_catalog(db: Session = Depends(get_db)) -> PricingCatalogView:
    """定价目录（DB 驱动）+ 积分换算/展示汇率。"""
    s = get_settings()
    items = [
        PricingCatalogItem(
            id=r.id,
            engine_id=r.engine_id,
            module_id=r.module_id,
            module_name=r.module_name,
            base_credit_per_case=r.base_credit_per_case,
            token_markup=float(r.token_markup),
            value_credit_confirmed=r.value_credit_confirmed,
            value_credit_review=r.value_credit_review,
            value_credit_info=r.value_credit_info,
        )
        for r in pricing_svc.list_catalog(db)
    ]
    return PricingCatalogView(
        credit_ratio=s.credit_ratio,
        rmb_per_credit=s.rmb_per_credit,
        items=items,
    )


@router.get("/credit-packs", response_model=list[CreditPackView])
def get_credit_packs(db: Session = Depends(get_db)) -> list[CreditPackView]:
    """RMB 积分包（含赠送）。"""
    return [
        CreditPackView(
            id=p.id,
            name=p.name,
            rmb_price=float(p.rmb_price),
            credits=p.credits,
            bonus_credits=p.bonus_credits,
            total_credits=p.credits + p.bonus_credits,
        )
        for p in pricing_svc.list_credit_packs(db)
    ]
