"""检验 / 检查 loader 端口（US-002）。

- 检验 sy_检验.csv（~392M）：chunksize 流读 + 按 zyh group 累积，进程内索引 dict[pid → rows]。
- 检查 sy_patient_examination.csv（~33M）：一次性读 + 按 zyh group 索引。

端口自 Javert `lab_loader` / `examination_loader`，去掉工作台 overlay。
病人键 zyh = 住院号（精确），登记在 `mapping.LAB` / `mapping.EXAM`。
文件缺失 → 返回空列表（不阻断概览/原文，与 Javert 行为一致）；目录未配置才硬报错（见 loader._resolve_data_dir）。
"""
from __future__ import annotations

import logging
import time
from functools import lru_cache
from pathlib import Path
from threading import Lock

import pandas as pd

from . import mapping
from .loader import _resolve_data_dir

logger = logging.getLogger("bff.clinical.lab_exam")

LAB_USECOLS: tuple[str, ...] = (
    "zyh", "rpt_itemname", "rpt_itemcode", "result", "result_unit", "result_ref",
    "result_flag", "diagnosisOpinion", "department", "report_dt", "specimen",
    "inspectionName", "age", "sex", "trier", "auditor",
)
NORMAL_FLAGS: tuple[str, ...] = ("", "正常", "N")

EXAM_USECOLS: tuple[str, ...] = (
    "zyh", "checkType", "checkItemName", "checkConclusion", "checkDescribe",
    "checkPosition", "department", "checkDate", "reportDate", "diagnosis",
    "isPos", "age", "Sex", "reporter", "auditor",
)


def _group_index(df: pd.DataFrame, index: dict[str, list[dict]]) -> None:
    """把 df 按 zyh group 累积进 index（跳过空/表头残留键）。"""
    df["zyh"] = df["zyh"].astype(str).str.strip()
    for pid, group in df.groupby("zyh"):
        if not pid or pid.lower() == "nan" or pid == "zyh":
            continue
        index.setdefault(pid, []).extend(group.to_dict("records"))


class LabLoader:
    """按住院号(zyh)索引的检验报告 loader（chunk 流读，首次访问构建索引）。"""

    def __init__(self, path: Path, chunksize: int = 100_000):
        self.path = path
        self.chunksize = chunksize
        self._index: dict[str, list[dict]] | None = None
        self._lock = Lock()

    def _build_index(self) -> dict[str, list[dict]]:
        if self._index is not None:
            return self._index
        with self._lock:
            if self._index is not None:
                return self._index
            t0 = time.perf_counter()
            index: dict[str, list[dict]] = {}
            total = 0
            if self.path.exists():
                for chunk in pd.read_csv(
                    self.path, chunksize=self.chunksize, dtype=str,
                    usecols=list(LAB_USECOLS), low_memory=False,
                ):
                    chunk = chunk.fillna("")
                    _group_index(chunk, index)
                    total += len(chunk)
            else:
                logger.warning("检验数据文件不存在: %s（返回空）", self.path)
            self._index = index
            logger.info(
                "LabLoader: indexed %d patients (%d rows) from %s in %.1fs",
                len(index), total, self.path.name, time.perf_counter() - t0,
            )
        return self._index

    def get_lab_results(
        self, patient_id: str, item_keyword: str | None = None, abnormal_only: bool = False
    ) -> list[dict]:
        """该患者检验记录，按 report_dt 升序。"""
        rows = self._build_index().get(patient_id.strip(), [])
        if not rows:
            return []
        if abnormal_only:
            rows = [r for r in rows if (r.get("result_flag") or "") not in NORMAL_FLAGS]
        if item_keyword:
            kw = item_keyword.strip().lower()
            rows = [
                r for r in rows
                if any(kw in (r.get(c) or "").lower()
                       for c in ("rpt_itemname", "rpt_itemcode", "inspectionName"))
            ]
        return sorted(rows, key=lambda r: r.get("report_dt") or "")

    def patient_count(self) -> int:
        return len(self._build_index())


class ExaminationLoader:
    """按住院号(zyh)索引的检查报告 loader（一次性读，首次访问构建索引）。"""

    def __init__(self, path: Path):
        self.path = path
        self._index: dict[str, list[dict]] | None = None
        self._lock = Lock()

    def _build_index(self) -> dict[str, list[dict]]:
        if self._index is not None:
            return self._index
        with self._lock:
            if self._index is not None:
                return self._index
            t0 = time.perf_counter()
            index: dict[str, list[dict]] = {}
            nrows = 0
            if self.path.exists():
                df = pd.read_csv(
                    self.path, dtype=str, usecols=list(EXAM_USECOLS), low_memory=False
                ).fillna("")
                nrows = len(df)
                _group_index(df, index)
            else:
                logger.warning("检查数据文件不存在: %s（返回空）", self.path)
            self._index = index
            logger.info(
                "ExaminationLoader: indexed %d patients (%d rows) from %s in %.1fs",
                len(index), nrows, self.path.name, time.perf_counter() - t0,
            )
        return self._index

    def get_examinations(
        self, patient_id: str, check_type: str | None = None, keyword: str | None = None
    ) -> list[dict]:
        """该患者检查记录，按 reportDate(回退 checkDate) 升序。"""
        rows = self._build_index().get(patient_id.strip(), [])
        if not rows:
            return []
        if check_type:
            ct = check_type.strip()
            rows = [r for r in rows if ct in (r.get("checkType") or "")]
        if keyword:
            kw = keyword.strip()
            rows = [
                r for r in rows
                if any(kw in (r.get(c) or "")
                       for c in ("checkItemName", "checkConclusion", "checkDescribe", "checkPosition"))
            ]
        return sorted(rows, key=lambda r: r.get("reportDate") or r.get("checkDate") or "")

    def patient_count(self) -> int:
        return len(self._build_index())


@lru_cache
def get_lab_loader() -> LabLoader:
    """进程内单例。"""
    return LabLoader(_resolve_data_dir() / mapping.LAB.filename)


@lru_cache
def get_exam_loader() -> ExaminationLoader:
    """进程内单例。"""
    return ExaminationLoader(_resolve_data_dir() / mapping.EXAM.filename)
