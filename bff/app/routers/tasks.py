"""任务编排路由（任务 10.x / 11.3，capability: task-orchestration）。"""
from __future__ import annotations

import json

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.orm import Session
from sse_starlette.sse import EventSourceResponse

from app.db import SessionLocal, get_db
from app.engines.registry import EngineNotFoundError
from app.models import Account, ExperienceCode, Task, UsageSettlement
from app.routers.deps import current_principal
from app.schemas.api import CreateTaskRequest, TaskView
from app.services import auth as auth_svc
from app.services import experience_code as code_svc
from app.services import tasks as task_svc
from app.services.wallet import InsufficientBalanceError

router = APIRouter(prefix="/api/tasks", tags=["tasks"])


def _to_view(db: Session, task: Task) -> TaskView:
    findings = task_svc.load_findings(db, task)
    return TaskView(
        id=task.id,
        name=task.name,
        engine_id=task.engine_id,
        status=task.status,
        source=task.source,
        progress=task.progress,
        config=task.config,
        projected_tokens=task.projected_tokens,
        consumed_tokens=task.consumed_tokens,
        created_at=task.created_at,
        completed_at=task.completed_at,
        error=task.error,
        findings=findings,
        summary_counts=task_svc._summary_counts(findings),
        native_result=task.native_result,
    )


@router.post("", response_model=TaskView)
def create_task(
    req: CreateTaskRequest,
    acc: Account = Depends(current_principal),
    db: Session = Depends(get_db),
) -> TaskView:
    """创建任务：命中预计算即时拼装秒出；trial 主体先过体验码范围门。"""
    patient_id = req.config.get("patient_id", "")
    # trial：范围校验门（引擎/病案白名单）+ 状态刷新
    if acc.experience_code_id:
        ec: ExperienceCode | None = db.get(ExperienceCode, acc.experience_code_id)
        if ec is None:
            raise HTTPException(status_code=403, detail="体验码不存在")
        code_svc.refresh_status(db, ec)
        if ec.status in {"expired", "used_up", "converted"}:
            raise HTTPException(status_code=403, detail={"reason": f"体验码{ec.status}", "status": ec.status})
        try:
            code_svc.check_scope(ec, engine_id=req.engine_id, patient_id=patient_id)
        except code_svc.CodeError as exc:
            raise HTTPException(status_code=403, detail={"reason": exc.reason, "status": exc.status}) from exc

    try:
        task = task_svc.create_task(db, acc, engine_id=req.engine_id, config=req.config, name=req.name)
    except EngineNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except InsufficientBalanceError as exc:
        raise HTTPException(status_code=402, detail=str(exc)) from exc

    # 额度耗尽 → 体验码转 used_up
    if acc.experience_code_id:
        ec = db.get(ExperienceCode, acc.experience_code_id)
        if ec is not None:
            code_svc.mark_used_up_if_empty(db, ec)
            db.commit()

    db.refresh(task)
    return _to_view(db, task)


@router.get("", response_model=list[TaskView])
def list_tasks(acc: Account = Depends(current_principal), db: Session = Depends(get_db)) -> list[TaskView]:
    """本主体的任务列表（租户隔离：只见自己的）。"""
    rows = db.query(Task).filter(Task.account_id == acc.id).order_by(Task.created_at.desc()).all()
    return [_to_view(db, t) for t in rows]


@router.get("/{task_id}", response_model=TaskView)
def get_task(task_id: str, acc: Account = Depends(current_principal), db: Session = Depends(get_db)) -> TaskView:
    """任务详情（疑点 + 三档徽章 + 双链证据 + 跨引擎汇总）。租户隔离。"""
    task = db.get(Task, task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="任务不存在")
    try:
        auth_svc.assert_owns(acc, task.account_id, task.tenant_id)
    except auth_svc.AuthError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    return _to_view(db, task)


@router.get("/{task_id}/source")
def task_source(
    task_id: str,
    acc: Account = Depends(current_principal),
    db: Session = Depends(get_db),
) -> dict:
    """该任务病人的原文对照数据（文书分桶/费用/检验/检查）—— 供前端原文面板 + trace 跳转。

    数据源为本地 CSV（BFF_CLINICAL_DATA_DIR），不读 142、不依赖 Javert 进程。
    """
    task = db.get(Task, task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="任务不存在")
    try:
        auth_svc.assert_owns(acc, task.account_id, task.tenant_id)
    except auth_svc.AuthError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    patient_id = (task.config or {}).get("patient_id", "")
    if not patient_id:
        raise HTTPException(status_code=404, detail="任务无关联病案")
    # 延迟导入：临床层依赖 pandas，仅原文/概览路径需要
    from app.clinical.loader import ClinicalDataUnavailable
    from app.clinical.source import build_source

    try:
        return build_source(patient_id)
    except ClinicalDataUnavailable as exc:
        raise HTTPException(status_code=503, detail=f"临床原文数据不可用：{exc}") from exc


@router.get("/{task_id}/stream")
async def stream_task(task_id: str, token: str | None = None):
    """SSE 进度流：订阅 → 进度 + 最终 UnifiedFinding[]。

    EventSource 不支持自定义头，故认证令牌走查询参数 ?token=。
    """
    db = SessionLocal()
    try:
        acc = auth_svc.resolve_principal(db, token)
        task = db.get(Task, task_id)
        if task is None:
            raise HTTPException(status_code=404, detail="任务不存在")
        auth_svc.assert_owns(acc, task.account_id, task.tenant_id)
    except auth_svc.AuthError as exc:
        db.close()
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    finally:
        db.close()

    bus = task_svc.get_bus()

    async def event_gen():
        async for ev in bus.subscribe(task_id):
            yield {"event": ev.get("type", "progress"), "data": json.dumps(ev, ensure_ascii=False)}

    return EventSourceResponse(event_gen())


@router.get("/{task_id}/export")
def export_task(task_id: str, token: str | None = None):
    """导出审核报告（JSON 下载）。token 走 query（window.open 不带 Authorization 头）。"""
    db = SessionLocal()
    try:
        acc = auth_svc.resolve_principal(db, token)
        task = db.get(Task, task_id)
        if task is None:
            raise HTTPException(status_code=404, detail="任务不存在")
        auth_svc.assert_owns(acc, task.account_id, task.tenant_id)
        st = db.query(UsageSettlement).filter(UsageSettlement.task_id == task.id).first()
        report = {
            "task": {
                "id": task.id, "name": task.name, "engine_id": task.engine_id,
                "status": task.status, "config": task.config,
                "created_at": task.created_at.isoformat() if task.created_at else None,
                "completed_at": task.completed_at.isoformat() if task.completed_at else None,
            },
            "summary_counts": task_svc.summary_counts(db, task),
            "settlement": None if st is None else {
                "output_tokens": st.output_tokens,
                "base_credits": st.base_credits,
                "value_credits": st.value_credits,
                "total_credits": st.total_credits,
                "confirmed_count": st.confirmed_count,
                "review_count": st.review_count,
                "info_count": st.info_count,
            },
            "findings": [f.finding_json for f in task.findings],
            "generated_at": datetime.now(timezone.utc).isoformat(),
        }
        payload = json.dumps(report, ensure_ascii=False, indent=2, default=str)
    except auth_svc.AuthError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    finally:
        db.close()
    return Response(
        content=payload,
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="audit_{task_id}.json"'},
    )
