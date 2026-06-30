"""任务结果富集（US-009）—— javert 原生结果列表 → {results(含 hits), overview}。

在任务完成时算一次（命中项目 + 病案概览）并随 native_result 持久化，
详情页/历史复看直接读，不再每次重算大文件。临床数据不可用 → 抛错，调用方降级为裸 list。
"""
from __future__ import annotations

import logging
from typing import Any

from .hits import resolve_hits
from .loader import get_clinical_loader
from .overview import build_overview

logger = logging.getLogger("bff.clinical.enrich")


def enrich_javert_native(results: list[dict], patient_id: str) -> dict[str, Any]:
    """{results:[...每条加 hits], overview:{...}}。

    临床数据目录未配置/缺失 → get_clinical_loader() 抛 ClinicalDataUnavailable（向上传，调用方降级）。
    单条结果的 hits 解析失败不影响其他条目（该条 hits=[]）。
    """
    fee_df = get_clinical_loader().get_fees(patient_id)  # 目录不可用即抛错
    enriched: list[dict] = []
    for r in results:
        if not isinstance(r, dict):
            enriched.append(r)
            continue
        rr = dict(r)
        try:
            hits = resolve_hits(r.get("evidence"), r.get("tool_calls"), fee_df)
            rr["hits"] = [h.model_dump() for h in hits]
        except Exception as exc:  # noqa: BLE001
            logger.warning("hits 解析失败 rule=%s: %s", r.get("rule_id"), exc)
            rr["hits"] = []
        enriched.append(rr)
    return {"results": enriched, "overview": build_overview(patient_id)}
