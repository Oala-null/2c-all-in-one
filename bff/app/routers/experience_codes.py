"""体验码管理 / 演示控制台（任务 8.x / 11.4，capability: experience-code）。

生成体验码 = 内部员工专属（演示控制台）。
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Account, ExperienceCode
from app.routers.deps import current_principal
from app.schemas.api import CodeView, CreateCodeRequest
from app.services import auth as auth_svc
from app.services import experience_code as code_svc
from app.services import wallet as wallet_svc

router = APIRouter(prefix="/api/experience-codes", tags=["experience-code"])


def _to_view(db: Session, ec: ExperienceCode) -> CodeView:
    return CodeView(
        id=ec.id,
        code=ec.code,
        customer_name=ec.customer_name,
        customer_role=ec.customer_role,
        scope_engines=ec.scope_engines,
        patient_whitelist=ec.patient_whitelist,
        quota_tokens=ec.quota_tokens,
        balance_tokens=wallet_svc.get_balance(db, ec.wallet_id),
        status=ec.status,
        expires_at=ec.expires_at,
        preset_menu=ec.preset_menu,
    )


@router.post("", response_model=CodeView)
def create_code(
    req: CreateCodeRequest,
    acc: Account = Depends(current_principal),
    db: Session = Depends(get_db),
) -> CodeView:
    """生成体验码（演示控制台，内部员工）。"""
    try:
        auth_svc.require_internal(acc)
    except auth_svc.AuthError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    ec = code_svc.create_code(
        db,
        created_by=acc.id,
        customer_name=req.customer_name,
        customer_role=req.customer_role,
        scope_engines=req.scope_engines,
        patient_whitelist=req.patient_whitelist,
        quota_tokens=req.quota_tokens,
        valid_days=req.valid_days,
        preset_menu=req.preset_menu,
    )
    db.commit()
    return _to_view(db, ec)


@router.get("", response_model=list[CodeView])
def list_codes(
    acc: Account = Depends(current_principal),
    db: Session = Depends(get_db),
) -> list[CodeView]:
    """列出本人生成的体验码（内部员工）。"""
    try:
        auth_svc.require_internal(acc)
    except auth_svc.AuthError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    rows = db.query(ExperienceCode).filter(ExperienceCode.created_by == acc.id).all()
    for ec in rows:
        code_svc.refresh_status(db, ec)
    db.commit()
    return [_to_view(db, ec) for ec in rows]
