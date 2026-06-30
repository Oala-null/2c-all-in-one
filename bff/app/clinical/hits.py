"""命中项目 / 锚点解析器（端口自 Javert `web.hit_resolver`，US-006/007）。

把一条审核结果的 evidence + tool_calls 解析成 HitItem[]（含跳转 anchor），一处喂两用：
  - 违规卡「命中项目」块：code_nat · name（drug 附限定）
  - 点命中跳原文：每条 HitItem 带 anchor 供前端原文面板定位高亮

纯函数、无 LLM/网络/写库。编码 join 该病人实际 fee 行（按名 stem 匹配）→ med_list_codg。
drug KB 限定富集（restriction/review_note）依赖 Javert drug_audit_kb，本期默认不接
（kb_drugs={} / drug_rule_type=None → 字段留空，结构完整），需要时再补 KB（见 prd OQ）。
"""
from __future__ import annotations

import json
import re
from typing import Any

import pandas as pd
from pydantic import BaseModel

from .fee_netting import fee_group_key, net_fee_items
from .textnorm import code_match, fee_clean, kb_codes, kb_entries, kb_stem

_MAX_ROWS_PER_HIT = 8


# ===== 模型 =====
class Anchor(BaseModel):
    """一条命中项目在原文（文书/费用/检验记录）里的定位锚点。"""

    tab: str  # "notes" | "fees" | "labs"
    subsection: str = ""
    query: str = ""
    char_start: int | None = None
    char_end: int | None = None
    unresolved: bool = False
    match_level: str = "tab"


class HitItem(BaseModel):
    """一条违规的命中项目（展示 + 跳转共用）。"""

    source: str  # "drug" | "fee" | "lab" | "exam" | "note"
    name: str
    code_nat: str = ""
    code_local: str = ""
    restriction: str = ""
    matched_fee_name: str = ""
    review_note: str = ""
    anchor: Anchor


# ===== source → kind / tab 归一 =====
def _classify_source(source: str) -> tuple[str, str] | None:
    s = (source or "").lower()
    if "etl" in s:
        return None
    if "drug" in s:
        return "drug", "fees"
    if "fee" in s:
        return "fee", "fees"
    if "lab" in s or "检验" in s or "化验" in s:
        return "lab", "labs"
    if "exam" in s or "检查" in s or "影像" in s:
        return "exam", "exams"
    if "note" in s or "diag" in s:
        return "note", "notes"
    return None


# ===== 编码富集：该病人 fee 行 stem 匹配 =====
def _clean_code(v: Any) -> str:
    s = "" if v is None else str(v).strip()
    return "" if s.lower() in ("nan", "none", "null") else s


def _fully_refunded_keys(df) -> set[str]:
    return {k for k, it in net_fee_items(df).items() if it.is_full_refund}


def _drug_fee_rows(df) -> list[tuple[str, str, str]]:
    has_nat = "med_list_codg" in df.columns
    has_local = "medins_list_codg" in df.columns
    full_refunded = _fully_refunded_keys(df)
    out: list[tuple[str, str, str]] = []
    for _, r in df.iterrows():
        raw = str(r.get("medins_list_name") or "").strip()
        if not raw or raw.lower() == "nan":
            continue
        code_nat = _clean_code(r.get("med_list_codg")) if has_nat else ""
        if fee_group_key(code_nat, raw) in full_refunded:
            continue
        out.append((raw, code_nat, _clean_code(r.get("medins_list_codg")) if has_local else ""))
    return out


def _dedup_rows(rows: list[dict[str, str]]) -> list[dict[str, str]]:
    seen: dict[tuple[str, str], dict[str, str]] = {}
    for d in rows:
        key = (d["fee_name"], d["code_nat"])
        if key not in seen:
            seen[key] = d
    return sorted(seen.values(), key=lambda d: (d["fee_name"], d["code_nat"]))[:_MAX_ROWS_PER_HIT]


