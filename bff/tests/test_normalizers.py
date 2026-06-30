"""Normalizer 单测（任务 5.4）：三档映射 + CLEAN 丢弃 + cost_tokens/raw_ref 必填。"""
from app.engines.normalizers import normalize_javert, normalize_reconfirm
from app.schemas.common import Verdict


def _audit(verdict: str) -> dict:
    return {
        "run_id": "aud_X",
        "rule_id": "R101",
        "patient_id": "J66252",
        "verdict": verdict,
        "confidence": 0.9,
        "reasoning": "理由",
        "evidence": [{"source": "fee", "locator": "明细#1", "text": "异常"}],
        "gate_tag": "",
    }


def test_violation_maps_confirmed_issue():
    f = normalize_javert(_audit("VIOLATION"), rule_name="重复收费", rule_category="M1", cost_tokens=1200, raw_ref="aud_X")
    assert f is not None
    assert f.verdict == Verdict.CONFIRMED_ISSUE
    assert f.rule.id == "R101"
    assert f.reasoning == "理由"
    assert len(f.evidence) == 1


def test_inconclusive_maps_needs_review():
    f = normalize_javert(_audit("INCONCLUSIVE"), cost_tokens=800, raw_ref="aud_X")
    assert f is not None
    assert f.verdict == Verdict.NEEDS_REVIEW


def test_clean_is_dropped():
    assert normalize_javert(_audit("CLEAN"), cost_tokens=500, raw_ref="aud_X") is None


def test_cost_tokens_and_raw_ref_required():
    f = normalize_javert(_audit("VIOLATION"), cost_tokens=1200, raw_ref="aud_X")
    assert f.cost_tokens == 1200
    assert f.raw_ref == "aud_X"


def _review_resp(patient_id: str, *, dx_decision: str, surg_decision: str) -> dict:
    """构造一条 review 复核响应（诊断 + 1 手术）。"""
    def _slot(code: str, name: str, decision: str) -> dict:
        return {
            "code": code, "name": name, "decision": decision,
            "external_input": {"code": code, "name": name},
            "note_based_reasoning": f"{name}的文书依据说明（>=10字）",
            "evidence_chain": [{"source": "文书", "text": f"{name}证据", "weight": 0.9}],
            "decision_reason": "llm_reject" if decision == "REJECT" else "identical",
        }
    return {
        "patient_id": patient_id,
        "status": "completed",
        "review": {
            "main_diagnosis": _slot("C73.x00", "甲状腺恶性肿瘤", dx_decision),
            "surgeries": [_slot("06.2", "甲状腺部分切除术", surg_decision)],
        },
    }


def test_reconfirm_reject_needs_review():
    """REJECT slot → needs_review 高亮疑点，携带 note_based_reasoning。"""
    resp = _review_resp("J18906", dx_decision="ACCEPT", surg_decision="REJECT")
    findings = normalize_reconfirm(resp, cost_tokens=4000, raw_ref="rc")
    assert len(findings) == 1
    assert findings[0].verdict == Verdict.NEEDS_REVIEW
    assert findings[0].rule.category == "编码复核报告"
    assert "06.2" in findings[0].summary
    assert findings[0].reasoning  # note_based_reasoning 透传


def test_reconfirm_all_accept_no_finding():
    """全 ACCEPT（首页与文书一致）→ 不产疑点，报告由 native_result 渲染。"""
    resp = _review_resp("J66252", dx_decision="ACCEPT", surg_decision="ACCEPT")
    findings = normalize_reconfirm(resp, cost_tokens=4000, raw_ref="rc")
    assert findings == []


def test_reconfirm_cost_only_on_first_slot():
    """算力费由 native cost 单次驱动：诊断 finding 带 cost，手术 finding 不重复计。"""
    resp = _review_resp("J18906", dx_decision="REJECT", surg_decision="REJECT")
    findings = normalize_reconfirm(resp, cost_tokens=4000, raw_ref="rc")
    assert len(findings) == 2
    by_slot = {f.summary.split()[0]: f for f in findings}
    assert by_slot["主诊断"].cost_tokens == 4000
    assert by_slot["手术"].cost_tokens == 0
