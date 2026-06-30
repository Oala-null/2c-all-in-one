"""病案首页 loader 端口（US-003）—— 诊断 shi_zd.xls + 手术 shi_ss.xls。

端口自 Javert `patient_overview._load_zd` / `_load_ss`，去掉工作台 overlay。
两表病人键是 `ba_id`（复合串如 "H31010600042-J61556 "），pid = 末段去空格。
一次性读全表 + 进程缓存 → dict[pid → ...]，缺文件返回空（不阻断），目录未配置才硬报错。
"""
from __future__ import annotations

import logging
from datetime import date, datetime, time
from functools import lru_cache
from pathlib import Path

import pandas as pd

from . import mapping
from .loader import _resolve_data_dir

logger = logging.getLogger("bff.clinical.case_home")


def _read_table(path: Path) -> pd.DataFrame | None:
    """.xls/.xlsx → read_excel；.csv → read_csv。缺文件返回 None。"""
    if not path.exists():
        logger.warning("病案首页文件不存在: %s（返回空）", path)
        return None
    if path.suffix.lower() == ".csv":
        return pd.read_csv(path, dtype=str, low_memory=False)
    return pd.read_excel(path)


def _pid_from(raw: object) -> str:
    """ba_id "H31010600042-J61556 " → "J61556"。"""
    s = str(raw or "").strip()
    if not s or s == "nan":
        return ""
    return s.split("-")[-1].strip()


def _first_col(df: pd.DataFrame, *names: str) -> str | None:
    return next((c for c in names if c in df.columns), None)


def _cell(row, df: pd.DataFrame, *names: str) -> str:
    """取第一个存在列的值，NaN/none → ""。"""
    for n in names:
        if n in df.columns:
            v = row[n]
            if v is None or (isinstance(v, float) and pd.isna(v)):
                return ""
            s = str(v).strip()
            return "" if s.lower() in ("nan", "none") else s
    return ""


def _load_diagnoses(path: Path) -> dict[str, dict]:
    """{pid: {"main":[{name,code,order}], "others":[...]}}。"""
    out: dict[str, dict] = {}
    df = _read_table(path)
    if df is None:
        return out
    try:
        id_col = _first_col(df, "ba_id", "bah", "住院号", "patient_id")
        flag_col = _first_col(df, "maindiag_flag", "main_flag")
        name_col = _first_col(df, "inhosp_diag_name", "diag_name", "dx_name", "诊断名称")
        code_col = _first_col(df, "inhosp_diag_code", "diag_code", "dx_code", "icd_code", "诊断编码")
        order_col = _first_col(df, "ipt_medcas_hmpg_sn", "dx_order", "order_no", "顺序")
        if id_col is None or name_col is None:
            logger.warning("shi_zd 缺关键列 (id=%s name=%s)", id_col, name_col)
            return out
        for _, row in df.iterrows():
            pid = _pid_from(row[id_col])
            if not pid:
                continue
            name = _cell(row, df, name_col)
            if not name:
                continue
            code = _cell(row, df, code_col) if code_col else ""
            order = 0
            if order_col:
                try:
                    order = int(float(row[order_col]))
                except (ValueError, TypeError):
                    order = 0
            is_main = False
            if flag_col is not None:
                try:
                    is_main = float(row[flag_col]) == 1.0
                except (ValueError, TypeError):
                    is_main = str(row[flag_col]).strip() == "1"
            entry = out.setdefault(pid, {"main": [], "others": []})
            d = {"name": name, "code": code, "order": order}
            (entry["main"] if is_main else entry["others"]).append(d)
        for e in out.values():
            e["main"].sort(key=lambda x: x["order"])
            e["others"].sort(key=lambda x: x["order"])
    except Exception as e:  # noqa: BLE001
        logger.warning("shi_zd 加载失败: %s", e)
    logger.info("shi_zd cache: %d patients", len(out))
    return out


def _surgery_date(row, df: pd.DataFrame) -> str:
    """优先 oprn_oprt_date；跳过纯时间(00:00:00)/NaT/缺失。"""
    for col in ("oprn_oprt_date", "oprn_oprt_begntime"):
        if col not in df.columns:
            continue
        v = row[col]
        if v is None or (isinstance(v, float) and pd.isna(v)):
            continue
        if isinstance(v, pd.Timestamp) or isinstance(v, (datetime, date)):
            return v.strftime("%Y-%m-%d")
        if isinstance(v, time):
            continue
        s = str(v).strip()
        if not s or s in ("nan", "NaT"):
            continue
        if len(s) <= 8 and ":" in s and "-" not in s and "/" not in s:
            continue
        return s[:19]
    return ""


def _load_surgeries(path: Path) -> dict[str, list[dict]]:
    """{pid: [{name,code,hi_name,hi_code,date,main,level,anesthesia,oper_dr,anst_dr,part}]}。"""
    out: dict[str, list[dict]] = {}
    df = _read_table(path)
    if df is None:
        return out
    try:
        id_col = _first_col(df, "ba_id", "bah", "住院号", "patient_id")
        if id_col is None:
            logger.warning("shi_ss 缺 id 列, 跳过")
            return out
        for _, row in df.iterrows():
            pid = _pid_from(row[id_col])
            if not pid:
                continue
            try:
                main_flag = 1 if float(row.get("main_oprn_flag")) == 1.0 else 0
            except (ValueError, TypeError):
                main_flag = 1 if str(row.get("main_oprn_flag")).strip() in ("1", "1.0") else 0
            entry = {
                "name": _cell(row, df, "oprn_oprt_name"),
                "code": _cell(row, df, "oprn_oprt_code"),
                "hi_name": _cell(row, df, "hi_oprn_oprt_name"),
                "hi_code": _cell(row, df, "hi_oprn_oprt_code"),
                "date": _surgery_date(row, df),
                "main": main_flag,
                "level": _cell(row, df, "oprn_lv_name"),
                "anesthesia": _cell(row, df, "anst_mtd_name"),
                "oper_dr": _cell(row, df, "oper_dr_name"),
                "anst_dr": _cell(row, df, "anst_dr_name"),
                "part": _cell(row, df, "oprn_oper_part"),
            }
            if entry["name"]:
                out.setdefault(pid, []).append(entry)
        for pid in out:
            out[pid].sort(key=lambda x: (-x["main"], x["date"]))
    except Exception as e:  # noqa: BLE001
        logger.warning("shi_ss 加载失败: %s", e)
    logger.info("shi_ss cache: %d patients with surgeries", len(out))
    return out


@lru_cache
def _diagnoses_index() -> dict[str, dict]:
    return _load_diagnoses(_resolve_data_dir() / mapping.DX.filename)


@lru_cache
def _surgeries_index() -> dict[str, list[dict]]:
    return _load_surgeries(_resolve_data_dir() / mapping.SURGERY.filename)


def get_patient_diagnosis(patient_id: str) -> dict:
    """该患者 {"main":[...], "others":[...]}；无则空结构。"""
    return _diagnoses_index().get(patient_id.strip(), {"main": [], "others": []})


def get_patient_surgeries(patient_id: str) -> list[dict]:
    """该患者手术列表（主手术优先、再按日期）；无则空列表。"""
    return _surgeries_index().get(patient_id.strip(), [])
