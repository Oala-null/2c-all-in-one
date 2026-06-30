"""病案概览组装（端口自 Javert `web.patient_overview`）。

US-004：基本信息 + 入出院/住院天数 + 科室/医师 Top + 主诊/其他/术后诊断 + 手术 + 病理。
US-005：在 build_overview 追加费用结构（类别拆分/费用Top15/药品Top8/文书阶段）。

数据来自 app.clinical（loader 文书/费用、case_home 首页诊断/手术）；
2c 无 onboarding，故 stored_spokes 恒为空、不做 data_import overlay。
"""
from __future__ import annotations

import logging
import re
from collections import defaultdict
from datetime import datetime
from typing import Any

from . import case_home
from .fee_netting import fee_group_key, net_fee_items
from .loader import get_clinical_loader

logger = logging.getLogger("bff.clinical.overview")

# 病例特点开头模式："X，女，45岁" / "患者 女，36岁"
_SEX_AGE_PATTERN = re.compile(r"[，, \t]\s*([男女])\s*[，, \t]\s*(\d{1,3})\s*岁")

# 子阶段名 → 概览字段
_KEY_NOTES = {
    "主诉": "chief_complaint",
    "现病史": "history",
    "既往史": "past_history",
    "性别": "gender",
    "年龄": "age",
    "婚姻": "marital",
    "拟施手术名称": "planned_surgery",
    "拟定手术名称": "planned_surgery2",
    "手术名称": "actual_surgery",
    "术后诊断": "post_dx",
    "病理诊断": "pathology",
    "麻醉方法": "anesthesia_method",
    "麻醉分级（ASA分级）": "asa",
}

_DX_SUBS = ("出院诊断", "入院诊断", "临床诊断", "主要诊断", "其他诊断", "术后诊断")

_CAT_ITEMS_TOP_N = 50


def _safe_float(v) -> float:
    try:
        return float(v)
    except (ValueError, TypeError):
        return 0.0


def _extract_from_notes_df(df) -> dict[str, Any]:
    """notes_df → diagnoses / fields / notes_stages / notes_total。"""
    out: dict[str, Any] = {
        "diagnoses": defaultdict(list),
        "fields": {},
        "notes_stages": defaultdict(int),
        "notes_total": 0,
    }
    if df is None or len(df) == 0:
        return {k: (dict(v) if isinstance(v, defaultdict) else v) for k, v in out.items()}
    for _, r in df.iterrows():
        out["notes_total"] += 1
        stage = str(r.get("阶段", "") or "")
        sub = str(r.get("子阶段", "") or "")
        content = str(r.get("内容", "") or "").strip()
        out["notes_stages"][stage] += 1
        if sub in _DX_SUBS:
            out["diagnoses"][sub].append(content[:400])
        if sub in _KEY_NOTES:
            fk = _KEY_NOTES[sub]
            if fk not in out["fields"] or len(content) > len(out["fields"].get(fk, "")):
                out["fields"][fk] = content[:800]
        if ("gender" not in out["fields"] or "age" not in out["fields"]) and content:
            head = content[:300]
            if "某某" not in head:
                m = _SEX_AGE_PATTERN.search(head)
                if m:
                    out["fields"].setdefault("gender", m.group(1))
                    out["fields"].setdefault("age", m.group(2) + "岁")
    out["diagnoses"] = dict(out["diagnoses"])
    out["notes_stages"] = dict(out["notes_stages"])
    return out


