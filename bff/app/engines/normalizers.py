"""Normalizer（任务 5.2 / 5.3，capability: unified-finding）。

把各引擎冗长输出归一成 UnifiedFinding。纯函数，便于单测 + golden。
"""
from __future__ import annotations

import hashlib

from app.schemas.common import Evidence, RuleRef, Verdict
from app.schemas.finding import UnifiedFinding


def _fid(*parts: str) -> str:
    """稳定 finding_id（同输入同 id，利于 golden 复现）。"""
    raw = "|".join(parts)
    return "f_" + hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


# ============================ Javert ============================

# Javert verdict → 统一三档（D6）；CLEAN 丢弃（保留聚合计数由上层做）
_JAVERT_VERDICT_MAP = {
    "VIOLATION": Verdict.CONFIRMED_ISSUE,
    "INCONCLUSIVE": Verdict.NEEDS_REVIEW,
    # CLEAN → 丢弃，不产 finding
}


def normalize_javert(
    audit_result: dict,
    *,
    rule_name: str = "",
    rule_category: str = "",
    cost_tokens: int = 0,
    raw_ref: str = "",
) -> UnifiedFinding | None:
    """单条 AuditResult → UnifiedFinding；CLEAN 返回 None（丢弃）。

    audit_result 形如（对标 Javert AuditResult）：
      {run_id, rule_id, patient_id, verdict, confidence, reasoning,
       evidence:[{source,locator,text,anchor}], gate_tag, ...}
    """
    verdict_raw = (audit_result.get("verdict") or "").upper()
    mapped = _JAVERT_VERDICT_MAP.get(verdict_raw)
    if mapped is None:
        return None  # CLEAN 或未知 → 丢弃

    rule_id = audit_result.get("rule_id", "")
    patient_id = audit_result.get("patient_id", "")
    evidence = [
        Evidence(
            source=e.get("source", ""),
            locator=e.get("locator", "") or "",
            text=e.get("text", ""),
            anchor=e.get("anchor"),
        )
        for e in (audit_result.get("evidence") or [])
    ]
    gate_tag = audit_result.get("gate_tag") or None

    return UnifiedFinding(
        engine="javert",
        finding_id=_fid("javert", patient_id, rule_id),
        patient_id=patient_id,
        verdict=mapped,
        confidence=float(audit_result.get("confidence", 0.0) or 0.0),
        rule=RuleRef(id=rule_id, name=rule_name, category=rule_category),
        summary=(rule_name or rule_id) + (
            "：发现违规" if mapped == Verdict.CONFIRMED_ISSUE else "：需人工复核"
        ),
        reasoning=audit_result.get("reasoning", "") or "",
        evidence=evidence,
        gate_tag=gate_tag,
        cost_tokens=cost_tokens,
        raw_ref=raw_ref or audit_result.get("run_id", "") or _fid("javertraw", patient_id, rule_id),
    )


# ============================ Reconfirm（review 编码复核报告） ============================

def _slot_to_finding(
    patient_id: str,
    slot: dict,
    *,
    slot_label: str,
    cost_tokens: int,
    raw_ref: str,
) -> UnifiedFinding | None:
    """单个 review slot（诊断/手术）→ UnifiedFinding。

    ACCEPT（AI 复核背书，有文书支持）→ 不产疑点（与 javert CLEAN 同理，避免"多展示多错"）；
    REJECT（与文书冲突）→ needs_review，作需关注项高亮。完整逐条报告由前端读 native_result.review 渲染。
    """
    decision = (slot.get("decision") or "").upper()
    if decision != "REJECT":
        return None  # ACCEPT / 未知 → 不产疑点（计价由 native cost 驱动，价值费档为 0）

    code = slot.get("code", "") or ""
    name = slot.get("name", "") or ""
    reasoning = slot.get("note_based_reasoning", "") or ""
    evidence = [
        Evidence(
            source=e.get("source", "") or "",
            locator="",
            text=e.get("text", "") or "",
        )
        for e in (slot.get("evidence_chain") or [])
    ]
    return UnifiedFinding(
        engine="drg_reconfirm",
        finding_id=_fid("reconfirm", patient_id, slot_label, code),
        patient_id=patient_id,
        verdict=Verdict.NEEDS_REVIEW,
        confidence=0.7,
        rule=RuleRef(id="review.reject", name="AI 编码复核：REJECT", category="编码复核报告"),
        summary=f"{slot_label} {code} {name}：AI 复核与文书冲突，建议核查",
        reasoning=reasoning,
        evidence=evidence,
        cost_tokens=cost_tokens,
        raw_ref=raw_ref or _fid("reconfirmraw", patient_id),
    )


