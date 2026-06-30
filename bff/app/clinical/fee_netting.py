"""退费净额聚合（端口自 Javert `data.fee_netting`，纯函数、不改原始行）。

shi_fee 退费 = 负 cnt + 负金额，与正行成对。按项目(优先 med_list_codg，无码退项目名)
sum(cnt)；净额 ≤ 0 的项 is_full_refund，供概览从「用过/计数/明细」剔除。
"""
from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

NAME_COL = "medins_list_name"
CODE_COL = "med_list_codg"
CNT_COL = "cnt"
DATE_COL = "fee_ocur_time"


@dataclass
class NetItem:
    """单个费用项目的退费净额聚合结果。"""

    name: str
    code: str
    net_qty: float
    distinct_billing_dates: int
    has_refund: bool
    refund_count: int = field(default=0)

    @property
    def is_full_refund(self) -> bool:
        return self.net_qty <= 0


def fee_group_key(code: str | None, name: str | None) -> str:
    """分组键：优先 med_list_codg（稳定），无码退项目名。"""
    c = (code or "").strip()
    if c and c.lower() != "nan":
        return c
    return (name or "").strip()


def _safe_float(v) -> float:
    try:
        return float(v)
    except (ValueError, TypeError):
        return 0.0


def _date_part(v) -> str:
    if v is None:
        return ""
    s = str(v).strip()
    if not s or s.lower() in ("nan", "nat"):
        return ""
    return s.split()[0]


def net_fee_items(fee_df: pd.DataFrame | None) -> dict[str, NetItem]:
    """按 med_list_codg(无码退项目名) 分组 sum(cnt) → {group_key: NetItem}。"""
    out: dict[str, NetItem] = {}
    if fee_df is None or len(fee_df) == 0:
        return out
    cols = fee_df.columns
    if NAME_COL not in cols or CNT_COL not in cols:
        return out
    has_code = CODE_COL in cols
    has_date = DATE_COL in cols

    groups: dict[str, dict] = {}
    for _, r in fee_df.iterrows():
        name = str(r.get(NAME_COL) or "").strip()
        code = str(r.get(CODE_COL) or "").strip() if has_code else ""
        if code.lower() == "nan":
            code = ""
        key = fee_group_key(code, name)
        if not key:
            continue
        cnt = _safe_float(r.get(CNT_COL))
        g = groups.get(key)
        if g is None:
            g = {"name": name, "code": code, "net": 0.0, "dates": set(), "refunds": 0}
            groups[key] = g
        elif cnt > 0 and not g["name"]:
            g["name"] = name
        g["net"] += cnt
        if cnt < 0:
            g["refunds"] += 1
        elif cnt > 0 and has_date:
            ds = _date_part(r.get(DATE_COL))
            if ds:
                g["dates"].add(ds)

    for key, g in groups.items():
        out[key] = NetItem(
            name=g["name"],
            code=g["code"],
            net_qty=g["net"],
            distinct_billing_dates=len(g["dates"]),
            has_refund=g["refunds"] > 0,
            refund_count=g["refunds"],
        )
    return out
