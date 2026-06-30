"""钱包 / 积分展示（任务 7.4 / 11.5，capability: token-wallet）。"""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.models import Account, TokenWallet
from app.routers.deps import current_principal
from app.schemas.api import WalletTxnView, WalletView
from app.services import wallet as wallet_svc

router = APIRouter(prefix="/api/wallet", tags=["wallet"])


@router.get("", response_model=WalletView)
def get_wallet(acc: Account = Depends(current_principal), db: Session = Depends(get_db)) -> WalletView:
    w: TokenWallet = db.get(TokenWallet, acc.wallet_id)
    balance = w.balance_tokens
    return WalletView(
        wallet_id=w.id,
        balance_tokens=balance,
        credits=wallet_svc.tokens_to_credits(balance),
        credit_ratio=get_settings().credit_ratio,
        source=w.source,
    )


@router.get("/transactions", response_model=list[WalletTxnView])
def get_transactions(acc: Account = Depends(current_principal), db: Session = Depends(get_db)) -> list[WalletTxnView]:
    return [
        WalletTxnView(
            id=t.id,
            delta_tokens=t.delta_tokens,
            delta_credits=wallet_svc.tokens_to_credits(t.delta_tokens),
            reason=t.reason,
            task_id=t.task_id,
            order_id=t.order_id,
            created_at=t.created_at,
        )
        for t in wallet_svc.list_transactions(db, acc.wallet_id)
    ]
