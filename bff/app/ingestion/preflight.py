# -*- coding: utf-8 -*-
"""preflight — 连接预检（设计 D4/D6，纯计算不调 LLM）。

从 Javert onboarding/join_preflight.py 移植（PRD US-007）。
判据 = "两个 getter 都能解析得出同一 patient_id" 而非键集合相等（设计 D4）：
compound 包含匹配 vs bare 精确相等，形态差会骗过集合相等，故逐 id 实际跑 getter 语义验证。

结论三态：🟢 green 可靠 / 🟡 yellow 部分匹配可继续 / 🔴 red 键几乎不交（挡住）。
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from app.ingestion.etl import SpokeResult
from app.ingestion.manifest_loader import Manifest, Spoke
from app.ingestion.profiler import detect_date_format, normalize_date_series

GREEN_THRESHOLD = 0.9   # ≥ → 🟢
RED_THRESHOLD = 0.1     # < → 🔴（其间为 🟡）

_VERDICT_META = {
    "green": ("🟢", "可靠"),
    "yellow": ("🟡", "部分匹配可继续"),
    "red": ("🔴", "键几乎不交"),
}


def _verdict_of(coverage: float) -> str:
    if coverage >= GREEN_THRESHOLD:
        return "green"
    if coverage < RED_THRESHOLD:
        return "red"
    return "yellow"


def extract_bare_ids(df: pd.DataFrame, spoke: Spoke) -> list[str]:
    """从 spoke 输出表抽裸号（compound 取末段，bare 直接取）。"""
    col = spoke.id_column
    if not col or col not in df.columns:
        return []
    vals = [str(v).strip() for v in df[col].tolist() if str(v).strip()]
    if spoke.id_form == "compound":
        out = [v.split("-")[-1].strip() for v in vals]
    else:
        out = vals
    seen: set[str] = set()
    return [x for x in out if x and not (x in seen or seen.add(x))]


def id_hits(df: pd.DataFrame, spoke: Spoke, pid: str) -> bool:
    """按目标 getter 语义判 pid 在该表是否解析得出非空（设计 D4）。"""
    col = spoke.id_column
    if not col or col not in df.columns:
        return False
    series = df[col].astype(str)
    if spoke.id_form == "compound":
        return bool(series.str.contains(pid, na=False, regex=False).any())
    return bool((series.str.strip() == pid).any())


@dataclass
class KeyPreflight:
    primary: str
    coverage: float
    total: int
    hit: int
    misses: list[str]
    per_spoke: dict[str, float]
    verdict: str

    @property
    def emoji(self) -> str:
        return _VERDICT_META[self.verdict][0]

    @property
    def label(self) -> str:
        return _VERDICT_META[self.verdict][1]


def preflight_keys(spokes: list[SpokeResult], spoke_meta: dict[str, Spoke],
                   primary: str = "fees") -> KeyPreflight | None:
    """以 primary spoke 的裸号为候选，验证它们在其余 tabular spoke 都解析得出。

    返回 None 表示不足两张表无法预检。
    """
    present = {s.key: s for s in spokes}
    if primary not in present:
        if not spokes:
            return None
        primary = spokes[0].key
    others = [s for s in spokes if s.key != primary]
    if not others:
        return None

    cand = extract_bare_ids(present[primary].df, spoke_meta[primary])
    if not cand:
        return KeyPreflight(primary, 0.0, 0, 0, [], {}, "red")

    per_spoke: dict[str, float] = {}
    for s in others:
        meta = spoke_meta[s.key]
        hits = sum(1 for pid in cand if id_hits(s.df, meta, pid))
        per_spoke[s.key] = hits / len(cand)

    misses: list[str] = []
    full_hit = 0
    for pid in cand:
        if all(id_hits(s.df, spoke_meta[s.key], pid) for s in others):
            full_hit += 1
        else:
            misses.append(pid)
    coverage = full_hit / len(cand)
    return KeyPreflight(
        primary=primary, coverage=coverage, total=len(cand), hit=full_hit,
        misses=misses[:50], per_spoke=per_spoke, verdict=_verdict_of(coverage),
    )


@dataclass
class TimeWindowPreflight:
    checked: int
    in_window: int
    out_window: int
    out_rate: float
    verdict: str
    note: str = ""

    @property
    def emoji(self) -> str:
        return _VERDICT_META[self.verdict][0]


def preflight_time_window(window_series: pd.Series, event_series: pd.Series,
                          window_label: str = "住院期", event_label: str = "记录") -> TimeWindowPreflight:
    """时间窗口重叠：event 日期落在 window [min,max] 内的比例。"""
    wprof = detect_date_format(window_series.tolist())
    eprof = detect_date_format(event_series.tolist())
    if not wprof.can_time_window or not eprof.can_time_window:
        return TimeWindowPreflight(0, 0, 0, 0.0, "yellow",
                                   note=f"{event_label}或{window_label}列无日期分量, 跳过时间窗口分析")
    w = pd.to_datetime(normalize_date_series(window_series, wprof), errors="coerce").dropna()
    e = pd.to_datetime(normalize_date_series(event_series, eprof), errors="coerce").dropna()
    if w.empty or e.empty:
        return TimeWindowPreflight(0, 0, 0, 0.0, "yellow", note="窗口或事件日期为空, 无法判定")
    lo, hi = w.min(), w.max()
    inside = int(((e >= lo) & (e <= hi)).sum())
    total = len(e)
    out = total - inside
    out_rate = out / total
    verdict = "green" if out_rate <= RED_THRESHOLD else "yellow"
    note = ""
    if out_rate > RED_THRESHOLD:
        note = f"{out_rate*100:.0f}% {event_label}落在{window_label}外, 可加日期窗口过滤"
    return TimeWindowPreflight(total, inside, out, out_rate, verdict, note)


def _primary_date_col(spoke: Spoke) -> str | None:
    for f in spoke.fields:
        if f.is_date and f.targets:
            return f.targets[0]
    return None


def preflight_time_windows(spokes: list[SpokeResult], spoke_meta: dict[str, Spoke]) -> list[dict]:
    """对时间敏感 spoke（化验/检查/手术）相对住院期（费用日期区间）算时间窗口重叠。"""
    present = {s.key: s for s in spokes}
    if "fees" not in present:
        return []
    wcol = _primary_date_col(spoke_meta["fees"])
    fees_df = present["fees"].df
    if not wcol or wcol not in fees_df.columns:
        return []
    window = fees_df[wcol]
    out: list[dict] = []
    for ev_key in ("labs", "examinations", "surgeries"):
        if ev_key not in present:
            continue
        meta = spoke_meta[ev_key]
        ecol = _primary_date_col(meta)
        if not ecol or ecol not in present[ev_key].df.columns:
            continue
        tw = preflight_time_window(
            window, present[ev_key].df[ecol],
            window_label="住院期(费用区间)", event_label=meta.name)
        out.append({
            "spoke": ev_key, "name": meta.name, "checked": tw.checked,
            "out_window": tw.out_window, "out_rate": round(tw.out_rate, 3),
            "verdict": tw.verdict, "emoji": tw.emoji, "note": tw.note,
        })
    return out


# ────────────── 报告聚合（供 router / 入库闸门用） ──────────────

def build_preflight(spokes: list[SpokeResult], manifest: Manifest) -> dict:
    """把键预检 + 时间窗口聚合为一份可序列化报告（含总体 verdict）。"""
    spoke_meta = {s.key: manifest.spoke(s.key) for s in spokes}
    keys = preflight_keys(spokes, spoke_meta)
    windows = preflight_time_windows(spokes, spoke_meta)

    key_block: dict | None = None
    if keys is not None:
        key_block = {
            "primary": keys.primary, "coverage": round(keys.coverage, 3),
            "total": keys.total, "hit": keys.hit, "verdict": keys.verdict,
            "emoji": keys.emoji, "label": keys.label,
            "per_spoke": {k: round(v, 3) for k, v in keys.per_spoke.items()},
            "misses": keys.misses,
        }

    # 总体：键预检 red → red；任一 yellow → yellow；否则 green
    overall = "green"
    if key_block:
        if key_block["verdict"] == "red":
            overall = "red"
        elif key_block["verdict"] == "yellow":
            overall = "yellow"
    if overall != "red" and any(w["verdict"] == "yellow" for w in windows):
        overall = "yellow"

    return {
        "overall": overall,
        "overall_emoji": _VERDICT_META[overall][0],
        "keys": key_block,
        "time_windows": windows,
        "spoke_warnings": {s.key: s.warnings for s in spokes if s.warnings},
        "bridge_miss": {s.key: s.bridge_miss for s in spokes if s.bridge_miss},
    }
