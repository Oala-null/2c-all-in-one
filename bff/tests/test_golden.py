"""Golden 测试（任务 12.2，对标 reconfirm tests/golden/ 做法）。

Javert 点菜 + reconfirm 编码复核各一条，验 UnifiedFinding 输出稳定。
golden/*.json 为冻结的已知良好输出；normalize 结果须逐字段一致。
"""
import json
from pathlib import Path

from app.engines.normalizers import normalize_javert, normalize_reconfirm
from precompute.mock_data import (
    load_demo_patients,
    load_javert_rules,
    synth_javert_result,
    synth_reconfirm_response,
)

GOLDEN = Path(__file__).parent / "golden"


def test_javert_point_menu_golden():
    rule = {r["rule_id"]: r for r in load_javert_rules()}["R101"]
    audit = synth_javert_result("J66252", rule)
    finding = normalize_javert(
        audit, rule_name=rule["name"], rule_category=f"{rule['group']} {rule['group_name']}",
        cost_tokens=audit["cost_tokens"], raw_ref=audit["run_id"],
    )
    expected = json.loads((GOLDEN / "javert_R101_J66252.json").read_text(encoding="utf-8"))
    assert finding.model_dump(mode="json") == expected


def test_reconfirm_review_golden():
    # J18906：首页手术 38.81 与文书冲突 → review 含一条 REJECT，产 needs_review 疑点
    patient = {p["patient_id"]: p for p in load_demo_patients()}["J18906"]
    resp = synth_reconfirm_response(patient)
    findings = normalize_reconfirm(resp, cost_tokens=4000, raw_ref="reconfirm-mock")
    expected = json.loads((GOLDEN / "reconfirm_J18906.json").read_text(encoding="utf-8"))
    assert [f.model_dump(mode="json") for f in findings] == expected
