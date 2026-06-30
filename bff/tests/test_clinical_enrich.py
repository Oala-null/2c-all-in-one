"""US-009：任务结果富集 native_result = {results(含 hits), overview} + 向后兼容降级。"""
from __future__ import annotations

import pytest

from app.config import get_settings


def _clear_clinical_caches():
    from app.clinical import case_home, lab_exam, loader
    get_settings.cache_clear()
    loader.get_clinical_loader.cache_clear()
    case_home._diagnoses_index.cache_clear()
    case_home._surgeries_index.cache_clear()
    lab_exam.get_lab_loader.cache_clear()
    lab_exam.get_exam_loader.cache_clear()


@pytest.fixture()
def clinical_dir(tmp_path, monkeypatch):
    (tmp_path / "case_notes.csv").write_text(
        "住院号,事件时间,阶段,子阶段,内容,来源文件\n"
        "J1,2024-12-19,入院记录,主诉,腹痛三天,a\n",
        encoding="utf-8",
    )
    (tmp_path / "shi_fee.csv").write_text(
        "bah,medins_list_name,med_list_codg,medins_list_codg,cnt,pric,"
        "det_item_fee_sumamt,medins_chrgitm_type,fee_ocur_time,prodname,spec,"
        "acord_dept_name,orders_dr_name\n"
        "H-J1,血常规,NAT9,LOC9,1,20,20,检验费,19/12/2024,,,外科,张医生\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("BFF_CLINICAL_DATA_DIR", str(tmp_path))
    _clear_clinical_caches()
    yield tmp_path
    _clear_clinical_caches()


def test_enrich_attaches_hits_and_overview(clinical_dir):
    from app.clinical.enrich import enrich_javert_native
    results = [{
        "rule_id": "R1", "verdict": "VIOLATION",
        "evidence": [{"source": "search_fees", "locator": "血常规", "text": "查到 血常规"}],
        "tool_calls": [],
    }]
    out = enrich_javert_native(results, "J1")
    assert set(out.keys()) == {"results", "overview"}
    hits = out["results"][0]["hits"]
    assert hits and hits[0]["code_nat"] == "NAT9"
    assert out["overview"]["patient_id"] == "J1"
    assert out["overview"]["fees_sum"] == 20.0


def test_degrade_to_bare_list_without_clinical_dir(monkeypatch):
    monkeypatch.setenv("BFF_CLINICAL_DATA_DIR", "")
    _clear_clinical_caches()
    try:
        from app.services.tasks import _enrich_javert_native
        bare = [{"rule_id": "R1", "verdict": "VIOLATION"}]
        assert _enrich_javert_native("javert", "J1", bare) == bare  # 降级保持裸 list
    finally:
        _clear_clinical_caches()


def test_non_javert_engine_untouched():
    from app.services.tasks import _enrich_javert_native
    bare = [{"x": 1}]
    assert _enrich_javert_native("drg_reconfirm", "J1", bare) is bare