def normalize_reconfirm(
    response: dict,
    *,
    cost_tokens: int = 0,
    raw_ref: str = "",
) -> list[UnifiedFinding]:
    """reconfirm 复核响应 → UnifiedFinding（降级为计价/汇总索引）。

    读 API 返回的 `review`（逐条 ACCEPT/REJECT）：REJECT 产 needs_review 疑点（高亮需关注），
    ACCEPT 不产疑点。逐条编码复核报告（含 note_based_reasoning + evidence_chain）由前端读
    native_result.review 渲染，不再做 phase1-vs-filing 盲评 diff（D3）。
    """
    patient_id = response.get("patient_id", "")
    review = response.get("review") or {}
    findings: list[UnifiedFinding] = []

    md_slot = review.get("main_diagnosis")
    if isinstance(md_slot, dict):
        f = _slot_to_finding(patient_id, md_slot, slot_label="主诊断", cost_tokens=cost_tokens, raw_ref=raw_ref)
        if f is not None:
            findings.append(f)

    for slot in (review.get("surgeries") or []):
        if not isinstance(slot, dict):
            continue
        # 算力费由 native cost 单次驱动，逐条手术 finding 不重复计 cost_tokens
        f = _slot_to_finding(patient_id, slot, slot_label="手术", cost_tokens=0, raw_ref=raw_ref)
        if f is not None:
            findings.append(f)

    return findings


# ============================ DIP/DRG 分组 + 盈亏 ============================

def normalize_grouping(
    raw: dict,
    *,
    cost_tokens: int = 0,
    overrun_ratio: float = 0.10,
) -> list[UnifiedFinding]:
    """分组结果 → info(病种/预测支付/盈亏) +（超支时）confirmed_issue。

    raw（见 GroupingAdapter.run）：
      {patient_id, dip_code, dip_name, point, point_value,
       predicted_payment, actual_fee, profit_loss, is_stub, ...}
    所有金额均为「测算」，is_stub=True 时尤其需在 C 端标注，不冒充真值。
    """
    patient_id = raw.get("patient_id", "")
    dip_code = raw.get("dip_code", "") or ""
    dip_name = raw.get("dip_name", "") or "未知病种"
    point = float(raw.get("point", 0) or 0)
    point_value = float(raw.get("point_value", 0) or 0)
    predicted = float(raw.get("predicted_payment", 0) or 0)
    actual = float(raw.get("actual_fee", 0) or 0)
    profit_loss = float(raw.get("profit_loss", predicted - actual))
    is_stub = bool(raw.get("is_stub", False))
    tag = "（测算·待对接正式分组器）" if is_stub else "（测算）"
    raw_ref = raw.get("dip_code", "") or _fid("groupingraw", patient_id)

    pl_word = "结余" if profit_loss >= 0 else "超支"
    base_evidence = [
        Evidence(source="grouping", locator="dip",
                 text=f"预测入组 {dip_code} {dip_name}，分值 {point:g} × 点值 ¥{point_value:g}"),
        Evidence(source="grouping", locator="payment",
                 text=f"医保预测支付 ¥{predicted:,.0f}；本单实际费用 ¥{actual:,.0f}；"
                      f"{pl_word} ¥{abs(profit_loss):,.0f}"),
    ]

    findings: list[UnifiedFinding] = [
        UnifiedFinding(
            engine="dip_grouping",
            finding_id=_fid("grouping", patient_id, dip_code),
            patient_id=patient_id,
            verdict=Verdict.INFO,
            confidence=0.5 if is_stub else 0.85,
            rule=RuleRef(id="dip.group", name="病种分组测算", category="分组盈亏"),
            summary=f"本单预测入组 {dip_name}（{point:g}分），医保预测支付约 ¥{predicted:,.0f}，"
                    f"预计{pl_word} ¥{abs(profit_loss):,.0f}{tag}",
            reasoning=(
                f"按「病种分值 × 地区点值」测算：{point:g} × ¥{point_value:g} = ¥{predicted:,.0f}。"
                f"与本单实际费用 ¥{actual:,.0f} 相比{pl_word} ¥{abs(profit_loss):,.0f}。"
                + ("当前为内置 stub 测算，对接同事的正式分组器后将替换为真实分值/点值。"
                   if is_stub else "")
            ),
            evidence=base_evidence,
            gate_tag="stub_estimate" if is_stub else None,
            cost_tokens=cost_tokens,
            raw_ref=raw_ref,
        )
    ]

    # 超支预警：实际费用超过预测支付 overrun_ratio → 确认疑点
    if predicted > 0 and actual > predicted * (1 + overrun_ratio):
        overrun = actual - predicted
        findings.append(
            UnifiedFinding(
                engine="dip_grouping",
                finding_id=_fid("grouping", patient_id, dip_code, "overrun"),
                patient_id=patient_id,
                verdict=Verdict.CONFIRMED_ISSUE,
                confidence=0.5 if is_stub else 0.8,
                rule=RuleRef(id="dip.overrun", name="费用超支预警", category="分组盈亏"),
                summary=f"费用超支预警：实际 ¥{actual:,.0f} 超出医保预测支付 ¥{predicted:,.0f} 约 "
                        f"¥{overrun:,.0f}（{overrun / predicted * 100:.0f}%）{tag}",
                reasoning=(
                    f"本单进 {dip_name}，医保按 {point:g} 分 × ¥{point_value:g} 预测支付 ¥{predicted:,.0f}，"
                    f"而实际费用 ¥{actual:,.0f}，超支 ¥{overrun:,.0f}。建议核查高值耗材/超量用药等费用构成，"
                    f"或确认编码是否应入更高分值病种。"
                ),
                evidence=base_evidence,
                gate_tag="stub_estimate" if is_stub else None,
                cost_tokens=0,  # 与 info 同源，避免重复计费
                raw_ref=raw_ref,
            )
        )

    return findings

