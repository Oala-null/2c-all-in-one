"""患者花名册路由（US-002，capability: patient-roster）。

`GET /api/patients`：复用引擎本地 CSV 暴露「可跑患者全集」+ 徽章标记，供前端列表点选。
- 数据源：`PatientRosterProvider`（CSV，缺文件回退 demo 种子）
- is_demo：在 `app_demo_patient` 中（有姓名/可秒出锚点）
- has_precompute：按引擎 join `app_precompute_result`（命中=秒出）
- runnable_engines：数据层面可跑（javert 需文书+费用；drg_reconfirm 还需主诊断）。US-005 再 AND 引擎在线状态。
- trial 体验码账户按 `patient_whitelist` 过滤（沿用范围门语义）。
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.db import get_db
from app.engines.registry import get_registry
from app.models import Account, DemoPatient, ExperienceCode, PrecomputeResult
from app.routers.deps import current_principal
from app.schemas.api import PatientView
from app.services.roster import PatientRow, get_roster_provider

router = APIRouter(prefix="/api/patients", tags=["patients"])

# 数据层面可跑判定：引擎 -> 该患者需满足的能力
_RUNNABLE_RULES = {
    "javert": lambda r: r.has_fee,                              # 需文书+费用（master 恒满足）
    "drg_reconfirm": lambda r: r.has_main_diagnosis,           # 还需主诊断拼 current_filing
}


def _whitelist_for(acc: Account, db: Session) -> list[str] | None:
    """trial 主体受体验码病案白名单约束；正式账户不限。"""
    if acc.experience_code_id:
        ec: ExperienceCode | None = db.get(ExperienceCode, acc.experience_code_id)
        if ec is not None:
            return ec.patient_whitelist
    return None


def _runnable_engines(row: PatientRow, engine_ids: list[str]) -> list[str]:
    """仅返回已建模数据可跑判定的引擎（javert / drg_reconfirm）；未建模引擎（如 stub dip_grouping）不臆断可跑。"""
    out = []
    for eid in engine_ids:
        rule = _RUNNABLE_RULES.get(eid)
        if rule is not None and rule(row):
            out.append(eid)
    return out


@router.get("", response_model=list[PatientView])
def list_patients(
    acc: Account = Depends(current_principal),
    db: Session = Depends(get_db),
    limit: int = Query(default=0, ge=0, description="0=全部；>0 分页大小"),
    offset: int = Query(default=0, ge=0),
) -> list[PatientView]:
    """全量可跑患者（≈3061，trial 受白名单约束）。"""
    rows = get_roster_provider().list_patients(db, whitelist=_whitelist_for(acc, db))
    if limit > 0:
        rows = rows[offset : offset + limit]

    engine_ids = [a.id for a in get_registry().all()]
    demo_ids = {pid for (pid,) in db.query(DemoPatient.patient_id).all()}
    # 预计算命中集 {(engine_id, patient_id)}
    pre = {
        (e, p)
        for (e, p) in db.query(PrecomputeResult.engine_id, PrecomputeResult.patient_id).distinct().all()
    }

    out: list[PatientView] = []
    for r in rows:
        out.append(
            PatientView(
                patient_id=r.patient_id,
                name=r.name,
                dept=r.dept,
                is_demo=r.patient_id in demo_ids,
                has_fee=r.has_fee,
                has_main_diagnosis=r.has_main_diagnosis,
                has_main_surgery=r.has_main_surgery,
                has_precompute={e: (e, r.patient_id) in pre for e in engine_ids},
                runnable_engines=_runnable_engines(r, engine_ids),
            )
        )
    return out
