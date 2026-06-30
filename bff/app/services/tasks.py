"""任务编排 + SSE（任务 10.1-10.4，capability: task-orchestration）。

- Task 模型 + DB job 表：待运行→运行中→已完成/失败
- worker 池（并发上限 = GPU 容量，仅实时跑相关）
- SSE 进度流：订阅 → 进度 + 最终 UnifiedFinding[]
- 命中预计算 → 直接拼装返回（不入 worker 队列，零 GPU）
"""
from __future__ import annotations

import asyncio
import logging
import uuid
from collections.abc import AsyncIterator

import anyio
from sqlalchemy.orm import Session

from app.db import SessionLocal
from app.engines.base import EngineContext
from app.engines.registry import get_registry
from app.models import Account, Task, TaskFinding
from app.schemas.common import Verdict
from app.schemas.finding import UnifiedFinding
from app.services import precompute as precompute_svc
from app.services import settlement as settlement_svc
from app.services import wallet as wallet_svc

logger = logging.getLogger("bff.tasks")


def _enrich_javert_native(engine_id: str, patient_id: str, native):
    """javert 任务的 native_result 富集为 {results(含 hits), overview}（US-009）。

    仅对 javert + list 形态生效；临床数据不可用/任何异常 → 原样返回裸 list（向后兼容、不阻断）。
    """
    if engine_id != "javert" or not isinstance(native, list) or not patient_id:
        return native
    try:
        from app.clinical.enrich import enrich_javert_native
        return enrich_javert_native(native, patient_id)
    except Exception as exc:  # noqa: BLE001  ClinicalDataUnavailable 等 → 降级裸 list
        logger.warning("javert native 富集跳过（降级裸 list）patient=%s: %s", patient_id, exc)
        return native


# ============================ SSE 事件总线 ============================

class TaskBus:
    """每任务事件日志 + 订阅队列。late subscriber 可重放历史（含终态）。"""

    def __init__(self) -> None:
        self._logs: dict[str, list[dict]] = {}
        self._subs: dict[str, set[asyncio.Queue]] = {}

    def publish(self, task_id: str, event: dict) -> None:
        self._logs.setdefault(task_id, []).append(event)
        for q in self._subs.get(task_id, set()):
            q.put_nowait(event)

    async def subscribe(self, task_id: str) -> AsyncIterator[dict]:
        q: asyncio.Queue = asyncio.Queue()
        # 先重放历史事件
        for ev in list(self._logs.get(task_id, [])):
            q.put_nowait(ev)
        self._subs.setdefault(task_id, set()).add(q)
        try:
            while True:
                ev = await q.get()
                yield ev
                if ev.get("type") in {"done", "failed"}:
                    break
        finally:
            self._subs.get(task_id, set()).discard(q)


_bus: TaskBus | None = None


def get_bus() -> TaskBus:
    global _bus
    if _bus is None:
        _bus = TaskBus()
    return _bus


def _summary_counts(findings: list[UnifiedFinding]) -> dict:
    """跨引擎三档汇总（任务 12.4）。"""
    counts = {v.value: 0 for v in Verdict}
    for f in findings:
        counts[f.verdict.value] = counts.get(f.verdict.value, 0) + 1
    return counts


def _terminal_event(findings: list[UnifiedFinding]) -> dict:
    return {
        "type": "done",
        "progress": 100,
        "findings": [f.model_dump(mode="json") for f in findings],
        "summary_counts": _summary_counts(findings),
    }


# ============================ 任务创建 ============================

def create_task(
    db: Session,
    account: Account,
    *,
    engine_id: str,
    config: dict,
    name: str = "",
) -> Task:
    """创建并（命中预计算时）即时拼装完成。余额不足在执行前拦截、不部分扣。"""
    registry = get_registry()
    adapter = registry.resolve(engine_id)  # 未知 id → EngineNotFoundError
    adapter.build_request(config)          # 配置校验，非法抛 ValueError

    patient_id = config.get("patient_id", "")
    rules = config.get("rules")

    # 花名册门（US-003）：只放行可跑花名册内患者；trial 白名单门已在路由层先过。
    # 花名册外 / 引擎取不到临床数据的 patient_id → ValueError（路由转 400）。
    if patient_id:
        from app.services.roster import get_roster_provider

        if patient_id not in get_roster_provider().snapshot(db).patients:
            raise ValueError(f"患者 {patient_id} 不在可跑花名册（引擎无文书/费用数据）")

    ctx = EngineContext(db, account_id=account.id)

    projected = adapter.count_units(config, ctx)

    # 演示免单（US-004）开关：开启时跳过余额预检（结算也计 0）。
    from app.config import get_settings
    free = get_settings().demo_free_live

    # 余额预检（执行前拦截）—— 按分层算力费估；价值费由结算时原子扣减兜底
    if not free:
        est = settlement_svc.estimate_base_tokens(projected, engine_id, db, config.get("module_id"))
        if wallet_svc.get_balance(db, account.wallet_id) < est:
            from app.services.wallet import InsufficientBalanceError
            raise InsufficientBalanceError(f"余额不足：预估需 {est}")

    precomputed = precompute_svc.has_full_precompute(db, engine_id, patient_id, rules)
    task = Task(
        id="task_" + uuid.uuid4().hex[:16],
        account_id=account.id,
        tenant_id=account.tenant_id,
        name=name or f"{engine_id} · {patient_id}",
        engine_id=engine_id,
        config=config,
        status="pending",
        source="assembled" if precomputed else "live",
        projected_tokens=projected,
    )
    db.add(task)
    db.flush()

    if precomputed:
        _complete_assembled(db, task, adapter, ctx, engine_id, patient_id, rules, free=free)
    else:
        # 实时跑：入 worker 队列（异步执行）
        get_pool().enqueue(task.id)

    db.commit()
    return task


