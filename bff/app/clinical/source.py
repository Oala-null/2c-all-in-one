"""原文对照数据组装（US-008）—— 文书(分桶)/费用/检验/检查。

端口自 Javert routes_workbench 的 /api/patient/{id}/raw 序列化 + doc_order.bucket_of。
文书中文列 → 友好英文 key，按 (bucket_order, 事件时间) 排序；费用/检验/检查格式化。
进程内短 TTL 缓存（数据文件静态，仅避免每次重切大表）。
"""
from __future__ import annotations

import time
from datetime import datetime
from typing import Any

from . import case_home
from .lab_exam import get_exam_loader, get_lab_loader
from .loader import get_clinical_loader

# ===== 文书临床序分桶（端口 doc_order）=====
_LADDER: list[tuple[str, int, tuple[str, ...]]] = [
    ("病案首页", 1, ("病案首页", "康复病例首页")),
    ("入院记录", 2, ("入院记录", "入出院记录")),
    ("出院小结", 6, ("出院小结", "出院记录", "死亡", "疾病证明")),
    ("知情书", 5, (
        "同意书", "告知书", "知情", "志愿书", "委托书", "证明书",
        "核查", "风险评估", "评估单", "评估表", "申请报告", "通知书", "谈话记录",
    )),
    ("手术记录", 4, ("手术记录", "操作记录", "PICC")),
    ("病程记录", 3, (
        "查房", "病程", "讨论", "小结", "术后", "术前", "疑难病例",
        "Tumor Board", "多学科", "危急值", "化疗病程", "输血", "转入", "转出",
        "评估记录", "阶段小结", "会诊", "抢救",
    )),
]
_OTHER = ("其他", 99)


def bucket_of(stage: str | None) -> tuple[str, int]:
    """阶段 → (桶名, 显示序)；未命中 → ('其他', 99)，永不丢行。"""
    s = (stage or "").strip()
    if s:
        for name, order, keywords in _LADDER:
            for kw in keywords:
                if kw in s:
                    return name, order
    return _OTHER


# ===== 日期格式化 =====
_FEE_DATE_FMTS = ("%d/%m/%Y", "%Y-%m-%d", "%Y/%m/%d", "%m/%d/%Y")


def _fmt_fee_date(raw: str) -> str:
    head = (raw or "").strip().split()[0] if (raw or "").strip() else ""
    if not head:
        return ""
    for fmt in _FEE_DATE_FMTS:
        try:
            return datetime.strptime(head, fmt).strftime("%Y/%m/%d")
        except ValueError:
            continue
    return head


# ===== 各块序列化 =====
def _notes_to_list(notes_df) -> list[dict]:
    if notes_df is None or len(notes_df) == 0:
        return []
    col_map = {"阶段": "section", "子阶段": "subsection", "内容": "content",
               "事件时间": "ts", "来源文件": "source"}
    present = {zh: en for zh, en in col_map.items() if zh in notes_df.columns}
    if not present:
        return []
    slim = notes_df[list(present.keys())].fillna("").astype(str).rename(columns=present)
    records = slim.to_dict("records")
    for rec in records:
        name, order = bucket_of(rec.get("section", ""))
        rec["bucket"] = name
        rec["bucket_order"] = order
    records.sort(key=lambda r: (r["bucket_order"], r.get("ts", "")))
    return records


def _fees_to_list(fees_df) -> list[dict]:
    if fees_df is None or len(fees_df) == 0:
        return []
    keep = [c for c in (
        "medins_list_name", "spec", "cnt", "pric",
        "det_item_fee_sumamt", "medins_chrgitm_type", "fee_ocur_time",
    ) if c in fees_df.columns]
    records = fees_df[keep].fillna("").astype(str).to_dict("records")
    for rec in records:
        rec["fee_date"] = _fmt_fee_date(rec.get("fee_ocur_time", ""))
    return records


def _labs_to_list(patient_id: str) -> list[dict]:
    try:
        rows = get_lab_loader().get_lab_results(patient_id)
    except Exception:  # noqa: BLE001
        return []
    return [{
        "date": _fmt_fee_date(r.get("report_dt") or ""),
        "item": r.get("rpt_itemname") or r.get("rpt_itemcode") or "",
        "inspection": r.get("inspectionName") or "",
        "result": r.get("result") or "",
        "unit": r.get("result_unit") or "",
        "ref": r.get("result_ref") or "",
        "flag": r.get("result_flag") or "",
        "department": r.get("department") or "",
    } for r in rows]


def _exams_to_list(patient_id: str) -> list[dict]:
    try:
        rows = get_exam_loader().get_examinations(patient_id)
    except Exception:  # noqa: BLE001
        return []
    return [{
        "date": _fmt_fee_date(r.get("reportDate") or r.get("checkDate") or ""),
        "check_type": r.get("checkType") or "",
        "item": r.get("checkItemName") or "",
        "conclusion": r.get("checkConclusion") or "",
        "describe": r.get("checkDescribe") or "",
        "department": r.get("department") or "",
    } for r in rows]


def _main_diagnosis(patient_id: str) -> str | None:
    dx = case_home.get_patient_diagnosis(patient_id)
    if dx["main"]:
        m = dx["main"][0]
        return f"{m['name']} ({m['code']})" if m.get("code") else m["name"]
    return None


# ===== 短 TTL 缓存 + 主入口 =====
_CACHE_TTL = 300.0
_cache: dict[str, tuple[float, dict[str, Any]]] = {}


def build_source(patient_id: str, *, use_cache: bool = True) -> dict[str, Any]:
    """该病人原文对照数据（文书分桶 + 费用 + 检验 + 检查）。空数据 → 各块空列表。"""
    pid = patient_id.strip()
    if use_cache:
        hit = _cache.get(pid)
        if hit and (time.monotonic() - hit[0]) < _CACHE_TTL:
            return hit[1]

    loader = get_clinical_loader()
    notes = _notes_to_list(loader.get_notes(pid))
    fees = _fees_to_list(loader.get_fees(pid))
    labs = _labs_to_list(pid)
    exams = _exams_to_list(pid)
    payload = {
        "patient_id": pid,
        "main_diagnosis": _main_diagnosis(pid),
        "fees": fees,
        "notes": notes,
        "labs": labs,
        "exams": exams,
        "n_fees": len(fees),
        "n_notes": len(notes),
        "n_labs": len(labs),
        "n_exams": len(exams),
    }
    if use_cache:
        _cache[pid] = (time.monotonic(), payload)
    return payload
