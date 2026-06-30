"""预计算运行时（任务 6.3-6.5，capability: precompute）。

- 运行时拼装：点菜子集 → 取预算结果 → 过滤 verdict ∈ {confirmed_issue, needs_review}（零 GPU）
- 策展验证门：扫预计算结果 → 干净命中子集进菜单 + 回标 validated
- 快照失效：规则/模型版本变 → 标记重算
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import MenuRule, PrecomputeResult
from app.schemas.common import Verdict
from app.schemas.finding import UnifiedFinding

# 运行时只暴露这两档（info 视为可选，CLEAN 早已丢弃）
SURFACE_VERDICTS = {Verdict.CONFIRMED_ISSUE.value, Verdict.NEEDS_REVIEW.value}


def has_full_precompute(db: Session, engine_id: str, patient_id: str, rules: list[str] | None) -> bool:
    """该点菜是否完全命中预计算（命中则零 GPU 直接拼装，不入 worker 队列）。"""
    version = get_settings().system_version
    if engine_id == "drg_reconfirm":
        pre = (
            db.query(PrecomputeResult)
            .filter(
                PrecomputeResult.engine_id == engine_id,
                PrecomputeResult.patient_id == patient_id,
                PrecomputeResult.stale == False,
                PrecomputeResult.system_version == version,
            )
            .first()
        )
        return pre is not None
    if engine_id == "javert":
        # javert：至少选一条规则，且每条都要有 fresh 预算
        if not rules:
            return False
        for rid in rules:
            pre = (
                db.query(PrecomputeResult)
                .filter(
                    PrecomputeResult.engine_id == engine_id,
                    PrecomputeResult.patient_id == patient_id,
                    PrecomputeResult.rule_id == rid,
                    PrecomputeResult.stale == False,
                    PrecomputeResult.system_version == version,
                )
                .first()
            )
            if pre is None:
                return False
        return True
    # 其它引擎（如 dip_grouping）：无预计算，一律实时跑（零 GPU stub / 外部分组器）
    return False


def assemble(db: Session, engine_id: str, patient_id: str, rules: list[str] | None) -> list[UnifiedFinding]:
    """拼装：取预算结果 → 过滤 surface 档 → UnifiedFinding 列表（零 GPU）。"""
    version = get_settings().system_version
    q = db.query(PrecomputeResult).filter(
        PrecomputeResult.engine_id == engine_id,
        PrecomputeResult.patient_id == patient_id,
        PrecomputeResult.stale == False,
        PrecomputeResult.system_version == version,
    )
    if engine_id == "javert" and rules is not None:
        q = q.filter(PrecomputeResult.rule_id.in_(rules))

    findings: list[UnifiedFinding] = []
    for pre in q.all():
        if not pre.finding_json:
            continue  # CLEAN / 无 diff：保留聚合计数，不出疑点
        # javert：单 dict；reconfirm：list（一次盲评可派生 0-2 条编码差异疑点）
        items = pre.finding_json if isinstance(pre.finding_json, list) else [pre.finding_json]
        for it in items:
            f = UnifiedFinding.model_validate(it)
            if f.verdict.value in SURFACE_VERDICTS:
                findings.append(f)
    return findings


def assembled_native(
    db: Session, engine_id: str, patient_id: str, rules: list[str] | None
) -> list | dict | None:
    """拼装路径的引擎原生结果（落任务级 native_result，喂前端原生面板）。

    - javert：返回各命中规则的原生 AuditResult 列表（**含 CLEAN**，与 live run() 同形，
      便于审计/未来复用；CLEAN 的展示过滤交给前端）。
    - drg_reconfirm：返回单次复核的完整原生响应（含 review / phase1_independent）。
    """
    version = get_settings().system_version
    q = db.query(PrecomputeResult).filter(
        PrecomputeResult.engine_id == engine_id,
        PrecomputeResult.patient_id == patient_id,
        PrecomputeResult.stale == False,  # noqa: E712
        PrecomputeResult.system_version == version,
    )
    if engine_id == "javert" and rules is not None:
        q = q.filter(PrecomputeResult.rule_id.in_(rules))
    rows = q.order_by(PrecomputeResult.rule_id).all()
    if engine_id == "drg_reconfirm":
        return rows[0].raw_json if rows else None
    return [r.raw_json for r in rows]


def assembled_cost(db: Session, engine_id: str, patient_id: str, rules: list[str] | None) -> int:
    """该点菜实际消费的 Σ cost_tokens（按预算记录值，含 CLEAN——你为「检查」付费）。"""
    version = get_settings().system_version
    q = db.query(PrecomputeResult).filter(
        PrecomputeResult.engine_id == engine_id,
        PrecomputeResult.patient_id == patient_id,
        PrecomputeResult.stale == False,
        PrecomputeResult.system_version == version,
    )
    if engine_id == "javert" and rules is not None:
        q = q.filter(PrecomputeResult.rule_id.in_(rules))
    return sum(pre.cost_tokens for pre in q.all())


# ---- 6.4 策展验证门 ----

def curate_menu(db: Session, engine_id: str = "javert") -> dict:
    """扫预计算结果：在 demo 病案上「干净、正确命中」的规则 → in_menu + validated；
    误判/空命中暂不上菜单。返回策展摘要。

    判定口径（半自动；最终可人工复核）：某规则只要在至少一个 demo 病案上产出
    confirmed_issue（VIOLATION）且无门控降级标记，即视为「干净命中」。
    """
    promoted: list[str] = []
    withheld: list[str] = []
    rules = db.query(MenuRule).filter(MenuRule.engine_id == engine_id).all()
    for mr in rules:
        results = (
            db.query(PrecomputeResult)
            .filter(
                PrecomputeResult.engine_id == engine_id,
                PrecomputeResult.rule_id == mr.rule_id,
            )
            .all()
        )
        clean_hit = any(
            (r.finding_json or {}).get("verdict") == Verdict.CONFIRMED_ISSUE.value
            and not (r.finding_json or {}).get("gate_tag")
            for r in results
        )
        if clean_hit:
            mr.in_menu = True
            mr.validated = True
            mr.status = "validated"  # 回标 Javert validated（平台侧镜像）
            promoted.append(mr.rule_id)
        else:
            mr.in_menu = False
            withheld.append(mr.rule_id)
    db.flush()
    return {"promoted": promoted, "withheld": withheld,
            "promoted_count": len(promoted), "withheld_count": len(withheld)}


# ---- 6.5 快照失效 ----

def invalidate_stale(db: Session) -> int:
    """规则/模型版本变 → 标记需重算。返回标记条数。"""
    version = get_settings().system_version
    rows = (
        db.query(PrecomputeResult)
        .filter(PrecomputeResult.system_version != version, PrecomputeResult.stale == False)
        .all()
    )
    for r in rows:
        r.stale = True
    db.flush()
    return len(rows)
