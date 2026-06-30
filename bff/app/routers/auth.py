"""双入口 auth 路由（任务 9.x，capability: tenancy-and-access）。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Account, ExperienceCode
from app.routers.deps import current_principal
from app.schemas.api import (
    AuthResponse,
    EnterCodeRequest,
    LoginRequest,
    PrincipalView,
    RegisterRequest,
)
from app.services import auth as auth_svc
from app.services import experience_code as code_svc
from app.services import wallet as wallet_svc

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/register", response_model=AuthResponse)
def register(req: RegisterRequest, db: Session = Depends(get_db)) -> AuthResponse:
    """免码注册（SaaS）→ 创建账户 + token 钱包。"""
    acc, token = auth_svc.register_saas(db, phone=req.phone, name=req.name, org=req.org, role=req.role)
    db.commit()
    return AuthResponse(token=token, account_id=acc.id, name=acc.name, role=acc.role,
                        kind=acc.kind, tenant_id=acc.tenant_id)


@router.post("/experience-code", response_model=AuthResponse)
def enter_code(req: EnterCodeRequest, db: Session = Depends(get_db)) -> AuthResponse:
    """体验码进入（trial）→ 创建 trial session + 留资。"""
    try:
        acc, _ec, token = auth_svc.enter_with_code(
            db, code=req.code, phone=req.phone, organization=req.organization
        )
    except code_svc.CodeError as exc:
        db.rollback()
        raise HTTPException(status_code=403, detail={"reason": exc.reason, "status": exc.status}) from exc
    db.commit()
    return AuthResponse(token=token, account_id=acc.id, name=acc.name, role=acc.role,
                        kind=acc.kind, tenant_id=acc.tenant_id)


@router.post("/login", response_model=AuthResponse)
def login(req: LoginRequest, db: Session = Depends(get_db)) -> AuthResponse:
    """账号登录：用 Javert 账号密码（142 javert_users，bcrypt）→ 关联 app_account。"""
    try:
        acc, token = auth_svc.login_with_javert_user(db, username=req.username, password=req.password)
    except auth_svc.AuthError as exc:
        db.rollback()
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    db.commit()
    return AuthResponse(token=token, account_id=acc.id, name=acc.name, role=acc.role,
                        kind=acc.kind, tenant_id=acc.tenant_id)


@router.get("/me", response_model=PrincipalView)
def me(acc: Account = Depends(current_principal), db: Session = Depends(get_db)) -> PrincipalView:
    """当前主体视图（含钱包/积分；trial 含体验码范围与预装菜）。"""
    balance = wallet_svc.get_balance(db, acc.wallet_id)
    view = PrincipalView(
        account_id=acc.id,
        name=acc.name,
        role=acc.role,
        kind=acc.kind,
        tenant_id=acc.tenant_id,
        can_generate_demo_code=acc.can_generate_demo_code,
        balance_tokens=balance,
        credits=wallet_svc.tokens_to_credits(balance),
    )
    if acc.experience_code_id:
        ec: ExperienceCode | None = db.get(ExperienceCode, acc.experience_code_id)
        if ec is not None:
            view.scope_engines = ec.scope_engines
            view.patient_whitelist = ec.patient_whitelist
            view.preset_menu = ec.preset_menu
    return view
