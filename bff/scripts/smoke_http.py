"""HTTP 契约冒烟：体验码登录 → 建 javert 任务 → 看 native_result 形态 → 取 /source。

跑法（BFF 须已起在 :8088，sqlite 已 seed，BFF_CLINICAL_DATA_DIR 指向 Javert/data）：
  PYTHONPATH=. uv run python scripts/smoke_http.py
"""
from __future__ import annotations

import os

import httpx

BASE = os.environ.get("SMOKE_BASE", "http://127.0.0.1:8088")


def main() -> int:
    c = httpx.Client(base_url=BASE, trust_env=False, timeout=120)
    print("health:", c.get("/api/health").json())

    r = c.post("/api/auth/experience-code", json={"code": "TRIAL-PKDP-F3VC-VTQB"})
    body = r.json()
    token = body.get("token") or body.get("access_token") or (body.get("principal") or {}).get("token")
    assert token, f"无 token: {body}"
    h = {"Authorization": f"Bearer {token}"}

    r = c.post("/api/tasks", json={
        "engine_id": "javert",
        "config": {"patient_id": "J66252", "rules": ["R101", "RD12"]},
    }, headers=h)
    assert r.status_code == 200, f"建任务失败 {r.status_code}: {r.text[:300]}"
    task = r.json()
    print(f"task: id={task['id']} status={task['status']} source={task['source']}")

    nr = task.get("native_result")
    print("native_result type:", type(nr).__name__)
    if isinstance(nr, dict):
        print("  keys:", sorted(nr.keys()))
        ov = nr["overview"]
        print(f"  results={len(nr['results'])} overview.patient_id={ov['patient_id']} "
              f"fees_sum={ov['fees_sum']} fee_categories={len(ov['fee_categories'])} surgeries={len(ov['surgeries'])}")
        for r0 in nr["results"][:3]:
            print(f"    {r0['rule_id']} {r0['verdict']} hits={len(r0.get('hits', []))}")
    else:
        print("  (裸 list 或 None)：", nr if not isinstance(nr, list) else f"len={len(nr)}")

    r = c.get(f"/api/tasks/{task['id']}/source", headers=h)
    assert r.status_code == 200, f"/source 失败 {r.status_code}: {r.text[:300]}"
    src = r.json()
    print(f"source: notes={src['n_notes']} fees={src['n_fees']} labs={src['n_labs']} "
          f"exams={src['n_exams']} main_dx={src['main_diagnosis']}")
    print("✅ HTTP 契约冒烟通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
