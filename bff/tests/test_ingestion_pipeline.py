"""US-004/005/007/008：classifier / profiler / preflight / etl 移植回归。

用与 Javert spoke 同形的小数据，断言归类命中、日期探测、键归一、形态感知预检。
"""
from __future__ import annotations

import pandas as pd

from app.ingestion import get_field_alias, get_manifest
from app.ingestion.classifier import classify_columns
from app.ingestion.etl import run_etl
from app.ingestion.preflight import build_preflight
from app.ingestion.profiler import detect_date_format


# ────────────── US-004 classifier ──────────────

def test_classify_fees_and_notes():
    m, alias = get_manifest(), get_field_alias()
    fees_cols = ["Patient_ID", "medins_list_name", "det_item_fee_sumamt", "fee_ocur_time", "med_chrgitm_type"]
    r = classify_columns(fees_cols, m, alias)
    assert r.spoke == "fees" and not r.ambiguous

    notes_cols = ["住院号", "record_name", "replace", "record_date"]
    r2 = classify_columns(notes_cols, m, alias)
    assert r2.spoke == "notes" and not r2.ambiguous


def test_classify_pid_only_is_ambiguous():
    """只有患者键、无其它必填 → 标歧义不猜（桥表/对照表）。"""
    m, alias = get_manifest(), get_field_alias()
    r = classify_columns(["住院号"], m, alias)
    assert r.spoke is None and r.ambiguous


# ────────────── US-005 profiler 日期探测 ──────────────

def test_date_detect_iso_dmy_mdy():
    iso = detect_date_format(["2025-01-03", "2025-01-04 11:05:00"])
    assert iso.has_date and iso.dayfirst is False and iso.dayfirst_confident

    dmy = detect_date_format(["30/12/2025", "15/06/2025"])  # 30>12 → 日在前
    assert dmy.dayfirst is True and dmy.dayfirst_confident

    mdy = detect_date_format(["12/30/2025", "06/15/2025"])  # 中位 30>12 → 月在前
    assert mdy.dayfirst is False and mdy.dayfirst_confident

    amb = detect_date_format(["05/06/2025", "07/08/2025"])  # 全 ≤12 → 歧义，默认 D/M
    assert amb.is_ambiguous_dayfirst


# ────────────── US-008 etl 键归一 + 段落拆分 + 日期 ISO ──────────────

def _fees_src():
    return pd.DataFrame({
        "Patient_ID": ["211549440", "211549440", "211549441"],
        "medins_list_name": ["阿莫西林", "CT", "床位费"],
        "det_item_fee_sumamt": ["12.5", "200", "50"],
        "fee_ocur_time": ["30/12/2025", "31/12/2025", "02/01/2026"],  # D/M
        "med_chrgitm_type": ["西药费", "检查费", "床位费"],
    })


def _notes_src():
    return pd.DataFrame({
        "住院号": ["211549440", "211549441"],
        "record_name": ["入院记录", "出院记录"],
        "replace": ["【主诉】发热三天【现病史】咳嗽", "出院情况良好"],
        "record_date": ["2025-12-30", "2026-01-02"],
    })


def _mapping(normalize_dates=False):
    return {
        "hospital_code": "szx",
        "normalize_dates": normalize_dates,
        "fees": {"key_mode": "synth", "columns": {
            "patient_id": "Patient_ID", "item_name": "medins_list_name",
            "amount": "det_item_fee_sumamt", "date": "fee_ocur_time", "category": "med_chrgitm_type"}},
        "notes": {"key_mode": "synth", "columns": {
            "patient_id": "住院号", "section": "record_name", "content": "replace", "time": "record_date"}},
    }


def test_etl_compound_bare_keys_and_section_split():
    m = get_manifest()
    res = run_etl({"fees": _fees_src(), "notes": _notes_src()}, _mapping(), m)
    assert res.ok, res.fatal_errors
    by = {s.key: s for s in res.spokes}

    # fees: compound 键 "szx-211549440 "（含尾空格），2 个患者
    fees = by["fees"]
    assert fees.df["bah"].iloc[0] == "szx-211549440 "
    assert fees.patient_count == 2

    # notes: bare 裸号；首行含两个【段落】→ 拆 2 行 + 次行 1 行 = 3 行
    notes = by["notes"]
    assert list(notes.df["住院号"]) == ["211549440", "211549440", "211549441"]
    assert list(notes.df["子阶段"])[:2] == ["主诉", "现病史"]
    assert notes.df["内容"].iloc[0] == "发热三天"


def test_etl_date_normalization_dmy_to_iso():
    m = get_manifest()
    res = run_etl({"fees": _fees_src(), "notes": _notes_src()}, _mapping(normalize_dates=True), m)
    fees = next(s for s in res.spokes if s.key == "fees")
    # 30/12/2025 (D/M, 30>12 自动判定) → ISO
    assert fees.df["fee_ocur_time"].iloc[0] == "2025-12-30"


def test_etl_missing_required_is_fatal():
    m = get_manifest()
    bad = {"hospital_code": "szx", "fees": {"columns": {"patient_id": "Patient_ID"}}}  # 缺必填
    res = run_etl({"fees": _fees_src()}, bad, m)
    assert not res.ok and any("必填" in e for e in res.fatal_errors)


# ────────────── US-007 preflight 形态感知 ──────────────

def test_preflight_compound_bare_not_fooled():
    """fees(compound) + notes(bare) 键形态不同但语义一致 → 🟢，不被形态差骗成红。"""
    m = get_manifest()
    res = run_etl({"fees": _fees_src(), "notes": _notes_src()}, _mapping(), m)
    report = build_preflight(res.spokes, m)
    assert report["keys"]["verdict"] == "green"
    assert report["overall"] == "green"


def test_preflight_disjoint_keys_red():
    m = get_manifest()
    notes = _notes_src()
    notes["住院号"] = ["999999", "888888"]  # 与费用裸号完全不交
    res = run_etl({"fees": _fees_src(), "notes": notes}, _mapping(), m)
    report = build_preflight(res.spokes, m)
    assert report["keys"]["verdict"] == "red"
    assert report["overall"] == "red"
