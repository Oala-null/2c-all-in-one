"""US-001：临床数据访问层（文书/费用 CsvLoader + 字段映射 + 配置）。

用小 fixture 验证 病人键匹配方式（住院号 精确 / bah 包含）与缺失/未配置的明确报错；
真实 222MB 文件走手工 J66252 真请求验证（见 scripts/verify_clinical.py）。
"""
from __future__ import annotations

import pytest

from app.clinical.loader import (
    ClinicalCsvLoader,
    ClinicalDataUnavailable,
    get_clinical_loader,
)
from app.config import get_settings


def _write_fixtures(d):
    (d / "case_notes.csv").write_text(
        "住院号,事件时间,阶段,子阶段,内容,来源文件\n"
        "J66252,2024-01-01,入院记录,主诉,腹痛三天,a.txt\n"
        "K03341,2024-01-02,病程记录,首次病程,术后恢复,b.txt\n",
        encoding="utf-8",
    )
    # 费用 bah 是复合串（院内流水-住院号），需包含匹配
    (d / "shi_fee.csv").write_text(
        "bah,medins_list_name,cnt\n"
        "H31010600042-J66252 ,血常规,1\n"
        "H31010600099-K03341 ,CT平扫,2\n",
        encoding="utf-8",
    )


def test_notes_exact_and_fees_contains(tmp_path):
    _write_fixtures(tmp_path)
    loader = ClinicalCsvLoader(tmp_path)

    # 文书：住院号 精确匹配
    notes = loader.get_notes("J66252")
    assert len(notes) == 1
    assert notes.iloc[0]["内容"] == "腹痛三天"

    # 费用：bah 包含匹配
    fees = loader.get_fees("J66252")
    assert len(fees) == 1
    assert fees.iloc[0]["medins_list_name"] == "血常规"

    # 不误匹配不存在的病人
    assert len(loader.get_notes("J00000")) == 0
    assert len(loader.get_fees("J00000")) == 0


def test_missing_file_raises_clear_error(tmp_path):
    loader = ClinicalCsvLoader(tmp_path)  # 空目录，无 CSV
    with pytest.raises(ClinicalDataUnavailable):
        loader.get_notes("J66252")


def test_unconfigured_dir_raises(monkeypatch):
    monkeypatch.setenv("BFF_CLINICAL_DATA_DIR", "")
    get_settings.cache_clear()
    get_clinical_loader.cache_clear()
    try:
        with pytest.raises(ClinicalDataUnavailable):
            get_clinical_loader()
    finally:
        get_settings.cache_clear()
        get_clinical_loader.cache_clear()
