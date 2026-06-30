"""预计算入库（任务 6.1 / 6.2）：存 引擎原始结果 + cost_tokens + UnifiedFinding 快照。"""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.engines.normalizers import normalize_javert, normalize_reconfirm
from app.models import DemoPatient, MenuRule, PrecomputeResult


def upsert_javert(db: Session, audit: dict, rule: MenuRule, system_version: str) -> PrecomputeResult:
    """单条 Javert AuditResult → 预计算库（含 UnifiedFinding；CLEAN 的 finding 为 None）。"""
    finding = normalize_javert(
        audit,
        rule_name=rule.name,
        rule_category=f"{rule.group} {rule.group_name}".strip(),
        cost_tokens=int(audit.get("cost_tokens", rule.cost_tokens) or 0),
        raw_ref=audit.get("run_id", ""),
    )
    pid = audit["patient_id"]
    rid = audit["rule_id"]
    pre = PrecomputeResult(
        id=f"pc_javert_{pid}_{rid}",
        engine_id="javert",
        patient_id=pid,
        rule_id=rid,
        verdict_raw=audit.get("verdict", ""),
        cost_tokens=int(audit.get("cost_tokens", rule.cost_tokens) or 0),
        raw_json=audit,
        finding_json=finding.model_dump(mode="json") if finding else None,
        system_version=system_version,
        stale=False,
    )
    db.merge(pre)
    db.flush()
    return pre


def upsert_reconfirm(db: Session, response: dict, patient: DemoPatient, system_version: str) -> PrecomputeResult:
    """单次 reconfirm 复核 → 预计算库（finding_json 为 0-N 条 REJECT 疑点的 list；raw_json 含完整 review）。"""
    cost = int(response.get("_cost_tokens", 4000) or 4000)
    findings = normalize_reconfirm(
        response,
        cost_tokens=cost,
        raw_ref=response.get("metadata", {}).get("system_version", ""),
    )
    pid = patient.patient_id
    pre = PrecomputeResult(
        id=f"pc_reconfirm_{pid}",
        engine_id="drg_reconfirm",
        patient_id=pid,
        rule_id=None,
        verdict_raw="review",
        cost_tokens=cost,
        raw_json=response,
        finding_json=[f.model_dump(mode="json") for f in findings],  # 可能为空 list（无差异）
        system_version=system_version,
        stale=False,
    )
    db.merge(pre)
    db.flush()
    return pre
