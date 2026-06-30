"""引擎适配器单测（任务 3.x / 4.x）。"""
import pytest

from app.engines.base import EngineContext
from app.engines.javert import JavertAdapter
from app.engines.reconfirm import ReconfirmAdapter, filing_to_recommendations


# ===== Javert =====

def test_javert_build_request_subset():
    a = JavertAdapter()
    req = a.build_request({"patient_id": "J66252", "rules": ["R191", "R161", "R141"]})
    assert req == {"patient_id": "J66252", "rules": ["R191", "R161", "R141"]}


def test_javert_build_request_rejects_empty_rules():
    a = JavertAdapter()
    with pytest.raises(ValueError):
        a.build_request({"patient_id": "J66252", "rules": []})


def test_javert_count_units_sums_precomputed_cost(db):
    a = JavertAdapter()
    ctx = EngineContext(db)
    # R101=1200, RD12=1300（来自 fixtures cost_tokens）
    total = a.count_units({"patient_id": "J66252", "rules": ["R101", "RD12"]}, ctx)
    assert total == 1200 + 1300


def test_javert_menu_schema_groups(db):
    a = JavertAdapter()
    schema = a.menu_schema(EngineContext(db))
    # 第一个字段是病案选择，第二个是规则多选树
    keys = [f.key for f in schema.fields]
    assert keys == ["patient_id", "rules"]
    tree = schema.fields[1]
    assert tree.type == "rule_multiselect_tree"
    # 已上架规则分组（M1/M2/...）
    assert any(g.id.startswith("M") for g in tree.groups)


# ===== Reconfirm =====

def test_reconfirm_build_request_patient_only():
    a = ReconfirmAdapter()
    # build_request 无 DB 上下文，仅校验/透传 patient_id；recommendations 在 run() 按首页码构造
    assert a.build_request({"patient_id": "J66252"}) == {"patient_id": "J66252"}


def test_filing_to_recommendations_maps_filing():
    # 首页码 → API recommendations（非空 {}）
    filing = {
        "main_diagnosis": {"code": "C73.x00", "name": "甲状腺恶性肿瘤"},
        "surgeries": [{"code": "06.2", "name": "甲状腺部分切除术"}],
    }
    rec = filing_to_recommendations(filing)
    assert rec["main_diagnosis"] == {"code": "C73.x00", "name": "甲状腺恶性肿瘤"}
    assert rec["surgeries"] == [{"code": "06.2", "name": "甲状腺部分切除术"}]


def test_reconfirm_count_units_single_unit(db):
    a = ReconfirmAdapter()
    ctx = EngineContext(db)
    cost = a.count_units({"patient_id": "J66252"}, ctx)
    assert cost == 4000  # 单次复核成本，与产出编码数无关


def test_reconfirm_menu_schema_gt_patients_only(db):
    a = ReconfirmAdapter()
    schema = a.menu_schema(EngineContext(db))
    assert [f.key for f in schema.fields] == ["patient_id"]
    # 只列有首页 GT 的病案：J66252/K03341/J18906 在；补充病案（current_filing 空）不在
    pids = {o.value for o in schema.fields[0].options}
    assert {"J66252", "K03341", "J18906"} <= pids
    assert "J40485" not in pids  # 无 current_filing GT


def test_reconfirm_normalize_reads_review(db):
    a = ReconfirmAdapter()
    # review 含一条 REJECT 手术 → needs_review
    raw = {
        "patient_id": "J18906",
        "review": {
            "main_diagnosis": {
                "code": "Q28.200", "name": "脑动静脉畸形", "decision": "ACCEPT",
                "external_input": {"code": "Q28.200", "name": "脑动静脉畸形"},
                "note_based_reasoning": "DSA 示动静脉畸形，主诊断一致。",
                "evidence_chain": [{"source": "文书", "text": "DSA 报告"}],
            },
            "surgeries": [{
                "code": "38.81", "name": "其他血管手术", "decision": "REJECT",
                "external_input": {"code": "38.81", "name": "其他血管手术"},
                "note_based_reasoning": "术式更贴合脑血管切除，与首页填码不符。",
                "evidence_chain": [{"source": "文书", "text": "手术记录"}],
            }],
        },
        "metadata": {"system_version": "x"},
        "_cost_tokens": 4000,
    }
    findings = a.normalize(raw, EngineContext(db))
    assert len(findings) == 1
    assert findings[0].verdict.value == "needs_review"
