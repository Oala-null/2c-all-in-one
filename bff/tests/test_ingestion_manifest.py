"""US-002：schema_manifest 移植 —— 数据模型真相源加载与校验。"""
from __future__ import annotations

from app.ingestion import get_field_alias, get_manifest


def test_manifest_loads_six_live_spokes():
    m = get_manifest()
    live = m.live_spokes()
    assert set(live) == {"fees", "notes", "diagnoses", "surgeries", "labs", "examinations"}


def test_required_field_counts():
    """每个 live spoke 的必填字段数量（防移植漂移）。"""
    m = get_manifest()
    expected = {
        "fees": 5,        # patient_id/item_name/amount/date/category
        "notes": 3,       # patient_id/section/content
        "diagnoses": 4,   # patient_id/main_flag/diag_name/diag_code
        "surgeries": 3,   # patient_id/surgery_name/main_flag
        "labs": 3,        # patient_id/item_name/result
        "examinations": 2,  # patient_id/item_name
    }
    for key, n in expected.items():
        assert len(m.spoke(key).required_keys) == n, f"{key} 必填字段数应为 {n}"


def test_id_form_and_tabular():
    m = get_manifest()
    # compound 键（包含匹配）vs bare 键（精确匹配）
    assert m.spoke("fees").id_form == "compound"
    assert m.spoke("notes").id_form == "bare"
    # view spoke 无独立物理表
    assert not m.spoke("anesthesia").is_tabular
    assert set(m.tabular_spokes()) == set(m.live_spokes())  # 6 live 均 tabular


def test_notes_bridge_declared():
    m = get_manifest()
    br = m.spoke("notes").via_bridge
    assert br is not None and br.source_col == "medcasno" and br.canonical_col == "psn_no"


def test_field_alias_loads():
    alias = get_field_alias()
    assert "fees" in alias and "amount" in alias["fees"]
    assert "det_item_fee_sumamt" in alias["fees"]["amount"]