def _extract_from_fees_df(df) -> dict[str, Any]:
    """fees_df → fees_count/fees_sum/dates/departments/doctors/fee_items/fee_categories/drugs。"""
    out: dict[str, Any] = {
        "fees_count": 0,
        "fees_sum": 0.0,
        "dates": [],
        "departments": defaultdict(int),
        "doctors": defaultdict(int),
        "fee_items": defaultdict(lambda: {"cnt": 0.0, "sum": 0.0, "unit_prices": set()}),
        "drugs_materials": defaultdict(lambda: {"cnt": 0.0, "sum": 0.0, "spec": ""}),
        "fee_categories": defaultdict(
            lambda: {
                "cnt": 0,
                "sum": 0.0,
                "items": defaultdict(
                    lambda: {
                        "name": "", "code_nat": "", "code_local": "",
                        "cnt": 0.0, "sum": 0.0, "refund_count": 0,
                    }
                ),
            }
        ),
    }
    if df is None or len(df) == 0:
        return out

    net_items = net_fee_items(df)
    full_refunded = {k for k, it in net_items.items() if it.is_full_refund}

    def _clean(v) -> str:
        s = "" if v is None else str(v).strip()
        return "" if s.lower() in ("nan", "none", "null", "") else s

    for _, r in df.iterrows():
        out["fees_count"] += 1
        amt = _safe_float(r.get("det_item_fee_sumamt"))
        cnt = _safe_float(r.get("cnt"))
        pric = _safe_float(r.get("pric"))
        out["fees_sum"] += amt

        ts = str(r.get("fee_ocur_time", "") or "").split()[0] if r.get("fee_ocur_time") else ""
        if ts:
            for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%Y/%m/%d", "%m/%d/%Y"):
                try:
                    out["dates"].append(datetime.strptime(ts, fmt))
                    break
                except ValueError:
                    continue

        dn = _clean(r.get("acord_dept_name")) or _clean(r.get("bilg_dept_name"))
        if dn:
            out["departments"][dn] += 1
        dr = _clean(r.get("orders_dr_name")) or _clean(r.get("bilg_dr_name"))
        if dr:
            out["doctors"][dr] += 1

        item_name = str(r.get("medins_list_name", "") or "").strip()
        prod_name = str(r.get("prodname", "") or "").strip()
        spec = str(r.get("spec", "") or "").strip()
        cat = str(r.get("medins_chrgitm_type", "") or "").strip() or "(未分类)"

        gkey = fee_group_key(str(r.get("med_list_codg", "") or "").strip(), item_name)
        if gkey in full_refunded:
            continue

        key = (item_name or prod_name or "(未命名)", spec or "-")
        out["fee_items"][key]["cnt"] += cnt
        out["fee_items"][key]["sum"] += amt
        if pric > 0:
            out["fee_items"][key]["unit_prices"].add(pric)

        if prod_name and prod_name != item_name:
            dkey = (prod_name, spec)
            out["drugs_materials"][dkey]["cnt"] += cnt
            out["drugs_materials"][dkey]["sum"] += amt
            out["drugs_materials"][dkey]["spec"] = spec

        catobj = out["fee_categories"][cat]
        catobj["cnt"] += 1
        catobj["sum"] += amt
        code_nat = str(r.get("med_list_codg", "") or "").strip()
        code_local = str(r.get("medins_list_codg", "") or "").strip()
        disp_name = item_name or prod_name or "(未命名)"
        it = catobj["items"][(disp_name, code_nat)]
        it["name"] = disp_name
        it["code_nat"] = "" if code_nat.lower() == "nan" else code_nat
        it["code_local"] = "" if code_local.lower() == "nan" else code_local
        it["cnt"] += cnt
        it["sum"] += amt
        netit = net_items.get(gkey)
        if netit is not None:
            it["refund_count"] = netit.refund_count

    return out


def _fee_structure(fee_b: dict[str, Any]) -> dict[str, Any]:
    """费用结构（US-005）：费用Top15 / 药品Top8 / 类别拆分含明细。"""
    fees_sum = fee_b["fees_sum"]

    fee_items_sorted = sorted(fee_b["fee_items"].items(), key=lambda kv: -kv[1]["sum"])[:15]
    fee_items_display = []
    for (name, spec), v in fee_items_sorted:
        prices = sorted(v["unit_prices"]) if v["unit_prices"] else [0.0]
        price_range = (
            f"¥{prices[0]:,.2f}" if len(prices) == 1
            else f"¥{prices[0]:,.2f}—{prices[-1]:,.2f}"
        )
        fee_items_display.append({
            "name": name, "spec": spec, "cnt": v["cnt"], "price_range": price_range,
            "sum": v["sum"], "pct": (v["sum"] / fees_sum * 100.0) if fees_sum else 0.0,
        })

    drugs_sorted = sorted(fee_b["drugs_materials"].items(), key=lambda kv: -kv[1]["sum"])[:8]
    drugs_display = [
        {"name": name, "spec": spec, "cnt": v["cnt"], "sum": v["sum"]}
        for (name, spec), v in drugs_sorted
    ]

    fee_cats_sorted = sorted(fee_b["fee_categories"].items(), key=lambda kv: -kv[1]["sum"])
    cat_max = max((v["sum"] for _, v in fee_cats_sorted), default=1.0)
    fee_cats_display = []
    for label, v in fee_cats_sorted:
        items_sorted = sorted(v["items"].values(), key=lambda x: -x["sum"])
        items_display = [
            {
                "name": it["name"], "code_nat": it["code_nat"], "code_local": it["code_local"],
                "cnt": it["cnt"], "sum": it["sum"], "refund_count": it.get("refund_count", 0),
            }
            for it in items_sorted[:_CAT_ITEMS_TOP_N]
        ]
        fee_cats_display.append({
            "label": label, "cnt": v["cnt"], "sum": v["sum"],
            "pct": (v["sum"] / fees_sum * 100.0) if fees_sum else 0.0,
            "bar_pct": (v["sum"] / cat_max * 100.0) if cat_max else 0.0,
            "items": items_display, "items_total": len(items_sorted),
            "items_truncated": len(items_sorted) > _CAT_ITEMS_TOP_N,
        })

    return {
        "fee_items": fee_items_display,
        "drugs": drugs_display,
        "fee_categories": fee_cats_display,
    }


