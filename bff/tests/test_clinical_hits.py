"""US-006/007：命中项目解析 + 锚点分级（来源归一/费用编码/note 精确偏移/lab tab/占位提取/去重）。"""
from __future__ import annotations

import pandas as pd

from app.clinical.hits import hits_from_json, hits_to_json, resolve_hits

FEE_DF = pd.DataFrame([
    {"medins_list_name": "胸部CT平扫", "med_list_codg": "NAT001", "medins_list_codg": "LOC001", "cnt": "1"},
    {"medins_list_name": "血常规", "med_list_codg": "NAT002", "medins_list_codg": "LOC002", "cnt": "1"},
])


def test_fee_hit_codes_and_anchor():
    ev = [{"source": "search_fees", "locator": "胸部CT平扫", "text": "查到 胸部CT平扫 一次"}]
    hits = resolve_hits(ev, [], FEE_DF)
    assert len(hits) == 1
    h = hits[0]
    assert h.source == "fee" and h.code_nat == "NAT001" and h.code_local == "LOC001"
    assert h.matched_fee_name == "胸部CT平扫"
    assert h.anchor.tab == "fees" and h.anchor.query == "胸部CT平扫" and h.anchor.match_level == "keyword"


def test_note_hit_keyword_char_offset():
    ev = [{"source": "note_diagnosis", "locator": "出院诊断", "text": "患者诊断为甲状腺恶性肿瘤，建议手术"}]
    tc = [{"tool_name": "search_notes", "arguments": {"keyword": "甲状腺恶性肿瘤"}}]
    h = resolve_hits(ev, tc, None)[0]
    assert h.source == "note"
    assert h.anchor.tab == "notes" and h.anchor.query == "甲状腺恶性肿瘤"
    assert h.anchor.match_level == "keyword"
    assert h.anchor.char_start == 5 and h.anchor.char_end == 5 + len("甲状腺恶性肿瘤")


def test_lab_hit_goes_to_labs_tab():
    ev = [{"source": "search_lab_results", "locator": "甲胎蛋白", "text": "AFP 3.2 ng/ml"}]
    h = resolve_hits(ev, [], None)[0]
    assert h.source == "lab" and h.anchor.tab == "labs" and h.anchor.query == "甲胎蛋白"


def test_generic_locator_extracts_real_term():
    ev = [{"source": "search_fees", "locator": "费用明细检索", "text": "未找到「重组人血小板生成素」"}]
    h = resolve_hits(ev, [], None)[0]
    assert h.name == "重组人血小板生成素"          # 占位被替换为引文真实项名
    assert h.anchor.query == "重组人血小板生成素"   # 无 fee 匹配也可跳（match_level=name）
    assert h.anchor.match_level == "name"


def test_dedup_and_json_roundtrip():
    ev = [
        {"source": "search_fees", "locator": "血常规", "text": "血常规"},
        {"source": "search_fees", "locator": "血常规", "text": "血常规"},
    ]
    hits = resolve_hits(ev, [], FEE_DF)
    assert len(hits) == 1
    back = hits_from_json(hits_to_json(hits))
    assert len(back) == 1 and back[0].code_nat == "NAT002"


def test_etl_source_skipped():
    ev = [{"source": "etl_warning", "locator": "x", "text": "文件缺失"}]
    assert resolve_hits(ev, [], FEE_DF) == []