def _match_fee_rows(
    name: str, fee_df: pd.DataFrame | None, *, is_drug: bool, kb_code_set: set[str] | None = None
) -> list[dict[str, str]]:
    if fee_df is None or len(fee_df) == 0 or "medins_list_name" not in fee_df.columns:
        return []
    all_rows = _drug_fee_rows(fee_df)

    if is_drug:
        codeset = set(kb_code_set or ())
        probe = kb_stem(name)
        if codeset:
            coded = [
                {"fee_name": n, "code_nat": cn, "code_local": cl}
                for n, cn, cl in all_rows if cn and code_match({cn}, codeset)
            ]
            if coded:
                return _dedup_rows(coded)
            if len(probe) < 2:
                return []
            fb = [
                {"fee_name": n, "code_nat": "", "code_local": "", "needs_review": "1"}
                for n, _cn, _cl in all_rows if probe in fee_clean(n)
            ]
            return _dedup_rows(fb)
        if len(probe) < 2:
            return []
        rows = [
            {"fee_name": n, "code_nat": cn, "code_local": cl}
            for n, cn, cl in all_rows if probe in fee_clean(n)
        ]
        return _dedup_rows(rows)

    target = fee_clean(name).strip()
    if len(target) < 2:
        return []
    rows = [
        {"fee_name": n, "code_nat": cn, "code_local": cl}
        for n, cn, cl in all_rows if (lambda rc: target in rc or rc in target)(fee_clean(n))
    ]
    return _dedup_rows(rows)


# ===== drug KB 限定富集（kb_drugs 空 → no-op）=====
def _lookup_kb_drug(generic_name: str, kb_drugs: dict[str, Any]) -> tuple[str, list[dict], list[str]]:
    val = kb_drugs.get(generic_name)
    if val is not None:
        return generic_name, kb_entries(val), kb_codes(val)
    probe = kb_stem(generic_name)
    if len(probe) >= 2:
        for g, v in kb_drugs.items():
            if probe == kb_stem(g) or probe in g:
                return g, kb_entries(v), kb_codes(v)
    return generic_name, [], []


def _enrich_restriction(
    generic_name: str, drug_rule_type: str | None, kb_drugs: dict[str, Any], matched_fee_name: str
) -> tuple[str, str]:
    if not drug_rule_type:
        return "", ""
    generic_name, entries, _codes = _lookup_kb_drug(generic_name, kb_drugs)
    if not entries:
        return "", ""
    basis = next((e.get("basis", "") for e in entries if e.get("rule_type") == drug_rule_type), "")
    if not basis:
        basis = entries[0].get("basis", "")
    review = ""
    if matched_fee_name and generic_name not in fee_clean(matched_fee_name):
        review = "按通用名匹配, 剂型/复方需复核"
    return basis, review


# ===== 通用占位 locator → 真实被查项名 =====
_GENERIC_MARKERS = (
    "费用明细", "药品类明细", "药品明细", "明细检索", "明细搜索",
    "费用检索", "费用搜索", "检验报告检索", "检验报告索引",
    "检查报告检索", "检查报告索引", "sy_检验", "sy_patient_examination",
)
_KEYWORD_ARG = re.compile(r"(?:item_keyword|keyword)\s*=\s*['\"“‘「『]?([^'\"“”‘’」』，,）)]{2,40})")
_QUOTE_PAIRS = re.compile(
    r"「([^」]{2,40})」|『([^』]{2,40})』|“([^”]{2,40})”|‘([^’]{2,40})’"
    r"|\"([^\"]{2,40})\"|'([^']{2,40})'"
)
_PAREN = re.compile(r"[(（]([^)）]{2,40})[)）]")


def _is_generic_locator(name: str) -> bool:
    n = (name or "").strip()
    if not n:
        return False
    if n.startswith("search_"):
        return True
    if n.endswith(("索引", "检索", "搜索")):
        return True
    if n in ("检验报告", "检查报告"):
        return True
    return any(mk in n for mk in _GENERIC_MARKERS)


