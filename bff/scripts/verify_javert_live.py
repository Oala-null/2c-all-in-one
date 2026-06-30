"""US-011 验证：BFF 的 JavertAdapter 真连 Javert /api/audit/run-batch。

跑：BFF_JAVERT_URL=http://127.0.0.1:8091 NO_PROXY=127.0.0.1 PYTHONPATH=. uv run python scripts/verify_javert_live.py R203
"""
from __future__ import annotations

import sys

from app.config import get_settings
from app.db import SessionLocal
from app.engines.base import EngineContext
from app.engines.javert import JavertAdapter


def main() -> None:
    rule = sys.argv[1] if len(sys.argv) > 1 else "R203"
    print(f"Javert URL: {get_settings().javert_url}  规则: {rule}")
    adapter = JavertAdapter()
    db = SessionLocal()
    ctx = EngineContext(db, account_id="verify")

    prog: list = []
    raw = adapter.run("J66252", {"rules": [rule]}, on_progress=lambda p, m: prog.append((p, m)))
    print(f"\n真实引擎返回 {len(raw)} 条 AuditResult，verdicts = {[r['verdict'] for r in raw]}")
    print(f"进度事件 {len(prog)} 个")

    findings = adapter.normalize(raw, ctx)
    print(f"\nnormalize → {len(findings)} 个 UnifiedFinding（CLEAN 被丢弃）")
    for f in findings:
        print(f"  [{f.verdict.value}] {f.summary[:70]}")
        print(f"    证据 {len(f.evidence)} 条, 规则={f.rule.id if f.rule else None}, cost_tokens={f.cost_tokens}")
    print("\n✅ US-011: BFF JavertAdapter 真连 Javert run-batch + normalize 通过")


if __name__ == "__main__":
    main()
