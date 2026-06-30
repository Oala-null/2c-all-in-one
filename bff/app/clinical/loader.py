"""文书 / 费用 CsvLoader 端口（US-001）。

lazy load + 进程内单例缓存；按 `mapping.SourceSpec` 的 病人键 + 匹配方式 切病人。
端口自 Javert `csv_loader.CsvLoader`，去掉工作台 overlay（2c 不需要 onboarding 叠加）。
"""
from __future__ import annotations

import logging
import time
from functools import lru_cache
from pathlib import Path

import pandas as pd

from app.config import get_settings

from . import mapping
from .mapping import MatchMode, SourceSpec

logger = logging.getLogger("bff.clinical.loader")


class ClinicalDataUnavailable(RuntimeError):
    """临床数据目录未配置 / 文件缺失 —— 调用方应转成 4xx/明确错误，而非 500。"""


def _filter_by_patient(df: pd.DataFrame, spec: SourceSpec, patient_id: str) -> pd.DataFrame:
    """按 spec 的病人键 + 匹配方式过滤。键列缺失时回退到首列（与 Javert 行为一致）。"""
    col = spec.patient_key if spec.patient_key in df.columns else df.columns[0]
    series = df[col].astype(str)
    if spec.match is MatchMode.EXACT:
        mask = series.str.strip() == patient_id
    else:  # CONTAINS（费用 bah 复合串）
        mask = series.str.contains(patient_id, na=False)
    return df[mask]


class ClinicalCsvLoader:
    """文书 + 费用 的 CSV 接入（按 `BFF_CLINICAL_DATA_DIR` 读本地文件）。"""

    def __init__(self, data_dir: Path):
        self.data_dir = data_dir
        self._cache: dict[str, pd.DataFrame] = {}

    # ---- 内部：lazy 读单个源 + 缓存 ----
    def _load(self, spec: SourceSpec) -> pd.DataFrame:
        if spec.key in self._cache:
            return self._cache[spec.key]
        path = self.data_dir / spec.filename
        if not path.exists():
            raise ClinicalDataUnavailable(
                f"临床数据文件缺失: {path}（检查 BFF_CLINICAL_DATA_DIR）"
            )
        t0 = time.perf_counter()
        df = pd.read_csv(path, dtype={spec.patient_key: str}, low_memory=False)
        self._cache[spec.key] = df
        logger.info(
            "loaded %d rows from %s in %.2fs", len(df), spec.filename, time.perf_counter() - t0
        )
        return df

    # ---- 全表（工具内部自筛用）----
    def all_notes(self) -> pd.DataFrame:
        return self._load(mapping.NOTES)

    def all_fees(self) -> pd.DataFrame:
        return self._load(mapping.FEES)

    # ---- 按病人切片 ----
    def get_notes(self, patient_id: str) -> pd.DataFrame:
        return _filter_by_patient(self._load(mapping.NOTES), mapping.NOTES, patient_id)

    def get_fees(self, patient_id: str) -> pd.DataFrame:
        return _filter_by_patient(self._load(mapping.FEES), mapping.FEES, patient_id)


def _resolve_data_dir() -> Path:
    """从配置解析数据目录；未配置/不存在 → 明确错误（不在 import 期抛，应用照常启动）。"""
    raw = (get_settings().clinical_data_dir or "").strip()
    if not raw:
        raise ClinicalDataUnavailable(
            "BFF_CLINICAL_DATA_DIR 未配置：无法提供病案概览/命中项目/原文（请在 .env 指向 Javert/data）"
        )
    p = Path(raw).expanduser()
    if not p.is_dir():
        raise ClinicalDataUnavailable(f"BFF_CLINICAL_DATA_DIR 不是有效目录: {p}")
    return p


@lru_cache
def get_clinical_loader() -> ClinicalCsvLoader:
    """进程内单例。数据目录变更需 `get_clinical_loader.cache_clear()`（测试用）。"""
    return ClinicalCsvLoader(_resolve_data_dir())