def _extract_searched_term(locator: str, text: str, search_keywords: tuple = ()) -> str:
    for s in (locator, text):
        if not s:
            continue
        m = _KEYWORD_ARG.search(s)
        if m:
            return m.group(1).strip()
    for s in (text, locator):
        if not s:
            continue
        m = _QUOTE_PAIRS.search(s)
        if m:
            return next(g for g in m.groups() if g).strip()
    if locator:
        m = _PAREN.search(locator)
        if m:
            return m.group(1).strip()
    kws = [k for k in search_keywords if k and len(k) >= 2]
    if kws:
        return next((k for k in kws if text and k in text), kws[0])
    return ""


# ===== 锚点解析（D3 阶梯）=====
_QUOTED = re.compile(r"[「『]([^」』]{2,40})[」』]")
_CJK_RUN = re.compile(r"[一-鿿A-Za-z0-9]{2,}")


def _quoted_or_ngram(text: str) -> str:
    text = (text or "").strip().strip("·").strip()
    m = _QUOTED.search(text)
    if m:
        return m.group(1).strip()
    runs = _CJK_RUN.findall(text)
    return max(runs, key=len)[:24] if runs else ""


def _first_keyword_in_text(keywords: list[str], text: str) -> str:
    text = text or ""
    cands = [k for k in keywords if k and len(k) >= 2 and k in text]
    return max(cands, key=len) if cands else ""


def _resolve_note_anchor(
    locator: str, text: str, note_keywords: list[str], ev_anchor: dict | None = None
) -> Anchor:
    locator = (locator or "").strip()
    text = text or ""
    if ev_anchor and ev_anchor.get("query"):
        cs = ev_anchor.get("char_start")
        ce = ev_anchor.get("char_end")
        return Anchor(
            tab="notes", subsection=str(ev_anchor.get("subsection") or locator),
            query=str(ev_anchor.get("query")),
            char_start=cs if isinstance(cs, int) else None,
            char_end=ce if isinstance(ce, int) else None,
            match_level="evidence",
        )
    kw = _first_keyword_in_text(note_keywords, text)
    if kw:
        pos = text.find(kw)
        return Anchor(
            tab="notes", subsection=locator, query=kw,
            char_start=pos, char_end=pos + len(kw), match_level="keyword",
        )
    soft = _quoted_or_ngram(text)
    if locator:
        return Anchor(tab="notes", subsection=locator, query=soft, match_level="locator")
    if soft:
        return Anchor(tab="notes", subsection="", query=soft, match_level="text")
    return Anchor(tab="notes", subsection="", query="", unresolved=True, match_level="tab")


def _resolve_fee_anchor(matched_fee_name: str, hit_name: str = "") -> Anchor:
    q = (matched_fee_name or "").strip()
    if q:
        return Anchor(tab="fees", subsection="", query=q, match_level="keyword")
    name = (hit_name or "").strip()
    if name:
        return Anchor(tab="fees", subsection="", query=name, match_level="name")
    return Anchor(tab="fees", subsection="", query="", unresolved=True, match_level="tab")


# ===== 关键词收集 =====
def _collect_note_keywords(tool_calls: list[dict]) -> list[str]:
    out: list[str] = []
    for tc in tool_calls:
        if not isinstance(tc, dict):
            continue
        if "note" not in str(tc.get("tool_name") or "").lower():
            continue
        args = tc.get("arguments")
        if not isinstance(args, dict):
            continue
        for k in ("keyword", "section"):
            v = args.get(k)
            if v and isinstance(v, str):
                out.append(v.strip())
    return out


