"""Mock 数据合成器：在无 GPU / 外部引擎不可达时，合成「与真实引擎同形」的结果。

让平台运行时拼装 + 计量 + 端到端链路在无 GPU 环境也能跑通、可测；
真实预计算（--real）则调用 Javert / reconfirm 实跑。
"""
from __future__ import annotations

import json
from pathlib import Path

FIXTURES = Path(__file__).parent / "fixtures"


def load_demo_patients() -> list[dict]:
    return json.loads((FIXTURES / "demo_patients.json").read_text(encoding="utf-8"))


def load_javert_rules() -> list[dict]:
    return json.loads((FIXTURES / "javert_rules.json").read_text(encoding="utf-8"))


def synth_javert_result(patient_id: str, rule: dict) -> dict:
    """合成一条「与 Javert AuditResult 同形」的结果。

    verdict 由 fixtures 矩阵决定：demo_hits→VIOLATION，demo_inconclusive→INCONCLUSIVE，否则 CLEAN。
    """
    rid = rule["rule_id"]
    if patient_id in rule.get("demo_hits", []):
        verdict = "VIOLATION"
        confidence = 0.91
        reasoning = f"{rule['name']}：在病案 {patient_id} 中检出明确违规证据。"
        evidence = [
            {"source": "fee", "locator": "费用明细#12", "text": f"{rule['name']} 相关收费项异常",
             "anchor": {"tab": "fees", "row": 12}},
            {"source": "note", "locator": "病程记录", "text": "文书记载与收费不符"},
        ]
    elif patient_id in rule.get("demo_inconclusive", []):
        verdict = "INCONCLUSIVE"
        confidence = 0.52
        reasoning = f"{rule['name']}：证据不足，需人工复核。"
        evidence = [{"source": "fee", "locator": "费用明细", "text": "存在疑似但证据不充分"}]
    else:
        verdict = "CLEAN"
        confidence = 0.88
        reasoning = f"{rule['name']}：未见违规。"
        evidence = []

    return {
        "run_id": f"aud_{patient_id}_{rid}",
        "rule_id": rid,
        "patient_id": patient_id,
        "verdict": verdict,
        "confidence": confidence,
        "reasoning": reasoning,
        "evidence": evidence,
        "tool_calls": [],
        "duration_ms": 42000,
        "model": "Qwen/Qwen3.5-35B-A3B-GPTQ-Int4",
        "started_at": "2026-06-08T00:00:00",
        "gate_tag": "",
        # 计量：真实环境从 runner LLM usage 累加 completion_tokens；mock 用规则估算
        "cost_tokens": int(rule.get("cost_tokens", 1000)),
    }


def synth_reconfirm_response(patient: dict) -> dict:
    """合成一条「与 reconfirm /api/drg-reconfirm 响应同形」的复核结果。

    review 复核模式：首页码作 recommendations，返回逐条 ACCEPT/REJECT 的 `review`（取自
    fixtures 的 mock_review 快照）；phase1_independent 仍随响应输出供参考。
    """
    return {
        "patient_id": patient["patient_id"],
        "status": "completed",
        "review": patient.get("mock_review", {"main_diagnosis": None, "surgeries": []}),
        "phase1_independent": patient["mock_phase1"],
        "warnings": [],
        "metadata": {
            "system_version": "reconfirm-mock",
            "elapsed_ms": 31000,
            "generated_at": "2026-06-08T00:00:00",
            "cache_hit_l1": False,
            "cache_hit_l2": False,
        },
        # reconfirm API metadata 不暴露 token；预计算按盲评估算成本打标
        "_cost_tokens": 4000,
    }
