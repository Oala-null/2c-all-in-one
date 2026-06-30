"""定价服务（US-005 / US-006，capability: pricing）。

- 定价目录：DB 驱动（app_pricing_catalog），改价不改代码
- 积分包：DB 驱动（app_credit_pack），RMB → 积分（含赠送）
- 结算工具：分层定价 settle_credits()，供任务结算（US-010）复用
"""
from __future__ import annotations

import math

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import CreditPack, PricingCatalog

# 疑点档位 → 价值附加费字段映射
_VERDICT_FIELD = {
    "confirmed_issue": "value_credit_confirmed",
    "needs_review": "value_credit_review",
    "info": "value_credit_info",
}


def list_catalog(db: Session) -> list[PricingCatalog]:
    """全部启用中的定价目录行。"""
    # 注意：用 == True（渲染 active = 1），不用 .is_(True)（MSSQL 渲染成 IS 1 语法错）
    return list(db.scalars(select(PricingCatalog).where(PricingCatalog.active == True)))  # noqa: E712


def list_credit_packs(db: Session) -> list[CreditPack]:
    """全部启用中的积分包（按展示顺序）。"""
    return list(
        db.scalars(
            select(CreditPack)
            .where(CreditPack.active == True)  # noqa: E712
            .order_by(CreditPack.sort_order)
        )
    )


def resolve_pricing(db: Session, engine_id: str, module_id: str | None = None) -> PricingCatalog | None:
    """取某引擎(/模块)的定价行；module 命中优先，否则回退到该引擎任一启用行。"""
    rows = [r for r in list_catalog(db) if r.engine_id == engine_id]
    if not rows:
        return None
    if module_id:
        for r in rows:
            if r.module_id == module_id:
                return r
    return rows[0]


def base_credits_for_tokens(output_tokens: int, pricing: PricingCatalog | None) -> int:
    """算力费 = ceil(output_tokens / credit_ratio × token_markup)。

    token 缺失（=0）时回退到 base_credit_per_case 兜底。
    """
    markup = float(pricing.token_markup) if pricing else 1.0
    base_fallback = pricing.base_credit_per_case if pricing else 0
    if output_tokens <= 0:
        return base_fallback
    ratio = get_settings().credit_ratio
    return math.ceil(output_tokens / ratio * markup)


def value_credits_for_findings(counts: dict[str, int], pricing: PricingCatalog | None) -> int:
    """价值附加费 = Σ 档位计数 × 该档单价。"""
    if pricing is None:
        return 0
    total = 0
    for verdict, field in _VERDICT_FIELD.items():
        total += counts.get(verdict, 0) * getattr(pricing, field)
    return total