def _collect_search_keywords(tool_calls: list[dict]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for tc in tool_calls:
        if not isinstance(tc, dict):
            continue
        name = str(tc.get("tool_name") or "").lower()
        if not any(t in name for t in ("fee", "lab", "exam", "drug")):
            continue
        args = tc.get("arguments")
        if not isinstance(args, dict):
            continue
        for k in ("keyword", "item_keyword"):
            v = args.get(k)
            if v and isinstance(v, str):
                vv = v.strip()
                if vv and vv not in seen:
                    seen.add(vv)
                    out.append(vv)
    return out


# ===== 主入口 =====
def resolve_hits(
    evidence: list[dict] | None,
    tool_calls: list[dict] | None,
    fee_df: pd.DataFrame | None,
    *,
    drug_rule_type: str | None = None,
    kb_drugs: dict[str, Any] | None = None,
) -> list[HitItem]:
    """审核结果 evidence + tool_calls + 该病人 fee 行 → HitItem[]（含 anchor）。"""
    evidence = evidence if isinstance(evidence, list) else []
    tool_calls = tool_calls if isinstance(tool_calls, list) else []
    kb_drugs = kb_drugs or {}
    note_keywords = _collect_note_keywords(tool_calls)
    search_keywords = tuple(_collect_search_keywords(tool_calls))

    hits: list[HitItem] = []
    seen: set[tuple] = set()
    for ev in evidence:
        if not isinstance(ev, dict):
            continue
        kind_tab = _classify_source(str(ev.get("source") or ""))
        if kind_tab is None:
            continue
        kind = kind_tab[0]
        raw_locator = str(ev.get("locator") or "").strip()
        text = str(ev.get("text") or "")
        name = raw_locator or _quoted_or_ngram(text)
        if not name:
            continue
        if _is_generic_locator(name):
            real = _extract_searched_term(raw_locator, text, search_keywords)
            if real:
                name = real

        ev_anchor = ev.get("anchor") if isinstance(ev.get("anchor"), dict) else None
        if kind == "note":
            anchor = _resolve_note_anchor(raw_locator, text, note_keywords, ev_anchor)
            key = ("note", name, anchor.query)
            if key not in seen:
                seen.add(key)
                hits.append(HitItem(source="note", name=name, anchor=anchor))
            continue

        if kind in ("lab", "exam"):
            value = _quoted_or_ngram(text) or (text or "").strip()[:40]
            generic = _is_generic_locator(name)
            anchor = Anchor(
                tab="labs", subsection=raw_locator, query=("" if generic else name),
                unresolved=generic, match_level=("tab" if generic else "name"),
            )
            key = (kind, name, value)
            if key not in seen:
                seen.add(key)
                hits.append(HitItem(source=kind, name=name, matched_fee_name=value, anchor=anchor))
            continue

        # drug / fee — 按实际 fee 行出码
        kb_code_set = None
        if kind == "drug":
            _g, _ents, _codes = _lookup_kb_drug(name, kb_drugs)
            kb_code_set = set(_codes)
        rows = _match_fee_rows(name, fee_df, is_drug=(kind == "drug"), kb_code_set=kb_code_set)
        if not rows:
            restriction, review = (
                _enrich_restriction(name, drug_rule_type, kb_drugs, "")
                if kind == "drug" else ("", "")
            )
            anchor = _resolve_fee_anchor("", name)
            key = (kind, name, "", "")
            if key not in seen:
                seen.add(key)
                hits.append(HitItem(
                    source=kind, name=name, restriction=restriction,
                    review_note=review, anchor=anchor,
                ))
            continue
        for row in rows:
            restriction, review = (
                _enrich_restriction(name, drug_rule_type, kb_drugs, row["fee_name"])
                if kind == "drug" else ("", "")
            )
            if row.get("needs_review"):
                review = "无国家码匹配, 按通用名兜底, 需复核"
            anchor = _resolve_fee_anchor(row["fee_name"])
            key = (kind, name, row["code_nat"], row["fee_name"])
            if key not in seen:
                seen.add(key)
                hits.append(HitItem(
                    source=kind, name=name, code_nat=row["code_nat"], code_local=row["code_local"],
                    restriction=restriction, matched_fee_name=row["fee_name"],
                    review_note=review, anchor=anchor,
                ))
    return hits


# ===== 序列化（US-009 落库 anchors_json 用）=====
def hits_to_json(hits: list[HitItem]) -> str:
    return json.dumps([h.model_dump() for h in hits], ensure_ascii=False, sort_keys=True)


def hits_from_json(s: str | None) -> list[HitItem] | None:
    if not s:
        return None
    try:
        data = json.loads(s)
        if not isinstance(data, list):
            return None
        return [HitItem.model_validate(d) for d in data]
    except Exception:  # noqa: BLE001
        return None
