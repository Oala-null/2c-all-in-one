"""引擎市场 + 动态表单契约（任务 2.x / 11.1 / 11.2，capability: engine-adapter）。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db import get_db
from app.engines.base import EngineContext
from app.engines.registry import EngineNotFoundError, get_registry
from app.models import Account, ExperienceCode
from app.routers.deps import current_principal
from app.schemas.engine import EngineMeta
from app.schemas.form import FormSchema
from app.services import engine_health

router = APIRouter(prefix="/api/engines", tags=["engines"])


@router.get("/health")
def engines_health(acc: Account = Depends(current_principal)) -> dict:
    """各引擎在线状态 `{engine_id: {online, latency_ms, checked_at}}`（前端按钮置灰用，US-005）。"""
    return engine_health.all_statuses()


def _whitelist_for(acc: Account, db: Session) -> list[str] | None:
    """trial 主体受体验码病案白名单约束；正式账户不限。"""
    if acc.experience_code_id:
        ec: ExperienceCode | None = db.get(ExperienceCode, acc.experience_code_id)
        if ec is not None:
            return ec.patient_whitelist
    return None


@router.get("", response_model=list[EngineMeta])
def list_engines(acc: Account = Depends(current_principal), db: Session = Depends(get_db)) -> list[EngineMeta]:
    """引擎市场：列出所有引擎卡片（trial 仅列范围内引擎）。"""
    registry = get_registry()
    metas = [a.meta() for a in registry.all()]
    if acc.experience_code_id:
        ec: ExperienceCode | None = db.get(ExperienceCode, acc.experience_code_id)
        if ec is not None:
            allowed = set(ec.scope_engines or [])
            metas = [m for m in metas if m.id in allowed]
    return metas


@router.get("/{engine_id}/menu-schema", response_model=FormSchema)
def menu_schema(
    engine_id: str,
    acc: Account = Depends(current_principal),
    db: Session = Depends(get_db),
) -> FormSchema:
    """该引擎的点菜动态表单（前端任务向导按此渲染）。"""
    try:
        adapter = get_registry().resolve(engine_id)
    except EngineNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    ctx = EngineContext(db, patient_whitelist=_whitelist_for(acc, db), account_id=acc.id)
    return adapter.menu_schema(ctx)
