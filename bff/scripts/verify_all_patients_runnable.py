"""全量患者可跑性巡检（US-008）。

遍历 `/api/patients` × 引擎（javert / drg_reconfirm），逐个建任务、等终态，断言
「completed 且 native_result 非空」或记录失败原因，产出跑通率报告作为本特性验收闸。

前提：BFF 在线（--base，默认 127.0.0.1:8088）；要真跑实时还需对应引擎在线（离线引擎本脚本
直接标 skipped(引擎离线)，绝不 mock）。演示免单开时不消耗余额。

**无静默截断**：默认只抽样前 N 个患者（--limit，防一次性 6000+ 任务打爆引擎），
报告会明确打印「抽样 N / 全量 M」；要全量加 --all。

用法：
  uv run python scripts/verify_all_patients_runnable.py                       # 抽样前 20 患者
  uv run python scripts/verify_all_patients_runnable.py --limit 100
  uv run python scripts/verify_all_patients_runnable.py --all --timeout 300   # 全量（慢）
  uv run python scripts/verify_all_patients_runnable.py --engines javert      # 只测一个引擎
  uv run python scripts/verify_all_patients_runnable.py --base http://127.0.0.1:8088 \
      --username <u> --password <p>                                           # 用账号登录（否则注册临时号）
"""
from __future__ import annotations

import argparse
import time
from datetime import datetime
from pathlib import Path

import httpx

ENGINES = ["javert", "drg_reconfirm"]


