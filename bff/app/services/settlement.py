"""任务用量结算（US-010，capability: settlement）。

分层定价：total_credits = 算力费(token) + 疑点价值费(VoI)
  base_credits  = ceil(output_tokens / credit_ratio × token_markup)
  value_credits = Σ 各档疑点数 × 该档单价
钱包以 token 计：deduct_tokens = total_credits × credit_ratio（原子扣减，余额不足抛错→402）。
每次结算落 app_usage_settlement 台账（含 token / 算力费 / 价值费 / 三档计数）。
"""
from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Account, Task, UsageSettlement
from app.schemas.common import Verdict
from app.schemas.finding import UnifiedFinding
from app.services import pricing as pricing_svc
from app.services import wallet as wallet_svc


def _counts(findings: list[UnifiedFinding]) -> dict[str, int]:
    counts = {v.value: 0 for v in Verdict}
    for f in findings:
        counts[f.verdict.value] = counts.get(f.verdict.value, 0) + 1
    return counts


def estimate_base_tokens(projected_tokens: int, engine_id: str, db: Session,
                         module_id: str | None = None) -> int:
    """创建前 402 预检用：仅按算力费估（价值费需跑后才知，由扣减原子兜底）。"""
    pricing = pricing_svc.resolve_pricing(db, engine_id, module_id)
    base_credits = pricing_svc.base_credits_for_tokens(projected_tokens, pricing)
    return base_credits * get_settings().credit_ratio


def settle_task(db: Session, *, task: Task, findings: list[UnifiedFinding],
                output_tokens: int, free: bool = False) -> UsageSettlement:
    """结算一个任务：算力费 + 价值费 → 原子扣减 → 落台账。设置 task.consumed_tokens。

    free=True（演示免单 US-004）：计费全部计 0、不扣余额，仅记 0 流水留痕。
    """
    module_id = (task.config or {}).get("module_id")
    pricing = pricing_svc.resolve_pricing(db, task.engine_id, module_id)
    counts = _counts(findings)

    acc = db.get(Account, task.account_id)
    if free:
        base_credits = value_credits = total_credits = 0
        deduct_tokens = 0
        wallet_svc.record_demo_free(db, acc.wallet_id, task_id=task.id)
    else:
        base_credits = pricing_svc.base_credits_for_tokens(output_tokens, pricing)
        value_credits = pricing_svc.value_credits_for_findings(counts, pricing)
        total_credits = base_credits + value_credits
        deduct_tokens = total_credits * get_settings().credit_ratio
        # 原子扣减（余额不足抛 InsufficientBalanceError → 路由 402，不部分扣）
        wallet_svc.deduct(db, acc.wallet_id, deduct_tokens, reason="consume", task_id=task.id)

    settlement = UsageSettlement(
        id="settle_" + uuid.uuid4().hex[:16],
        task_id=task.id,
        account_id=task.account_id,
        engine_id=task.engine_id,
        output_tokens=output_tokens,
        base_credits=base_credits,
        value_credits=value_credits,
        total_credits=total_credits,
        confirmed_count=counts.get(Verdict.CONFIRMED_ISSUE.value, 0),
        review_count=counts.get(Verdict.NEEDS_REVIEW.value, 0),
        info_count=counts.get(Verdict.INFO.value, 0),
    )
    db.add(settlement)
    task.consumed_tokens = deduct_tokens
    db.flush()
    return settlement
