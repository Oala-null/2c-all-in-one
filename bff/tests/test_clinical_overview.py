"""US-004/005：概览提取（文书字段/诊断 + 费用聚合/退费净额/类别拆分）。

纯逻辑用 DataFrame 直测；build_overview 端到端走真实 J66252 验证脚本。
"""
from __future__ import annotations

import pandas as pd

from app.clinical.overview import (
    _extract_from_fees_df,
    _extract_from_notes_df,
    _fee_structure,
)


def test_notes_extract_fields_and_dx():
    df = pd.DataFrame([
        {"阶段": "入院记录", "子阶段": "主诉", "内容": "腹痛三天"},
        {"阶段": "入院记录", "子阶段": "病理诊断", "内容": "甲状腺乳头状癌"},
        {"阶段": "病程记录", "子阶段": "现病史", "内容": "患者，女，45岁，因腹痛入院"},
        {"阶段": "入院记录", "子阶段": "出院诊断", "内容": "甲状腺恶性肿瘤"},
    ])
    nb = _extract_from_notes_df(df)
    assert nb["notes_total"] == 4
    assert nb["fields"]["chief_complaint"] == "腹痛三天"
    assert nb["fields"]["pathology"] == "甲状腺乳头状癌"
    assert nb["fields"]["gender"] == "女" and nb["fields"]["age"] == "45岁"
    assert nb["notes_stages"]["入院记录"] == 3
    assert nb["diagnoses"]["出院诊断"] == ["甲状腺恶性肿瘤"]


def _fee_row(**kw):
    base = {
        "medins_list_name": "", "med_list_codg": "", "medins_list_codg": "",
        "cnt": "0", "pric": "0", "det_item_fee_sumamt": "0",
        "medins_chrgitm_type": "", "fee_ocur_time": "", "prodname": "", "spec": "",
        "acord_dept_name": "", "orders_dr_name": "",
    }
    base.update(kw)
    return base


def test_fees_extract_netting_and_structure():
    df = pd.DataFrame([
        _fee_row(medins_list_name="血常规", med_list_codg="C1", medins_list_codg="L1",
                 cnt="1", pric="20", det_item_fee_sumamt="20", medins_chrgitm_type="检验费",
                 fee_ocur_time="01/12/2024", acord_dept_name="外科", orders_dr_name="张医生"),
        _fee_row(medins_list_name="CT", med_list_codg="C2", medins_list_codg="L2",
                 cnt="1", pric="200", det_item_fee_sumamt="200", medins_chrgitm_type="检查费",
                 fee_ocur_time="03/12/2024", acord_dept_name="外科", orders_dr_name="张医生"),
        # 完全充退对（净 cnt=0）→ 应从明细/类别/药品剔除
        _fee_row(medins_list_name="地佐辛", med_list_codg="C3", cnt="1", pric="50",
                 det_item_fee_sumamt="50", medins_chrgitm_type="西药费",
                 fee_ocur_time="02/12/2024", prodname="地佐辛注射液", spec="5ml"),
        _fee_row(medins_list_name="地佐辛", med_list_codg="C3", cnt="-1", pric="50",
                 det_item_fee_sumamt="-50", medins_chrgitm_type="西药费",
                 fee_ocur_time="02/12/2024", prodname="地佐辛注射液", spec="5ml"),
    ])
    fb = _extract_from_fees_df(df)
    assert fb["fees_count"] == 4
    assert abs(fb["fees_sum"] - 220.0) < 1e-6   # 20+200+50-50
    assert len(fb["dates"]) == 4
    assert dict(fb["departments"]) == {"外科": 2}
    assert dict(fb["doctors"]) == {"张医生": 2}

    fs = _fee_structure(fb)
    # 类别按金额降序，且完全充退的西药费不出现
    assert [c["label"] for c in fs["fee_categories"]] == ["检查费", "检验费"]
    assert fs["fee_items"][0]["name"] == "CT"          # 最高金额在前
    assert len(fs["fee_items"]) == 2
    assert fs["drugs"] == []                            # 全退药不计
    ct = next(c for c in fs["fee_categories"] if c["label"] == "检查费")
    assert ct["items"][0]["name"] == "CT" and ct["items"][0]["code_nat"] == "C2"


def test_empty_inputs_safe():
    nb = _extract_from_notes_df(None)
    assert nb["notes_total"] == 0 and nb["fields"] == {}
    fb = _extract_from_fees_df(None)
    assert fb["fees_count"] == 0
    fs = _fee_structure(fb)
    assert fs["fee_items"] == [] and fs["fee_categories"] == [] and fs["drugs"] == []
