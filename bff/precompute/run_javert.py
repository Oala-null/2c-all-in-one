"""离线 Javert 预计算（任务 6.1）。

for (demo 病案 × 菜单规则) → Javert 单规则审核 → 存 AuditResult + cost_tokens + UnifiedFinding。

用法：
  python -m precompute.run_javert            # mock 模式（无 GPU，合成同形结果）
  python -m precompute.run_javert --real     # 真实模式（调 Javert SSE，吃 GPU）

注：真实单规则端点 GET /api/audit/run 已存在；批量 /run-batch 为 Javert 侧外部 change（Q6）。
预计算一跑兼作验证门（D16）：跑完用 precompute.curate 把干净命中子集上菜单。
"""
from __future__ import annotations

import argparse
import json

import httpx

from app.config import get_settings
from app.db import SessionLocal, init_db
from app.models import DemoPatient, MenuRule
from precompute import store
from precompute.mock_data import synth_javert_result


def _real_single(patient_id: str, rule_id: str) -> dict:
    """调 Javert 真实单规则 SSE，取 result 事件。"""
    settings = get_settings()
    url = f"{settings.javert_url}/api/audit/run"
    out: dict | None = None
    with httpx.Client(timeout=settings.engine_timeout) as client:
        with client.stream("GET", url, params={"rule_id": rule_id, "patient_id": patient_id}) as resp:
            resp.raise_for_status()
            event = None
            for line in resp.iter_lines():
                if line.startswith("event:"):
                    event = line[6:].strip()
                elif line.startswith("data:") and event == "result":
                    out = json.loads(line[5:].strip())
    if out is None:
        raise RuntimeError(f"Javert 未返回 result：{patient_id}/{rule_id}")
    out.setdefault("cost_tokens", 0)
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--real", action="store_true", help="调真实 Javert（吃 GPU）；缺省走 mock")
    parser.add_argument("--patient", default=None, help="仅跑某病案")
    args = parser.parse_args()

    init_db()
    db = SessionLocal()
    version = get_settings().system_version
    try:
        rules = db.query(MenuRule).filter(MenuRule.engine_id == "javert").all()
        patients = db.query(DemoPatient).all()
        if args.patient:
            patients = [p for p in patients if p.patient_id == args.patient]

        total = 0
        for p in patients:
            for rule in rules:
                if args.real:
                    audit = _real_single(p.patient_id, rule.rule_id)
                else:
                    audit = synth_javert_result(p.patient_id, dict(
                        rule_id=rule.rule_id, name=rule.name, cost_tokens=rule.cost_tokens,
                        demo_hits=_hits(rule), demo_inconclusive=_inc(rule),
                    ))
                store.upsert_javert(db, audit, rule, version)
                total += 1
        db.commit()
        print(f"[Javert 预计算] {len(patients)} 病案 × {len(rules)} 规则 = {total} 条单规则结果已入库")
    finally:
        db.close()


# fixtures 矩阵在入库后不再持有；mock 模式直接从 fixtures 文件读
def _matrix() -> dict:
    from precompute.mock_data import load_javert_rules
    return {r["rule_id"]: r for r in load_javert_rules()}


def _hits(rule: MenuRule) -> list[str]:
    return _matrix().get(rule.rule_id, {}).get("demo_hits", [])


def _inc(rule: MenuRule) -> list[str]:
    return _matrix().get(rule.rule_id, {}).get("demo_inconclusive", [])


if __name__ == "__main__":
    main()
