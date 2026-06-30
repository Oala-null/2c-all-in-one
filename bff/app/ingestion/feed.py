# -*- coding: utf-8 -*-
"""feed — 引擎供数桥（路线 A′，PRD US-010）。

入库后把映射好的明细物化成两个引擎读取的 overlay CSV，并调引擎 reload 端点刷新缓存：
- Javert 读 data_import overlay：case_notes.csv / shi_fee.csv / shi_zd.csv / shi_ss.csv
- Reconfirm 启动载内存：case_notes/case_notes.csv、patients/shi_fee.csv（故必须 reload 才实时）

幂等：用隐藏列 _ds 标记数据集，重跑同一数据集先删自己旧行再追加，不污染其它数据集。
（引擎按列名取数，忽略 _ds 列。）reload 端点不可达时降级 warn，不阻塞入库。

已知限制（MVP）：引擎读的扁平 CSV 仅以 patient_id 为键、无租户维度，跨租户同号会混入同一文件；
真实多租户部署需引擎侧支持 overlay 命名空间，记为后续跨仓事项。
"""
from __future__ import annotations

from pathlib import Path

import httpx
import pandas as pd

from app.config import Settings
from app.ingestion.etl import SpokeResult

_DS_COL = "_ds"  # 数据集标记列（引擎忽略，仅供幂等替换）


def _upsert_overlay(path: Path, df: pd.DataFrame, dataset_id: str) -> int:
    """把 df 写入 overlay CSV：先删本数据集旧行再追加（幂等），返回本数据集写入行数。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    new = df.copy()
    new[_DS_COL] = dataset_id
    if path.exists():
        try:
            old = pd.read_csv(path, dtype=str).fillna("")
            if _DS_COL in old.columns:
                old = old[old[_DS_COL] != dataset_id]
            combined = pd.concat([old, new], ignore_index=True)
        except (pd.errors.EmptyDataError, pd.errors.ParserError):
            combined = new
    else:
        combined = new
    # 无 BOM utf-8，避免污染引擎读取的首列列名
    combined.to_csv(path, index=False, encoding="utf-8")
    return len(new)


def _reload_engine(name: str, url: str) -> str:
    """调引擎 reload 端点刷新缓存；不可达降级 warn（不阻塞入库）。"""
    if not url:
        return "skipped(未配置 reload url)"
    try:
        with httpx.Client(timeout=30.0) as c:
            r = c.post(url)
            return f"ok({r.status_code})"
    except httpx.HTTPError as e:
        return f"warn(reload 失败，需重启或稍后重试: {e})"


def materialize(spokes: list[SpokeResult], dataset_id: str, settings: Settings) -> dict:
    """物化 overlay CSV + 调两引擎 reload。返回 {written, reload, note}。"""
    javert_dir = Path(settings.javert_overlay_dir)
    reconfirm_dir = Path(settings.reconfirm_data_dir)
    by = {s.key: s for s in spokes}
    written: dict[str, int] = {}

    # Javert overlay：所有 tabular spoke 按 output_file 落盘
    for s in spokes:
        if not s.output_file:
            continue
        written[f"javert/{s.output_file}"] = _upsert_overlay(
            javert_dir / s.output_file, s.df, dataset_id)

    # Reconfirm：仅读 case_notes + shi_fee（诊断/手术经 BFF current_filing 作 recommendations）
    if "notes" in by:
        written["reconfirm/case_notes.csv"] = _upsert_overlay(
            reconfirm_dir / "case_notes" / "case_notes.csv", by["notes"].df, dataset_id)
    if "fees" in by:
        written["reconfirm/patients/shi_fee.csv"] = _upsert_overlay(
            reconfirm_dir / "patients" / "shi_fee.csv", by["fees"].df, dataset_id)

    reload_result = {
        "javert": _reload_engine("javert", settings.javert_reload_url),
        "reconfirm": _reload_engine("reconfirm", settings.reconfirm_reload_url),
    }
    note = ""
    if reload_result["reconfirm"].startswith(("skipped", "warn")):
        note = "Reconfirm 未 reload —— 新病案需引擎重启或配置 reload 端点后方可实时审核"
    return {"written": written, "reload": reload_result, "note": note}
