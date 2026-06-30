# -*- coding: utf-8 -*-
"""profiler — 逐列剖析 + 日期格式逐列探测（设计 D5/D6，纯计算不调 LLM）。

从 Javert onboarding/profiler.py 移植（PRD US-005）。核心逻辑逐行保留；
文件流式读取的 helper 去掉（bff 源数据来自上传字节 → DataFrame，不读磁盘路径）。

核心：
- detect_date_format(values) -> DateProfile   逐列探测，不设全局 dayfirst。
- normalize_date_series(series, profile) -> Series   归一为 ISO（ETL 复用）。
- profile_column(values) -> ColumnProfile     数值范围/计数/空值 + 键唯一值/重复度。
"""

from __future__ import annotations

import re
import warnings
from collections import Counter
from dataclasses import dataclass
from typing import Iterable

import pandas as pd

SAMPLE_ROWS = 5000  # 采样近似默认行数

_DIGIT_RUN = re.compile(r"\d+")
_DATE_SLASH = re.compile(r"^\s*(\d{1,4})[/](\d{1,2})[/](\d{1,4})")
_DATE_DASH = re.compile(r"^\s*(\d{1,4})-(\d{1,2})-(\d{1,4})")


def _nshape(s: str) -> str:
    """把每段连续数字归一为 'N': '30/12/2025 11:05:44' → 'N/N/N N:N:N'。"""
    return _DIGIT_RUN.sub("N", s.strip())


# ────────────── 日期探测 ──────────────

@dataclass
class DateProfile:
    is_date_column: bool
    has_date: bool
    has_time: bool
    is_time_only: bool
    dayfirst: bool
    dayfirst_confident: bool
    dominant_shape: str
    shapes: dict[str, int]
    sample_size: int
    parse_rate: float
    anomalies: list[str]

    @property
    def can_time_window(self) -> bool:
        return self.has_date and not self.is_time_only

    @property
    def is_ambiguous_dayfirst(self) -> bool:
        """整列扫完仍无 day>12 / 非 ISO 年在前 → dayfirst 无法判定（设计 D8）。

        True 时 MUST NOT 静默套默认 dayfirst，交由一次性交互确认（D/M vs M/D）。
        """
        return self.has_date and not self.is_time_only and not self.dayfirst_confident

    def to_dict(self) -> dict:
        return {
            "is_date_column": self.is_date_column, "has_date": self.has_date,
            "has_time": self.has_time, "is_time_only": self.is_time_only,
            "dayfirst": self.dayfirst, "dayfirst_confident": self.dayfirst_confident,
            "is_ambiguous_dayfirst": self.is_ambiguous_dayfirst,
            "dominant_shape": self.dominant_shape, "sample_size": self.sample_size,
            "parse_rate": round(self.parse_rate, 3), "anomalies": self.anomalies,
        }


def _looks_dateish(shape: str) -> bool:
    return ("N-N-N" in shape) or ("N/N/N" in shape) or (":" in shape and "N:N" in shape)


def detect_date_format(values: Iterable[str], sample: int = SAMPLE_ROWS) -> DateProfile:
    """逐列探测日期格式。采样整列，按 shape 聚类，找 day>12 定 dayfirst。"""
    vals = [str(v).strip() for v in values if str(v).strip() and str(v).strip().lower() != "nan"]
    vals = vals[:sample]
    n = len(vals)
    if n == 0:
        return DateProfile(False, False, False, False, True, False, "", {}, 0, 0.0, [])

    shapes = Counter(_nshape(v) for v in vals)
    dateish = {s: c for s, c in shapes.items() if _looks_dateish(s)}
    if not dateish:
        return DateProfile(False, False, False, False, True, False,
                           shapes.most_common(1)[0][0], dict(shapes), n, 0.0, [])

    dominant = max(dateish, key=lambda s: dateish[s])
    has_time = "N:N" in dominant
    has_date = ("N-N-N" in dominant) or ("N/N/N" in dominant)
    is_time_only = has_time and not has_date

    dayfirst = True
    dayfirst_confident = False
    if has_date:
        is_iso = False
        for v in vals:
            m = _DATE_DASH.match(v)
            if m and len(m.group(1)) == 4:  # YYYY-MM-DD → 年在前
                is_iso = True
                break
        if is_iso:
            dayfirst = False
            dayfirst_confident = True
        else:
            saw_year_first = saw_day_gt12 = saw_mid_gt12 = False
            for v in vals:
                m = _DATE_SLASH.match(v) or _DATE_DASH.match(v)
                if not m:
                    continue
                g0, g1 = m.group(1), m.group(2)
                if len(g0) == 4:  # 年在前（斜杠 YYYY/MM/DD）
                    saw_year_first = True
                    break
                try:
                    a, b = int(g0), int(g1)
                except ValueError:
                    continue
                if a > 12:
                    saw_day_gt12 = True
                    break
                if b > 12:
                    saw_mid_gt12 = True
            if saw_year_first:
                dayfirst, dayfirst_confident = False, True
            elif saw_day_gt12:
                dayfirst, dayfirst_confident = True, True
            elif saw_mid_gt12:
                dayfirst, dayfirst_confident = False, True
            else:
                dayfirst, dayfirst_confident = True, False  # 歧义 → 默认 D/M（CN 常见）

    anomalies: list[str] = []
    parsed_ok = 0
    if is_time_only:
        for v in vals:
            if _nshape(v) == dominant:
                parsed_ok += 1
            elif not _looks_dateish(_nshape(v)):
                anomalies.append(v)
    else:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            for v in vals:
                ts = pd.to_datetime(v, dayfirst=dayfirst, errors="coerce")
                if pd.notna(ts):
                    parsed_ok += 1
                else:
                    anomalies.append(v)
    parse_rate = parsed_ok / n if n else 0.0
    seen: set[str] = set()
    uniq_anom = [a for a in anomalies if not (a in seen or seen.add(a))][:20]

    return DateProfile(
        is_date_column=True, has_date=has_date, has_time=has_time, is_time_only=is_time_only,
        dayfirst=dayfirst, dayfirst_confident=dayfirst_confident, dominant_shape=dominant,
        shapes=dict(shapes), sample_size=n, parse_rate=parse_rate, anomalies=uniq_anom,
    )


