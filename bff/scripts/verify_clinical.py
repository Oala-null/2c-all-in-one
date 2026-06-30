"""真请求验证：用真实本地 CSV 切一个病人的 文书/费用（US-001）。

跑法（在 bff/ 目录）：
  BFF_CLINICAL_DATA_DIR=/Users/shane/26er/Javert/data PYTHONPATH=. uv run python scripts/verify_clinical.py J66252
"""
from __future__ import annotations

import sys

from app.clinical.case_home import get_patient_diagnosis, get_patient_surgeries
from app.clinical.lab_exam import get_exam_loader, get_lab_loader
from app.clinical.loader import get_clinical_loader
from app.clinical.overview import build_overview


def main() -> int:
    patient = sys.argv[1] if len(sys.argv) > 1 else "J66252"
    loader = get_clinical_loader()
    notes = loader.get_notes(patient)
    fees = loader.get_fees(patient)
    print(f"== {patient} ==")
    print(f"文书 notes: {len(notes)} 行")
    if len(notes):
        r = notes.iloc[0]
        print(f"  样例: [{r.get('阶段','')}/{r.get('子阶段','')}] {str(r.get('内容',''))[:40]}")
    print(f"费用 fees : {len(fees)} 行")
    if len(fees):
        r = fees.iloc[0]
        print(f"  样例: {r.get('medins_list_name','')} | bah={r.get('bah','')}")

    # US-002 检验/检查（大文件，首次构建索引较慢）
    labs = get_lab_loader().get_lab_results(patient)
    exams = get_exam_loader().get_examinations(patient)
    print(f"检验 lab  : {len(labs)} 行")
    if labs:
        r = labs[0]
        print(f"  样例: {r.get('rpt_itemname','')}={r.get('result','')}{r.get('result_unit','')} ({r.get('report_dt','')})")
    print(f"检查 exam : {len(exams)} 行")
    if exams:
        r = exams[0]
        print(f"  样例: [{r.get('checkType','')}] {r.get('checkItemName','')} → {str(r.get('checkConclusion',''))[:30]}")

    # US-003 病案首页 诊断/手术
    dx = get_patient_diagnosis(patient)
    surg = get_patient_surgeries(patient)
    main_dx = dx["main"][0]["name"] if dx["main"] else "—"
    print(f"诊断 dx   : 主 {len(dx['main'])} / 其他 {len(dx['others'])}  主诊={main_dx}")
    print(f"手术 surg : {len(surg)} 台")
    if surg:
        s = surg[0]
        print(f"  样例: {'主' if s['main'] else '次'} {s['name']} | ICD9={s['code']}/{s['hi_code']} | {s['date']}")

    # US-004/005 概览组装
    ov = build_overview(patient)
    print("概览 overview（US-004/005）:")
    print(f"  {ov['gender'] or '—'} {ov['age'] or '—'} · 住院 {ov['los_days']}天 "
          f"({ov['admit_date']}→{ov['discharge_date']}) · 费用合计 ¥{ov['fees_sum']:,.2f}")
    print(f"  主诊={ov['primary_dx']}（来源 {ov['primary_source']}）· 其他诊断 {len(ov['other_dx'])}")
    print(f"  手术 {len(ov['surgeries'])} · 费用类别 {len(ov['fee_categories'])} · "
          f"费用Top {len(ov['fee_items'])} · 药品 {len(ov['drugs'])} · 文书阶段 {len(ov['top_stages'])}")
    if ov["fee_categories"]:
        c = ov["fee_categories"][0]
        print(f"  最大类别: {c['label']} ¥{c['sum']:,.2f} ({c['pct']:.1f}%) · 明细 {len(c['items'])} 项")

    # US-006/007 命中项目解析（用真实 fee 行匹配一条合成 evidence）
    from app.clinical.hits import resolve_hits
    if len(fees):
        real_name = str(fees.iloc[0].get("medins_list_name", "")).strip()
        ev = [{"source": "search_fees", "locator": real_name, "text": f"查到 {real_name}"}]
        hh = resolve_hits(ev, [], fees)
        print("命中项目 hits（US-006/007）:")
        if hh:
            h = hh[0]
            print(f"  {h.source} | {h.name} | 码 {h.code_nat or '—'}/{h.code_local or '—'} "
                  f"| anchor tab={h.anchor.tab} query={h.anchor.query} lvl={h.anchor.match_level}")
        else:
            print("  ❌ 未解析出 hit")

    # US-008 原文对照组装
    from app.clinical.source import build_source
    src = build_source(patient, use_cache=False)
    buckets: dict[str, int] = {}
    for n in src["notes"]:
        buckets[n["bucket"]] = buckets.get(n["bucket"], 0) + 1
    print("原文 source（US-008）:")
    print(f"  notes={src['n_notes']} fees={src['n_fees']} labs={src['n_labs']} exams={src['n_exams']} · 主诊={src['main_diagnosis']}")
    print(f"  文书分桶: {buckets}")

    # US-009 任务结果富集 {results(含 hits), overview}
    from app.clinical.enrich import enrich_javert_native
    if len(fees):
        real_name = str(fees.iloc[0].get("medins_list_name", "")).strip()
        synth = [{"rule_id": "RDEMO", "verdict": "VIOLATION",
                  "evidence": [{"source": "search_fees", "locator": real_name, "text": f"查到 {real_name}"}],
                  "tool_calls": []}]
        nat = enrich_javert_native(synth, patient)
        keys = sorted(nat.keys())
        nhits = len(nat["results"][0].get("hits", []))
        print("结果富集 native（US-009）:")
        print(f"  keys={keys} · results[0].hits={nhits} · overview.patient_id={nat['overview'].get('patient_id')}")

    ok = len(notes) > 0 and len(fees) > 0
    print("结果:", "✅ 文书+费用非空，US-001 通过" if ok else "❌ 空，请检查数据/键映射")
    print("       检验/检查（US-002）:", f"lab={len(labs)} exam={len(exams)}")
    print("       病案首页（US-003）:", f"主诊={main_dx} 手术={len(surg)}")
    print("       概览（US-004/005）:", f"类别={len(ov['fee_categories'])} Top费用={len(ov['fee_items'])}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
