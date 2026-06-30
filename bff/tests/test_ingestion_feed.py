"""US-010：引擎供数桥（A′）—— overlay CSV 物化 + 幂等 + reload。"""
from __future__ import annotations

import pandas as pd

from app.config import Settings
from app.ingestion import get_manifest
from app.ingestion.etl import run_etl
from app.ingestion.feed import _reload_engine, materialize


def _etl_result():
    fees = pd.DataFrame({
        "Patient_ID": ["211549440", "211549440", "211549441"],
        "medins_list_name": ["阿莫西林", "CT", "床位费"],
        "det_item_fee_sumamt": ["12.5", "200", "50"],
        "fee_ocur_time": ["2025-01-03", "2025-01-04", "2025-01-05"],
        "med_chrgitm_type": ["西药费", "检查费", "床位费"],
    })
    notes = pd.DataFrame({
        "住院号": ["211549440", "211549441"],
        "record_name": ["入院记录", "出院记录"],
        "replace": ["情况尚可", "好转出院"],
        "record_date": ["2025-01-03", "2025-01-05"],
    })
    mapping = {
        "hospital_code": "szx", "normalize_dates": True,
        "fees": {"key_mode": "synth", "columns": {
            "patient_id": "Patient_ID", "item_name": "medins_list_name",
            "amount": "det_item_fee_sumamt", "date": "fee_ocur_time", "category": "med_chrgitm_type"}},
        "notes": {"key_mode": "synth", "columns": {
            "patient_id": "住院号", "section": "record_name", "content": "replace", "time": "record_date"}},
    }
    return run_etl({"fees": fees, "notes": notes}, mapping, get_manifest())


def _settings(tmp_path):
    return Settings(
        javert_overlay_dir=str(tmp_path / "javert"),
        reconfirm_data_dir=str(tmp_path / "reconfirm"),
        javert_reload_url="", reconfirm_reload_url="",
    )


def test_materialize_writes_engine_overlays(tmp_path):
    res = _etl_result()
    out = materialize(res.spokes, "ds_1", _settings(tmp_path))

    # Javert overlay：shi_fee.csv / case_notes.csv
    fee = pd.read_csv(tmp_path / "javert" / "shi_fee.csv", dtype=str)
    assert len(fee) == 3 and fee["bah"].str.contains("211549440").any()
    jnotes = pd.read_csv(tmp_path / "javert" / "case_notes.csv", dtype=str)
    assert "住院号" in jnotes.columns

    # Reconfirm 路径：case_notes/case_notes.csv + patients/shi_fee.csv
    assert (tmp_path / "reconfirm" / "case_notes" / "case_notes.csv").exists()
    rfee = pd.read_csv(tmp_path / "reconfirm" / "patients" / "shi_fee.csv", dtype=str)
    assert len(rfee) == 3

    # 未配 reload url → skipped + 提示 reconfirm 需重启
    assert out["reload"]["javert"].startswith("skipped")
    assert "Reconfirm" in out["note"]


def test_materialize_idempotent_and_multi_dataset(tmp_path):
    res = _etl_result()
    s = _settings(tmp_path)
    fee_path = tmp_path / "javert" / "shi_fee.csv"

    materialize(res.spokes, "ds_1", s)
    materialize(res.spokes, "ds_1", s)  # 重跑同一数据集
    assert len(pd.read_csv(fee_path, dtype=str)) == 3  # 未翻倍（幂等）

    materialize(res.spokes, "ds_2", s)  # 另一数据集追加
    assert len(pd.read_csv(fee_path, dtype=str)) == 6


def test_reload_calls_endpoint(monkeypatch):
    calls: list[str] = []

    class _Resp:
        status_code = 200

    class _Client:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def post(self, url):
            calls.append(url)
            return _Resp()

    monkeypatch.setattr("app.ingestion.feed.httpx.Client", _Client)
    assert _reload_engine("javert", "http://engine/reload").startswith("ok")
    assert calls == ["http://engine/reload"]
