"""US-002：检验/检查 loader（zyh 索引 + 关键词/异常/类型过滤 + 缺失返回空）。

fixture 用列常量构造，避免与 loader usecols 漂移；真实大文件走手工验证脚本。
"""
from __future__ import annotations

from app.clinical.lab_exam import (
    EXAM_USECOLS,
    LAB_USECOLS,
    ExaminationLoader,
    LabLoader,
)


def _row(cols, **vals) -> str:
    return ",".join(str(vals.get(c, "")) for c in cols)


def test_lab_zyh_index_and_filters(tmp_path):
    p = tmp_path / "lab.csv"
    lines = [
        ",".join(LAB_USECOLS),
        _row(LAB_USECOLS, zyh="J66252", rpt_itemname="甲胎蛋白", rpt_itemcode="AFP",
             result="3.2", result_flag="H", report_dt="2024-01-02"),
        _row(LAB_USECOLS, zyh="J66252", rpt_itemname="血红蛋白", rpt_itemcode="HGB",
             result="130", result_flag="", report_dt="2024-01-01"),
        _row(LAB_USECOLS, zyh="K03341", rpt_itemname="血糖", report_dt="2024-01-03"),
    ]
    p.write_text("\n".join(lines), encoding="utf-8")

    lab = LabLoader(p, chunksize=2)  # 小 chunk 触发分块累积
    rows = lab.get_lab_results("J66252")
    assert len(rows) == 2
    assert rows[0]["report_dt"] == "2024-01-01"  # 按 report_dt 升序
    # 大小写不敏感 + rpt_itemcode 英文缩写命中
    assert len(lab.get_lab_results("J66252", item_keyword="afp")) == 1
    # 异常 flag 过滤（H ∉ 正常集）
    assert len(lab.get_lab_results("J66252", abnormal_only=True)) == 1
    assert lab.get_lab_results("J00000") == []


def test_exam_zyh_index_and_filters(tmp_path):
    p = tmp_path / "exam.csv"
    lines = [
        ",".join(EXAM_USECOLS),
        _row(EXAM_USECOLS, zyh="J66252", checkType="CT", checkItemName="胸部CT",
             checkConclusion="未见异常", reportDate="2024-01-02"),
        _row(EXAM_USECOLS, zyh="J66252", checkType="超声", checkItemName="心脏彩超",
             reportDate="2024-01-01"),
    ]
    p.write_text("\n".join(lines), encoding="utf-8")

    ex = ExaminationLoader(p)
    rows = ex.get_examinations("J66252")
    assert len(rows) == 2
    assert rows[0]["reportDate"] == "2024-01-01"  # 升序
    assert len(ex.get_examinations("J66252", check_type="CT")) == 1
    assert len(ex.get_examinations("J66252", keyword="彩超")) == 1


def test_missing_files_return_empty(tmp_path):
    assert LabLoader(tmp_path / "nope.csv").get_lab_results("J66252") == []
    assert ExaminationLoader(tmp_path / "nope.csv").get_examinations("J66252") == []
