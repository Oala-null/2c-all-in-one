"""路由公共依赖：认证主体解析。"""
from __future__ import annotations

from fastapi import Depends, Header, HTTPException
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Account
from app.services import auth as auth_svc


def current_principal(
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> Account:
    """从 `Authorization: Bearer <token>` 解析当前账户。"""
    token = None
    if authorization:
        token = authorization[7:].strip() if authorization.lower().startswith("bearer ") else authorization.strip()
    try:
        return auth_svc.resolve_principal(db, token)
    except auth_svc.AuthError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
