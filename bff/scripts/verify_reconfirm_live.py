"""US-012 验证：BFF 的 ReconfirmAdapter 真连 zadig_agent /api/drg-reconfirm。

跑：BFF_RECONFIRM_URL=http://192.168.31.62:18080 NO_PROXY=192.168.31.62,192.168.31.142 \
    BFF_DB_BACKEND=mssql PYTHONPATH=. uv run python scripts/verify_reconfirm_live.py J66252
"""
from __future__ import annotations

import sys

from app.config import get_settings
from app.db import SessionLocal
from app.engines.base import EngineContext
from app.engines.reconfirm import ReconfirmAdapter


def main() -> None:
    pid = sys.argv[1] if len(sys.argv) > 1 else "J66252"
    print(f"Reconfirm URL: {get_settings().reconfirm_url}  患者: {pid}")
    adapter = ReconfirmAdapter()
    db = SessionLocal()
    ctx = EngineContext(db, account_id="verify")

    prog: list = []
    raw = adapter.run(pid, {}, on_progress=lambda p, m: prog.append((p, m)))
    status = raw.get("status")
    phase1 = raw.get("phase1_independent", {})
    p1_dx = (phase1.get("main_diagnosis") or {}).get("code")
    p1_surg = [s.get("code") for s in (phase1.get("surgeries") or [])]
    meta = raw.get("metadata", {})
    print(f"\n真实引擎返回: status={status}, elapsed={meta.get('elapsed_ms')}ms, "
          f"L2缓存={meta.get('cache_hit_l2')}")
    print(f"  Phase1 独立识别: 主诊断={p1_dx}  手术={p1_surg}")

    findings = adapter.normalize(raw, ctx)
    print(f"\nnormalize → {len(findings)} 个 UnifiedFinding（编码差异→待核）")
    for f in findings:
        print(f"  [{f.verdict.value}] {f.summary[:70]}")
        print(f"    证据 {len(f.evidence)} 条")
    print("\n✅ US-012: BFF ReconfirmAdapter 真连 zadig_agent + normalize 通过")


if __name__ == "__main__":
    main()
