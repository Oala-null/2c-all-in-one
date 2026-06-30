"""US-008：原文对照序列化（文书分桶/排序、费用日期、友好列名、空安全）。"""
from __future__ import annotations

import pandas as pd

from app.clinical.source import _fees_to_list, _fmt_fee_date, _notes_to_list, bucket_of


def test_bucket_priority():
    assert bucket_of("入院记录")[0] == "入院记录"
    assert bucket_of("24小时入出院记录")[0] == "入院记录"   # 入院早于出院
    assert bucket_of("手术知情同意书")[0] == "知情书"        # 知情早于手术
    assert bucket_of("术后首次查房记录")[0] == "病程记录"
    assert bucket_of("某种没见过的东西")[0] == "其他"


def test_fmt_fee_date():
    assert _fmt_fee_date("19/12/2024 11:00:00") == "2024/12/19"
    assert _fmt_fee_date("2024-12-19") == "2024/12/19"
    assert _fmt_fee_date("") == ""


def test_notes_to_list_friendly_keys_and_sort():
    df = pd.DataFrame([
        {"住院号": "J1", "事件时间": "2024-12-20", "阶段": "出院记录", "子阶段": "出院诊断", "内容": "x", "来源文件": "a"},
        {"住院号": "J1", "事件时间": "2024-12-19", "阶段": "入院记录", "子阶段": "主诉", "内容": "y", "来源文件": "b"},
    ])
    out = _notes_to_list(df)
    assert out[0]["section"] == "入院记录" and out[0]["bucket"] == "入院记录"  # bucket_order 升序
    assert out[0]["content"] == "y" and out[0]["subsection"] == "主诉"
    assert out[1]["bucket"] == "出院小结"


def test_fees_to_list_date_and_cols():
    df = pd.DataFrame([{
        "medins_list_name": "血常规", "cnt": "1", "pric": "20", "det_item_fee_sumamt": "20",
        "medins_chrgitm_type": "检验费", "fee_ocur_time": "19/12/2024 10:00:00", "spec": "",
    }])
    out = _fees_to_list(df)
    assert out[0]["fee_date"] == "2024/12/19" and out[0]["medins_list_name"] == "血常规"


def test_empty_safe():
    assert _notes_to_list(None) == []
    assert _fees_to_list(None) == []