def _auth_header(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def login_or_register(client: httpx.Client, username: str | None, password: str | None) -> str:
    if username and password:
        r = client.post("/api/auth/login", json={"username": username, "password": password})
        r.raise_for_status()
        return r.json()["token"]
    # 临时注册一个 saas 账户（演示免单开时不耗积分）
    stamp = datetime.now().strftime("%H%M%S")
    r = client.post("/api/auth/register", json={"phone": f"199{stamp}00", "name": "巡检", "org": "巡检", "role": "yljg"})
    r.raise_for_status()
    return r.json()["token"]


def javert_default_rules(client: httpx.Client, token: str) -> list[str]:
    r = client.get("/api/engines/javert/menu-schema", headers=_auth_header(token))
    r.raise_for_status()
    fields = r.json().get("fields", [])
    return [o["value"] for f in fields if f.get("type") == "rule_multiselect_tree"
            for g in f.get("groups", []) for o in g.get("options", [])]


def wait_terminal(client: httpx.Client, token: str, task_id: str, timeout: float) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        r = client.get(f"/api/tasks/{task_id}", headers=_auth_header(token))
        r.raise_for_status()
        t = r.json()
        if t["status"] in ("completed", "failed"):
            return t
        time.sleep(1.0)
    return {"status": "timeout", "error": f"超过 {timeout}s 未终态"}


def run_one(client: httpx.Client, token: str, patient_id: str, engine_id: str,
            rules: list[str], timeout: float) -> dict:
    config: dict = {"patient_id": patient_id}
    if engine_id == "javert":
        config["rules"] = rules
    try:
        r = client.post("/api/tasks", headers=_auth_header(token),
                        json={"engine_id": engine_id, "config": config})
    except httpx.HTTPError as exc:
        return {"ok": False, "label": f"❌ 建任务异常({exc})"}
    if r.status_code != 200:
        detail = ""
        try:
            detail = str(r.json().get("detail", ""))
        except Exception:  # noqa: BLE001
            detail = r.text[:80]
        return {"ok": False, "label": f"❌ 建任务 {r.status_code}({detail})"}
    task = r.json()
    if task["status"] not in ("completed", "failed"):
        task = wait_terminal(client, token, task["id"], timeout)
    status = task["status"]
    if status == "completed":
        has_native = bool(task.get("native_result"))
        src = "秒出" if task.get("source") == "assembled" else "实时"
        return {"ok": has_native, "label": f"{'✅' if has_native else '⚠️'} 完成·{src}{'' if has_native else '(native空)'}"}
    if status == "failed":
        return {"ok": False, "label": f"❌ 失败({(task.get('error') or '')[:60]})"}
    return {"ok": False, "label": f"⏱️ {task.get('error', '超时')}"}


def main() -> int:
    ap = argparse.ArgumentParser(description="全量患者可跑性巡检")
    ap.add_argument("--base", default="http://127.0.0.1:8088")
    ap.add_argument("--limit", type=int, default=20, help="抽样患者数（默认 20）")
    ap.add_argument("--all", action="store_true", help="全量（忽略 --limit）")
    ap.add_argument("--engines", default=",".join(ENGINES), help="逗号分隔引擎子集")
    ap.add_argument("--timeout", type=float, default=180.0, help="单任务等终态超时(秒)")
    ap.add_argument("--username")
    ap.add_argument("--password")
    ap.add_argument("--out", default=str(Path(__file__).parent / "out" / "runnable_report.md"))
    args = ap.parse_args()

    engines = [e for e in args.engines.split(",") if e in ENGINES]
    client = httpx.Client(base_url=args.base, trust_env=False, timeout=30.0)

    token = login_or_register(client, args.username, args.password)
    health = client.get("/api/engines/health", headers=_auth_header(token)).json()
    rules = javert_default_rules(client, token) if "javert" in engines else []

    patients = client.get("/api/patients", headers=_auth_header(token)).json()
    total = len(patients)
    sample = patients if args.all else patients[: args.limit]

    lines: list[str] = []

    def emit(s: str = "") -> None:
        print(s)
        lines.append(s)

    emit("=" * 72)
    emit(f"全量患者可跑性巡检  base={args.base}")
    emit(f"患者总数 {total}，本次{'全量' if args.all else '抽样'} {len(sample)}  ·  引擎 {engines}")
    for eid in engines:
        h = health.get(eid, {})
        emit(f"  引擎 {eid}: {'在线' if h.get('online') else '离线'}（延迟 {h.get('latency_ms')}ms）")
    if "javert" in engines:
        emit(f"  javert 默认规则集 {len(rules)} 条: {rules}")
    if "javert" in engines and not rules:
        emit("  ⚠️ javert 菜单 0 规则 → 跳过 javert（需先 seed/curate 菜单）")
    emit("=" * 72)

    stats: dict[str, dict[str, int]] = {e: {"ok": 0, "bad": 0, "skip": 0} for e in engines}
    rows: list[str] = []
    for p in sample:
        pid = p["patient_id"]
        cells = []
        for eid in engines:
            offline = eid in health and not health[eid].get("online", False)
            javert_norules = eid == "javert" and not rules
            data_runnable = eid in p.get("runnable_engines", [])
            if offline:
                stats[eid]["skip"] += 1
                cells.append("skip(引擎离线)")
            elif javert_norules:
                stats[eid]["skip"] += 1
                cells.append("skip(无规则)")
            elif not data_runnable:
                stats[eid]["skip"] += 1
                cells.append("skip(无对应数据)")
            else:
                res = run_one(client, token, pid, eid, rules, args.timeout)
                stats[eid]["ok" if res["ok"] else "bad"] += 1
                cells.append(res["label"])
        rows.append(f"{pid:14s} | " + " | ".join(cells))

    emit("")
    emit(f"{'患者':14s} | " + " | ".join(engines))
    emit("-" * 72)
    for r in rows:
        emit(r)
    emit("-" * 72)
    for eid in engines:
        s = stats[eid]
        attempted = s["ok"] + s["bad"]
        rate = f"{s['ok'] / attempted * 100:.1f}%" if attempted else "—（全 skip）"
        emit(f"引擎 {eid}: 跑通 {s['ok']}/{attempted}  跑通率 {rate}  (跳过 {s['skip']})")

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    out.write_text(f"# 全量患者可跑性巡检报告\n\n_生成于 {stamp}_\n\n```\n" + "\n".join(lines) + "\n```\n", encoding="utf-8")
    emit("")
    emit(f"📦 报告已写出: {out}")

    # 退出码：有尝试且全部跑通 → 0；有失败 → 1；全 skip（引擎全离线）→ 2
    any_attempt = any(stats[e]["ok"] + stats[e]["bad"] > 0 for e in engines)
    any_bad = any(stats[e]["bad"] > 0 for e in engines)
    return 0 if (any_attempt and not any_bad) else (2 if not any_attempt else 1)


if __name__ == "__main__":
    raise SystemExit(main())