def build_overview(patient_id: str) -> dict[str, Any]:
    """单患者概览 dict（直接喂前端）。文书/费用空 → 各块安全降级。"""
    loader = get_clinical_loader()
    notes_df = loader.get_notes(patient_id)
    fees_df = loader.get_fees(patient_id)

    note_b = _extract_from_notes_df(notes_df)
    fee_b = _extract_from_fees_df(fees_df)

    dates = sorted(fee_b["dates"])
    admit_date = dates[0].strftime("%Y-%m-%d") if dates else "—"
    discharge_date = dates[-1].strftime("%Y-%m-%d") if dates else "—"
    los_days = (dates[-1] - dates[0]).days + 1 if dates else 0

    zd = case_home.get_patient_diagnosis(patient_id)
    ss = case_home.get_patient_surgeries(patient_id)
    diags = note_b["diagnoses"]
    fields = note_b["fields"]

    if zd["main"]:
        m = zd["main"][0]
        primary_dx = f"{m['name']} ({m['code']})" if m["code"] else m["name"]
        primary_source = "病案首页 shi_zd"
    else:
        cand = (diags.get("出院诊断") or diags.get("主要诊断")
                or diags.get("入院诊断") or diags.get("临床诊断") or [])
        primary_dx = cand[0] if cand else "(无)"
        primary_source = "病历文书 (无首页 ground truth)"

    other_dx = (
        [f"{o['name']} ({o['code']})" if o["code"] else o["name"] for o in zd["others"][:10]]
        if zd["others"] else diags.get("其他诊断", [])[:10]
    )
    post_dx = diags.get("术后诊断", [])[:5]

    top_depts = sorted(fee_b["departments"].items(), key=lambda kv: -kv[1])[:5]
    top_drs = sorted(fee_b["doctors"].items(), key=lambda kv: -kv[1])[:5]
    top_stages = sorted(note_b["notes_stages"].items(), key=lambda kv: -kv[1])[:8]

    overview = {
        "patient_id": patient_id,
        "admit_date": admit_date,
        "discharge_date": discharge_date,
        "los_days": los_days,
        "notes_total": note_b["notes_total"],
        "fees_count": fee_b["fees_count"],
        "fees_sum": fee_b["fees_sum"],
        "gender": fields.get("gender", ""),
        "age": fields.get("age", ""),
        "anesthesia": fields.get("anesthesia_method", ""),
        "asa": fields.get("asa", ""),
        "pathology": fields.get("pathology", ""),
        "actual_surgery": (fields.get("actual_surgery", "")
                           or fields.get("planned_surgery", "")
                           or fields.get("planned_surgery2", "")),
        "top_depts": top_depts,
        "top_drs": top_drs,
        "primary_dx": primary_dx,
        "primary_source": primary_source,
        "other_dx": other_dx,
        "post_dx": post_dx,
        "surgeries": ss,
    }
    # US-005：费用结构 + 文书阶段（追加进同一 dict；2c 无 onboarding → stored_spokes 空）
    overview.update(_fee_structure(fee_b))
    overview["top_stages"] = top_stages
    overview["stored_spokes"] = []
    return overview