def _complete_assembled(db, task, adapter, ctx, engine_id, patient_id, rules, *, free: bool = False) -> None:
    """命中预计算：拼装 + 过滤 + 分层结算（算力+价值，原子扣减）+ 持久化 + 广播终态（零 GPU）。"""
    findings = precompute_svc.assemble(db, engine_id, patient_id, rules)
    output_tokens = precompute_svc.assembled_cost(db, engine_id, patient_id, rules)
    # 引擎原生结果落任务级 native_result（D1）：前端原生面板的数据源
    # javert：富集为 {results(含命中项目 hits), overview}（US-009）；其他引擎/无临床数据 → 原样
    native = precompute_svc.assembled_native(db, engine_id, patient_id, rules)
    task.native_result = _enrich_javert_native(engine_id, patient_id, native)

    # 分层结算：deduct 原子扣减 + 落 app_usage_settlement + 设 task.consumed_tokens
    settlement_svc.settle_task(db, task=task, findings=findings, output_tokens=output_tokens, free=free)

    _persist_findings(db, task, findings)
    task.status = "completed"
    task.progress = 100
    from app.models import _now
    task.started_at = task.completed_at = _now()
    db.flush()

    get_bus().publish(task.id, _terminal_event(findings))


def _persist_findings(db: Session, task: Task, findings: list[UnifiedFinding]) -> None:
    for f in findings:
        db.add(TaskFinding(
            id="tf_" + uuid.uuid4().hex[:16],
            task_id=task.id,
            finding_json=f.model_dump(mode="json"),
            verdict=f.verdict.value,
            engine_id=f.engine,
            cost_tokens=f.cost_tokens,
        ))


def _wallet_of(db: Session, account_id: str) -> str:
    acc = db.get(Account, account_id)
    return acc.wallet_id


def load_findings(db: Session, task: Task) -> list[UnifiedFinding]:
    return [UnifiedFinding.model_validate(tf.finding_json) for tf in task.findings]


def summary_counts(db: Session, task: Task) -> dict:
    return _summary_counts(load_findings(db, task))


# ============================ worker 池（实时跑） ============================

class WorkerPool:
    """asyncio worker 池，并发上限 = settings.worker_concurrency。"""

    def __init__(self, concurrency: int) -> None:
        self.concurrency = concurrency
        self._queue: asyncio.Queue[str] = asyncio.Queue()
        self._workers: list[asyncio.Task] = []
        self._started = False

    def enqueue(self, task_id: str) -> None:
        self._queue.put_nowait(task_id)

    async def start(self) -> None:
        if self._started:
            return
        self._started = True
        self._workers = [asyncio.create_task(self._worker(i)) for i in range(self.concurrency)]

    async def stop(self) -> None:
        for w in self._workers:
            w.cancel()
        self._workers.clear()
        self._started = False

    async def _worker(self, _idx: int) -> None:
        while True:
            task_id = await self._queue.get()
            try:
                await anyio.to_thread.run_sync(_run_live_blocking, task_id)
            except Exception as exc:  # noqa: BLE001  worker 不应崩溃
                get_bus().publish(task_id, {"type": "failed", "error": str(exc)})
            finally:
                self._queue.task_done()


_pool: WorkerPool | None = None


def get_pool() -> WorkerPool:
    global _pool
    if _pool is None:
        from app.config import get_settings
        _pool = WorkerPool(get_settings().worker_concurrency)
    return _pool


def _run_live_blocking(task_id: str) -> None:
    """实时跑（同步，在线程池执行）：调引擎 → normalize → 扣减 → 落库 → 广播。"""
    bus = get_bus()
    db = SessionLocal()
    try:
        task = db.get(Task, task_id)
        if task is None:
            return
        task.status = "running"
        from app.models import _now
        task.started_at = _now()
        db.commit()
        bus.publish(task_id, {"type": "progress", "progress": 5, "message": "开始实时审核"})

        # 引擎在线硬门（US-005）：离线即明确失败，绝不返回 mock/stub 结果
        from app.services import engine_health
        if not engine_health.is_online(task.engine_id):
            raise RuntimeError(f"{task.engine_id} 引擎离线，请确认其服务可达后重试（不返回模拟结果）")

        adapter = get_registry().resolve(task.engine_id)
        request = adapter.build_request(task.config)
        patient_id = task.config.get("patient_id", "")

        progress_log: list[tuple[int, str]] = []
        raw = adapter.run(patient_id, request, on_progress=lambda p, m: progress_log.append((p, m)))

        ctx = EngineContext(db, account_id=task.account_id)
        findings = adapter.normalize(raw, ctx)
        # 引擎原生结果整段落 native_result（D1）：与拼装路径同形，喂前端原生面板
        # javert：富集为 {results(含命中项目 hits), overview}（US-009）；其他引擎/无临床数据 → 原样
        task.native_result = _enrich_javert_native(task.engine_id, patient_id, raw)
        # 分层结算：output_tokens 暂用预估（真实 token 待 US-013 接真引擎补）。演示免单见 US-004。
        from app.config import get_settings
        settlement_svc.settle_task(
            db, task=task, findings=findings, output_tokens=task.projected_tokens,
            free=get_settings().demo_free_live,
        )
        _persist_findings(db, task, findings)
        task.status = "completed"
        task.progress = 100
        task.completed_at = _now()
        db.commit()

        for p, m in progress_log:
            bus.publish(task_id, {"type": "progress", "progress": p, "message": m})
        bus.publish(task_id, _terminal_event(findings))
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        t = db.get(Task, task_id)
        if t is not None:
            t.status = "failed"
            t.error = str(exc)
            db.commit()
        bus.publish(task_id, {"type": "failed", "error": str(exc)})
    finally:
        db.close()
