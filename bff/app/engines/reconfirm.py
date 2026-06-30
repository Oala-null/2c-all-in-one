"""DRG-Reconfirm 编码复核适配器（capability: engine-adapter + unified-finding）。

review 复核模式（D3）：把病案首页 current_filing 的已填码（1 主诊断 + N 手术）作为 recommendations
喂入 reconfirm API，消费返回的 `review`（逐条 ACCEPT/REJECT + 文书证据链）产编码复核报告；
current_filing 同时作审计回显字段传入。不再做空推荐盲评 + phase1-vs-filing diff。
"""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

import httpx

from app.config import get_settings
from app.db import SessionLocal
from app.engines.base import EngineContext
from app.engines.normalizers import normalize_reconfirm
from app.models import DemoPatient, PrecomputeResult
from app.schemas.engine import EngineMeta
from app.schemas.finding import UnifiedFinding
from app.schemas.form import FormField, FormOption, FormSchema

# reconfirm 单次复核成本估算（API metadata 未暴露 token，预计算时按需校准）
RECONFIRM_DEFAULT_COST = 4000


def _code_entry(entry: dict | None) -> dict | None:
    """{code,name} → API CodeEntry（缺 code 视为无）。"""
    if not entry:
        return None
    code = (entry.get("code") or "").strip()
    if not code:
        return None
    return {"code": code, "name": entry.get("name") or code}


def filing_to_recommendations(current_filing: dict | None) -> dict:
    """病案首页 current_filing → API recommendations（1 诊断 + N 手术，纯函数便于单测）。"""
    cf = current_filing or {}
    rec: dict[str, Any] = {"main_diagnosis": _code_entry(cf.get("main_diagnosis"))}
    surgeries = [e for s in (cf.get("surgeries") or []) if (e := _code_entry(s))]
    rec["surgeries"] = surgeries
    return rec


def _filing_echo(current_filing: dict | None) -> dict:
    """病案首页 current_filing → API current_filing 审计回显字段（main_diagnosis + main_surgery）。"""
    cf = current_filing or {}
    echo: dict[str, Any] = {}
    md = _code_entry(cf.get("main_diagnosis"))
    if md:
        echo["main_diagnosis"] = md
    surgeries = cf.get("surgeries") or []
    main_surg = _code_entry(surgeries[0]) if surgeries else None
    if main_surg:
        echo["main_surgery"] = main_surg
    return echo


def _fetch_current_filing(patient_id: str) -> dict:
    """取患者病案首页（live run() 用；build_request 无 DB 上下文，故在此查）。

    优先用花名册 Provider（本地 CSV 的 shi_zd 主诊断 + shi_ss 主手术，覆盖全量患者），
    再回退 demo 种子，最后回退当前租户上传病案（US-011）。
    无主手术 → surgeries:[]（内科/保守患者，合法非缺页）。
    """
    from app.services.roster import get_roster_provider

    db = SessionLocal()
    try:
        cf = get_roster_provider().build_current_filing(db, patient_id)
        if cf is not None:
            return cf
        p = db.get(DemoPatient, patient_id)
        if p is not None:
            return p.current_filing or {}
        from app.services import ingestion as ing
        return ing.patient_filing(db, patient_id) or {}
    finally:
        db.close()


def _has_gt(patient: DemoPatient) -> bool:
    """该患者是否有可作 recommendations 的首页 GT（至少有主诊断）。"""
    cf = patient.current_filing or {}
    return bool(_code_entry(cf.get("main_diagnosis")))


class ReconfirmAdapter:
    """DRG-Reconfirm 引擎适配器（review 编码复核模式）。"""

    id = "drg_reconfirm"

    # ---- 1) meta ----
    def meta(self) -> EngineMeta:
        return EngineMeta(
            id=self.id,
            name="DRG-DIP 编码复核",
            description="把病案首页已填码喂入复核器，逐条核对主诊断/手术是否有文书支持，产 AI 编码复核报告。",
            icon="GitCompare",
            color="#06b6d4",  # 青
            features=["首页码作推荐", "逐条 ACCEPT/REJECT", "文书证据链", "AI 编码复核报告"],
        )

    # ---- 2) menu_schema：仅选有 GT 的病案 ----
    def menu_schema(self, ctx: EngineContext) -> FormSchema:
        return FormSchema(
            engine_id=self.id,
            title="DRG-DIP 编码复核：选病案即可",
            fields=[
                FormField(
                    key="patient_id",
                    type="patient_select",
                    label="选择病案（仅列有病案首页的病案）",
                    options=self._gt_patient_options(ctx),
                ),
            ],
        )

    def _gt_patient_options(self, ctx: EngineContext) -> list[FormOption]:
        """病案下拉项：只列有首页 GT（主诊断）的患者，受白名单约束。

        来源 = 全量花名册（本地 CSV/demo 回退，US-001/002）∪ 当前租户上传病案（US-011）。
        主诊断覆盖近 100%，主手术可空（内科患者）不影响复核诊断。
        """
        from app.engines.patient_source import patient_options
        return patient_options(ctx, require_gt=True)

    # ---- build_request ----
    def build_request(self, task_config: dict) -> dict:
        """校验点菜配置。recommendations / current_filing 在 run() 按患者首页码构造（需 DB）。"""
        patient_id = task_config.get("patient_id")
        if not patient_id:
            raise ValueError("缺少 patient_id")
        return {"patient_id": patient_id}

    # ---- 3) run：把首页码作 recommendations 调 POST /api/drg-reconfirm ----
    def run(
        self,
        patient_id: str,
        request: dict,
        on_progress: Callable[[int, str], None],
    ) -> Any:
        settings = get_settings()
        current_filing = _fetch_current_filing(patient_id)
        payload = {
            "patient_id": patient_id,
            "recommendations": filing_to_recommendations(current_filing),
            "current_filing": _filing_echo(current_filing),
        }
        on_progress(10, "提交编码复核请求（首页码作推荐）")
        url = f"{settings.reconfirm_url}/api/drg-reconfirm"
        with httpx.Client(timeout=settings.engine_timeout) as client:
            resp = client.post(url, json=payload)
            resp.raise_for_status()
            data = resp.json()
        on_progress(100, "编码复核完成")
        return data

    # ---- 4) normalize：读 review 产编码复核疑点（REJECT→needs_review；ACCEPT 不产） ----
    def normalize(self, raw: Any, context: EngineContext) -> list[UnifiedFinding]:
        cost = int((raw.get("_cost_tokens") if isinstance(raw, dict) else 0) or RECONFIRM_DEFAULT_COST)
        raw_ref = raw.get("metadata", {}).get("system_version", "") if isinstance(raw, dict) else ""
        return normalize_reconfirm(raw, cost_tokens=cost, raw_ref=raw_ref)

    # ---- count_units：该次复核 cost_tokens（单 unit，与产出条数无关） ----
    def count_units(self, task_config: dict, ctx: EngineContext) -> int:
        patient_id = task_config.get("patient_id", "")
        pre = (
            ctx.db.query(PrecomputeResult)
            .filter(
                PrecomputeResult.engine_id == self.id,
                PrecomputeResult.patient_id == patient_id,
            )
            .first()
        )
        return pre.cost_tokens if pre else RECONFIRM_DEFAULT_COST
