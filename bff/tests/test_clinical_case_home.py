"""US-003：病案首页 loader（诊断 shi_zd + 手术 shi_ss）。

fixture 用 .csv（case_home._read_table 同样支持）；ba_id 复合串 pid 提取、主诊/手术排序、缺失返回空。
"""
from __future__ import annotations

from app.clinical.case_home import _load_diagnoses, _load_surgeries


def test_diagnoses_main_and_others(tmp_path):
    p = tmp_path / "zd.csv"
    p.write_text(
        "ba_id,maindiag_flag,inhosp_diag_name,inhosp_diag_code,ipt_medcas_hmpg_sn\n"
        "H001-J66252,0,高血压,I10,2\n"
        "H001-J66252,1,甲状腺恶性肿瘤,C73,1\n"
        "H002-K03341,1,胃癌,C16,1\n",
        encoding="utf-8",
    )
    idx = _load_diagnoses(p)
    assert "J66252" in idx  # ba_id 末段提取
    assert idx["J66252"]["main"][0]["name"] == "甲状腺恶性肿瘤"
    assert idx["J66252"]["main"][0]["code"] == "C73"
    assert [d["name"] for d in idx["J66252"]["others"]] == ["高血压"]


def test_surgeries_main_first_and_hi_code(tmp_path):
    p = tmp_path / "ss.csv"
    p.write_text(
        "ba_id,main_oprn_flag,oprn_oprt_name,oprn_oprt_code,hi_oprn_oprt_name,"
        "hi_oprn_oprt_code,oprn_oprt_date,oprn_lv_name,anst_mtd_name,oper_dr_name,anst_dr_name\n"
        "H001-J66252,0,淋巴结活检,40.11,淋巴活检,40.1100,2024-12-20,三级,全麻,张医生,李麻醉\n"
        "H001-J66252,1,甲状腺全切,06.4,甲状腺切除,06.4x00,2024-12-19,四级,全麻,王主任,李麻醉\n",
        encoding="utf-8",
    )
    surg = _load_surgeries(p)["J66252"]
    assert len(surg) == 2
    assert surg[0]["main"] == 1 and surg[0]["name"] == "甲状腺全切"  # 主手术优先
    assert surg[0]["hi_code"] == "06.4x00"
    assert surg[0]["date"] == "2024-12-19"
    assert surg[0]["oper_dr"] == "王主任"


def test_missing_files_return_empty(tmp_path):
    assert _load_diagnoses(tmp_path / "none.csv") == {}
    assert _load_surgeries(tmp_path / "none.csv") == {}
