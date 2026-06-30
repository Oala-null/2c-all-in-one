"""离线 reconfirm 编码复核预算（review 模式）。

for 病案 → 首页码作 recommendations 调复核器 → 完整 review 响应 + cost_tokens 入库
（finding 由 BFF Normalizer 读 review 派生：REJECT→needs_review，ACCEPT 不产）。

用法：
  python -m precompute.run_reconfirm          # mock 模式（无 GPU，用 mock_review 快照）
  python -m precompute.run_reconfirm --real   # 真实模式（首页码作推荐调 reconfirm API）
"""
from __future__ import annotations

import argparse

import httpx

from app.config import get_settings
from app.db import SessionLocal, init_db
from app.models import DemoPatient
from precompute import store
from precompute.mock_data import load_demo_patients, synth_reconfirm_response


def _real_review(patient_id: str, current_filing: dict) -> dict:
    """review 复核：把首页码作 recommendations 调真实 reconfirm API。"""
    from app.engines.reconfirm import _filing_echo, filing_to_recommendations

    settings = get_settings()
    url = f"{settings.reconfirm_url}/api/drg-reconfirm"
    payload = {
        "patient_id": patient_id,
        "recommendations": filing_to_recommendations(current_filing),
        "current_filing": _filing_echo(current_filing),
    }
    with httpx.Client(timeout=settings.engine_timeout) as client:
        resp = client.post(url, json=payload)
        resp.raise_for_status()
        data = resp.json()
    data.setdefault("_cost_tokens", 4000)
    return data


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--real", action="store_true", help="调真实 reconfirm；缺省走 mock")
    parser.add_argument("--patient", default=None)
    args = parser.parse_args()

    init_db()
    db = SessionLocal()
    version = get_settings().system_version
    mock_map = {p["patient_id"]: p for p in load_demo_patients()}
    try:
        patients = db.query(DemoPatient).all()
        if args.patient:
            patients = [p for p in patients if p.patient_id == args.patient]
        for p in patients:
            if args.real:
                response = _real_review(p.patient_id, p.current_filing or {})
            else:
                response = synth_reconfirm_response(mock_map[p.patient_id])
            store.upsert_reconfirm(db, response, p, version)
        db.commit()
        print(f"[Reconfirm 预计算] {len(patients)} 病案盲评已入库")
    finally:
        db.close()


if __name__ == "__main__":
    main()
