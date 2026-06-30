"""引擎病案下拉源：全量花名册 ∪ 当前租户上传病案。

两个引擎适配器共用。来源 =
  1) 全量花名册（PatientRosterProvider 读本地 CSV，US-001/002；缺文件回退 DemoPatient 种子）
  2) 当前租户上传病案（ingestion，US-011）

租户由 ctx.account_id 反查；受体验码 patient_whitelist 约束。
"""
from __future__ import annotations

from app.engines.base import EngineContext
from app.models import Account
from app.schemas.form import FormOption


def tenant_of(ctx: EngineContext) -> str | None:
    """从上下文 account_id 反查租户。"""
    if not ctx.account_id:
        return None
    acc = ctx.db.get(Account, ctx.account_id)
    return acc.tenant_id if acc else None


def _has_main_diag(cf: dict | None) -> bool:
    """是否有可作 reconfirm recommendations 的首页 GT（至少有主诊断编码）。"""
    md = (cf or {}).get("main_diagnosis") or {}
    return bool((md.get("code") or "").strip())


def patient_options(ctx: EngineContext, *, require_gt: bool = False) -> list[FormOption]:
    """全量花名册 ∪ 本租户上传病案 → FormOption 列表（去重，白名单/GT 约束）。

    require_gt=True 时只保留有主诊断 GT 的病案（reconfirm 复核需首页码作 recommendations）。
    """
    opts: list[FormOption] = []
    seen: set[str] = set()

    # 1) 全量花名册（本地 CSV，US-001/002；缺文件回退 demo 种子）。白名单约束在 Provider 内处理。
    from app.services.roster import get_roster_provider
    for r in get_roster_provider().list_patients(ctx.db, whitelist=ctx.patient_whitelist):
        if require_gt and not r.has_main_diagnosis:
            continue
        label = f"{r.patient_id} {r.name}".strip() if r.name else r.patient_id
        opts.append(FormOption(value=r.patient_id, label=label or r.patient_id))
        seen.add(r.patient_id)

    # 2) 当前租户上传病案（US-011）
    tid = tenant_of(ctx)
    if tid:
        from app.services import ingestion as ing
        for p in ing.list_tenant_patients(ctx.db, tid, ctx.patient_whitelist):
            if p.patient_id in seen:
                continue
            if require_gt and not _has_main_diag(p.current_filing):
                continue
            label = f"{p.patient_id} {p.name}".strip()
            opts.append(FormOption(value=p.patient_id, label=label or p.patient_id))
            seen.add(p.patient_id)

    return opts
