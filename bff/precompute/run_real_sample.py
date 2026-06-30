"""US-013 小样本真预计算：真 Javert + 真 reconfirm → app_precompute_result（落 142）。

往菜单加几条真实 Javert 规则 → 调真引擎 /api/audit/run-batch 跑 J66252 →
store.upsert_javert 落真实 verdict；再真 reconfirm 盲评 → upsert_reconfirm；最后 curate_menu。

跑：BFF_DB_BACKEND=mssql BFF_JAVERT_URL=http://127.0.0.1:8091 \
    BFF_RECONFIRM_URL=http://192.168.31.62:18080 \
    NO_PROXY=127.0.0.1,192.168.31.62,192.168.31.142 PYTHONPATH=. \
    uv run python -m precompute.run_real_sample
"""
from __future__ import annotations

import json

import httpx

from app.config import get_settings
from app.db import SessionLocal
from app.models import DemoPatient, MenuRule
from app.services import precompute as precompute_svc
from precompute import store

# 选 J66252 有审计历史的真实 Javert 规则做小样本
SAMPLE_RULES = ["R191", "R203", "R220", "R165", "R103"]
PATIENT = "J66252"
COST_PROXY = 2000  # 真 Javert 暂不报 token，先用 proxy（OQ-1 待 token 计量后回填）


def main() -> None:
    s = get_settings()
    db = SessionLocal()
    version = s.system_version
    try:
        # 1) 把真实规则塞进菜单（in_menu=False，待 curate 验证门促成）
        for rid in SAMPLE_RULES:
            db.merge(MenuRule(
                rule_id=rid, engine_id="javert", group="real", group_name="真实规则样本",
                name=f"Javert {rid}", priority="P1", status="ready",
                cost_tokens=COST_PROXY, in_menu=False, validated=False,
            ))
        db.commit()
        rules = {r.rule_id: r for r in db.query(MenuRule).filter(MenuRule.rule_id.in_(SAMPLE_RULES))}

        # 2) 调真 Javert /run-batch（一次 5 规则，共享工具缓存）
        url = f"{s.javert_url}/api/audit/run-batch"
        print(f"调真 Javert: {url}  {PATIENT} × {SAMPLE_RULES}")
        results: list[dict] = []
        with httpx.Client(timeout=s.engine_timeout) as client:
            with client.stream("POST", url, json={"patient_id": PATIENT, "rules": SAMPLE_RULES}) as resp:
                resp.raise_for_status()
                event = None
                for line in resp.iter_lines():
                    if line.startswith("event:"):
                        event = line[6:].strip()
                    elif line.startswith("data:"):
                        data = line[5:].strip()
                        if event == "result":
                            r = json.loads(data)
                            results.append(r)
                            print(f"  result: {r['rule_id']} → {r['verdict']} (conf {r.get('confidence')})")
                        elif event == "trace":
                            pass
        # 3) 落库
        for r in results:
            r.setdefault("cost_tokens", COST_PROXY)
            store.upsert_javert(db, r, rules[r["rule_id"]], version)
        db.commit()

        # 4) 真 reconfirm 盲评 J66252
        print(f"\n调真 reconfirm: {s.reconfirm_url}/api/drg-reconfirm  {PATIENT}")
        with httpx.Client(timeout=s.engine_timeout) as client:
            resp = client.post(f"{s.reconfirm_url}/api/drg-reconfirm",
                               json={"patient_id": PATIENT, "recommendations": {}})
            resp.raise_for_status()
            recon = resp.json()
        patient = db.get(DemoPatient, PATIENT)
        store.upsert_reconfirm(db, recon, patient, version)
        db.commit()
        print(f"  reconfirm status={recon.get('status')} L2={recon.get('metadata',{}).get('cache_hit_l2')}")

        # 5) 策展验证门
        summary = precompute_svc.curate_menu(db, "javert")
        db.commit()
        print(f"\ncurate_menu: 上架 {summary.get('promoted')} | 暂不上架 {summary.get('withheld')}")
        print("✅ US-013 小样本真预计算完成")
    finally:
        db.close()


if __name__ == "__main__":
    main()