def normalize_date_series(series: pd.Series, profile: DateProfile | None = None,
                          dayfirst_override: bool | None = None) -> pd.Series:
    """把异构日期列归一为 ISO。无法解析/纯时间/空 → 原样保留（异常不丢，设计 D5）。

    dayfirst_override: 用户对歧义列（D/M vs M/D）的交互确认结果（设计 D8），
    给定时优先于探测得到的 prof.dayfirst，绝不静默用默认反转数据。
    """
    prof = profile or detect_date_format(series.tolist())
    if not prof.has_date or prof.is_time_only:
        return series  # 纯时间无日期列不归一
    dayfirst = prof.dayfirst if dayfirst_override is None else bool(dayfirst_override)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        parsed = pd.to_datetime(series, dayfirst=dayfirst, errors="coerce", format="mixed")
    fmt = "%Y-%m-%d %H:%M:%S" if prof.has_time else "%Y-%m-%d"
    iso = parsed.dt.strftime(fmt)
    return iso.where(parsed.notna(), series).fillna(series)


# ────────────── 列剖析（数值 / 键） ──────────────

@dataclass
class ColumnProfile:
    name: str
    kind: str                      # numeric / date / key / text
    count: int                     # 非空计数
    null_count: int
    null_rate: float
    min: float | None = None
    max: float | None = None
    mean: float | None = None
    unique: int | None = None
    dup_rate: float | None = None  # 1 - unique/count（越低越像键）
    date: DateProfile | None = None
    exact: bool = True             # False = 采样近似

    def to_dict(self) -> dict:
        return {
            "name": self.name, "kind": self.kind, "count": self.count,
            "null_count": self.null_count, "null_rate": round(self.null_rate, 3),
            "min": self.min, "max": self.max, "mean": self.mean,
            "unique": self.unique,
            "dup_rate": round(self.dup_rate, 3) if self.dup_rate is not None else None,
            "date": self.date.to_dict() if self.date else None, "exact": self.exact,
        }


def _to_num(values: list[str]) -> pd.Series:
    return pd.to_numeric(pd.Series(values), errors="coerce")


def profile_column(values: Iterable[str], name: str = "", as_key: bool = False,
                   exact: bool = True) -> ColumnProfile:
    """对一列值剖析。as_key=True 强制按键剖析（唯一值/重复度）。"""
    raw = [str(v) for v in values]
    nonempty = [v.strip() for v in raw if v.strip() and v.strip().lower() != "nan"]
    total = len(raw)
    cnt = len(nonempty)
    null_cnt = total - cnt
    null_rate = null_cnt / total if total else 0.0

    dprof = detect_date_format(nonempty)
    if dprof.is_date_column and dprof.parse_rate >= 0.6:
        return ColumnProfile(name=name, kind="date", count=cnt, null_count=null_cnt,
                             null_rate=null_rate, date=dprof, exact=exact)

    uniq = len(set(nonempty))
    dup_rate = (1 - uniq / cnt) if cnt else None
    if as_key:
        return ColumnProfile(name=name, kind="key", count=cnt, null_count=null_cnt,
                             null_rate=null_rate, unique=uniq, dup_rate=dup_rate, exact=exact)

    nums = _to_num(nonempty)
    numeric_rate = nums.notna().mean() if cnt else 0.0
    if cnt and numeric_rate >= 0.9:
        return ColumnProfile(name=name, kind="numeric", count=cnt, null_count=null_cnt,
                             null_rate=null_rate, min=float(nums.min()), max=float(nums.max()),
                             mean=float(nums.mean()), unique=uniq, dup_rate=dup_rate, exact=exact)

    return ColumnProfile(name=name, kind="text", count=cnt, null_count=null_cnt,
                         null_rate=null_rate, unique=uniq, dup_rate=dup_rate, exact=exact)
