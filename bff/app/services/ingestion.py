"""数据接入编排（PRD prd-data-ingestion-field-mapping US-003~009）。

上传→抽列采样→自动归类→自动预填映射→列剖析/日期歧义→连接预检→入库（写 app_patient + app_ingest_record）。
源数据从上传字节解析为 DataFrame 喂给 app.ingestion 的纯逻辑模块。
"""
from __future__ import annotations

import csv as _csv
import io
import uuid
from collections import defaultdict

import pandas as pd
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.ingestion import get_field_alias, get_manifest
from app.ingestion.classifier import classify_columns, match_fields
from app.ingestion.etl import ETLResult, SpokeResult, run_etl
from app.ingestion.preflight import build_preflight
from app.ingestion.profiler import detect_date_format, profile_column
from app.models import (
    Account,
    DataSet,
    DataSetFile,
    FieldMapping,
    IngestPatient,
    IngestRecord,
    _now,
)

SAMPLE_N = 50
PROFILE_SAMPLE = 5000
_MAIN_FLAG_TRUE = {"1", "是", "y", "yes", "true", "主", "main", "1.0"}


class IngestionError(ValueError):
    """接入流程非法（缺文件 / 未映射 / 预检红灯等）。"""


def _id(prefix: str) -> str:
    return prefix + uuid.uuid4().hex[:16]


# ────────────── 上传文件解析 ──────────────

def read_upload(content: bytes, filename: str, nrows: int | None = None) -> pd.DataFrame:
    """上传字节 → DataFrame（全列 str）。CSV 嗅探分隔符 + 编码回退；Excel 直读。"""
    name = (filename or "").lower()
    if name.endswith((".xlsx", ".xls")):
        return pd.read_excel(io.BytesIO(content), dtype=str, nrows=nrows).fillna("")
    last_err: Exception | None = None
    for enc in ("utf-8-sig", "gb18030", "latin-1"):
        try:
            # 先嗅探分隔符（tab/逗号/分号/竖线）
            return pd.read_csv(
                io.BytesIO(content), dtype=str, sep=None, engine="python",
                nrows=nrows, encoding=enc,
            ).fillna("")
        except UnicodeDecodeError as e:
            last_err = e
            continue
        except (_csv.Error, pd.errors.ParserError) as e:
            # 嗅探失败（如单列无分隔符）→ 退回逗号（C 解析器）
            last_err = e
            try:
                return pd.read_csv(
                    io.BytesIO(content), dtype=str, nrows=nrows, encoding=enc,
                ).fillna("")
            except UnicodeDecodeError:
                continue
    raise IngestionError(f"文件解析失败 {filename}: {last_err}")


def _count_rows(content: bytes, filename: str) -> int:
    """数据行数（不含表头）。CSV 数换行（避免全量解析）；Excel 全读取行数。"""
    name = (filename or "").lower()
    if name.endswith((".xlsx", ".xls")):
        return int(len(pd.read_excel(io.BytesIO(content), dtype=str)))
    n = content.count(b"\n")
    if content and not content.endswith(b"\n"):
        n += 1
    return max(0, n - 1)  # 减表头


# ────────────── 数据集 CRUD ──────────────

def create_dataset(db: Session, acc: Account, name: str, hospital_code: str | None) -> DataSet:
    ds = DataSet(
        id=_id("ds_"), account_id=acc.id, tenant_id=acc.tenant_id,
        name=name or "未命名接入", status="uploading",
        hospital_code=hospital_code, row_counts={}, node_positions={},
    )
    db.add(ds)
    db.commit()
    db.refresh(ds)
    return ds


def get_dataset(db: Session, acc: Account, dataset_id: str) -> DataSet:
    ds = db.get(DataSet, dataset_id)
    if ds is None or ds.tenant_id != acc.tenant_id:
        raise IngestionError("数据集不存在")
    return ds


def list_datasets(db: Session, acc: Account) -> list[tuple[DataSet, int, int]]:
    rows = (
        db.query(DataSet)
        .filter(DataSet.tenant_id == acc.tenant_id)
        .order_by(DataSet.created_at.desc())
        .all()
    )
    out: list[tuple[DataSet, int, int]] = []
    for ds in rows:
        pc = db.query(IngestPatient).filter(IngestPatient.dataset_id == ds.id).count()
        fc = db.query(DataSetFile).filter(DataSetFile.dataset_id == ds.id).count()
        out.append((ds, pc, fc))
    return out


def list_tenant_patients(db: Session, tenant_id: str,
                         whitelist: list[str] | None = None) -> list[IngestPatient]:
    """某租户已入库的上传病案（供引擎点菜列表，US-011）。受体验码白名单约束。"""
    rows = (
        db.query(IngestPatient)
        .filter(IngestPatient.tenant_id == tenant_id)
        .order_by(IngestPatient.created_at.desc())
        .all()
    )
    if whitelist:
        wl = set(whitelist)
        rows = [p for p in rows if p.patient_id in wl]
    return rows


def patient_filing(db: Session, patient_id: str, tenant_id: str | None = None) -> dict | None:
    """取上传病案的 current_filing（reconfirm 作 recommendations，US-011）。"""
    q = db.query(IngestPatient).filter(IngestPatient.patient_id == patient_id)
    if tenant_id:
        q = q.filter(IngestPatient.tenant_id == tenant_id)
    p = q.order_by(IngestPatient.created_at.desc()).first()
    return p.current_filing if p else None


def _file(db: Session, ds: DataSet, file_id: str) -> DataSetFile:
    f = db.get(DataSetFile, file_id)
    if f is None or f.dataset_id != ds.id:
        raise IngestionError("文件不存在")
    return f


# ────────────── 上传 + 自动归类 + 自动预填（US-003/004） ──────────────

def add_file(db: Session, ds: DataSet, filename: str, content: bytes) -> DataSetFile:
    """存文件 + 抽列采样 + 自动归类 + 为命中 spoke 自动预填映射。"""
    df = read_upload(content, filename, nrows=SAMPLE_N)
    columns = [str(c) for c in df.columns]
    sample_rows = df.head(SAMPLE_N).astype(str).to_dict("records")
    n_rows = _count_rows(content, filename)

    m, alias = get_manifest(), get_field_alias()
    cls = classify_columns(columns, m, alias)

    f = DataSetFile(
        id=_id("dsf_"), dataset_id=ds.id, filename=filename, content=content,
        spoke=cls.spoke, n_rows=n_rows, columns=columns, sample_rows=sample_rows,
        classify_meta=cls.to_dict(),
    )
    db.add(f)
    if cls.spoke:
        _prefill_mapping(db, ds, cls.spoke, columns)
    if ds.status == "uploading":
        ds.status = "mapping"
    db.commit()
    db.refresh(f)
    return f


def _prefill_mapping(db: Session, ds: DataSet, spoke_key: str, columns: list[str]) -> FieldMapping:
    """按 field_alias 自动预填某 spoke 的映射（auto=true）。已存在则补未填项、不覆盖人工。"""
    m, alias = get_manifest(), get_field_alias()
    spoke = m.spoke(spoke_key)
    auto = match_fields(spoke, columns, alias)  # {field_key: col}

    fm = (
        db.query(FieldMapping)
        .filter(FieldMapping.dataset_id == ds.id, FieldMapping.spoke == spoke_key)
        .first()
    )
    if fm is None:
        # 默认 synth（compound 合成 / bare 直存）。notes 等声明了 via_bridge 的 spoke
        # 不自动锁 bridge —— 多数上传无桥表，bridge 由用户在驾驶舱按需切换，选错由预检红灯兜住。
        fm = FieldMapping(
            id=_id("fm_"), dataset_id=ds.id, spoke=spoke_key,
            key_mode="synth", field_map={}, date_decisions={},
        )
        db.add(fm)
    field_map = dict(fm.field_map or {})
    for fk, col in auto.items():
        if fk not in field_map:  # 不覆盖人工已填
            field_map[fk] = {"col": col, "auto": True}
    fm.field_map = field_map
    fm.updated_at = _now()
    return fm


def reclassify(db: Session, ds: DataSet, file_id: str, spoke: str | None) -> DataSetFile:
    """重新归类：给定 spoke=人工指定；否则自动重跑。"""
    f = _file(db, ds, file_id)
    m, alias = get_manifest(), get_field_alias()
    if spoke:
        if spoke not in m.tabular_spokes():
            raise IngestionError(f"非法 spoke: {spoke}")
        f.spoke = spoke
        f.classify_meta = {"spoke": spoke, "ambiguous": False, "manual": True,
                           "matched": match_fields(m.spoke(spoke), f.columns, alias),
                           "candidates": [], "reason": "人工指定"}
        _prefill_mapping(db, ds, spoke, f.columns)
    else:
        cls = classify_columns(f.columns, m, alias)
        f.spoke = cls.spoke
        f.classify_meta = cls.to_dict()
        if cls.spoke:
            _prefill_mapping(db, ds, cls.spoke, f.columns)
    db.commit()
    db.refresh(f)
    return f


# ────────────── 列剖析 + 日期歧义（US-005） ──────────────

def profile_file_column(db: Session, ds: DataSet, file_id: str, col: str, mode: str) -> dict:
    f = _file(db, ds, file_id)
    nrows = None if mode == "full" else PROFILE_SAMPLE
    df = read_upload(f.content, f.filename, nrows=nrows)
    if col not in df.columns:
        raise IngestionError(f"列不存在: {col}")
    prof = profile_column(df[col].tolist(), name=col, exact=(mode == "full"))
    return prof.to_dict()


def date_ambiguities(db: Session, ds: DataSet) -> list[dict]:
    """扫各 spoke 已映射的日期列，列出 dayfirst 歧义需用户裁决 D/M vs M/D 的列。"""
    m = get_manifest()
    files_by_spoke = {f.spoke: f for f in ds.files if f.spoke}
    out: list[dict] = []
    for fm in ds.mappings:
        f = files_by_spoke.get(fm.spoke)
        if f is None:
            continue
        spoke = m.spoke(fm.spoke)
        df = read_upload(f.content, f.filename, nrows=PROFILE_SAMPLE)
        for field in spoke.fields:
            if not field.is_date:
                continue
            entry = (fm.field_map or {}).get(field.key) or {}
            src_col = entry.get("col")
            if not src_col or src_col not in df.columns:
                continue
            prof = detect_date_format(df[src_col].tolist())
            if prof.is_ambiguous_dayfirst:
                target = field.targets[0] if field.targets else field.key
                out.append({
                    "spoke": fm.spoke,
                    "decision_key": f"{fm.spoke}.{target}",  # date_decisions 的键
                    "source_col": src_col,
                    "field": field.key,
                    "dominant_shape": prof.dominant_shape,
                    "current": fm.date_decisions.get(f"{fm.spoke}.{target}"),
                })
    return out


# ────────────── 映射读写（US-006） ──────────────

def get_mappings(db: Session, ds: DataSet) -> list[dict]:
    return [
        {
            "spoke": fm.spoke, "key_mode": fm.key_mode,
            "bridge_config": fm.bridge_config, "field_map": fm.field_map or {},
            "date_decisions": fm.date_decisions or {},
        }
        for fm in sorted(ds.mappings, key=lambda x: x.spoke)
    ]


def put_mapping(db: Session, ds: DataSet, *, spoke: str, key_mode: str,
                bridge_config: dict | None, field_map: dict, date_decisions: dict) -> dict:
    m = get_manifest()
    if spoke not in m.tabular_spokes():
        raise IngestionError(f"非法 spoke: {spoke}")
    fm = (
        db.query(FieldMapping)
        .filter(FieldMapping.dataset_id == ds.id, FieldMapping.spoke == spoke)
        .first()
    )
    if fm is None:
        fm = FieldMapping(id=_id("fm_"), dataset_id=ds.id, spoke=spoke)
        db.add(fm)
    fm.key_mode = key_mode
    fm.bridge_config = bridge_config
    fm.field_map = field_map
    fm.date_decisions = date_decisions
    fm.updated_at = _now()
    if ds.status in ("uploading", "mapping"):
        ds.status = "mapping"
    db.commit()
    return {"spoke": fm.spoke, "key_mode": fm.key_mode, "bridge_config": fm.bridge_config,
            "field_map": fm.field_map, "date_decisions": fm.date_decisions}


# ────────────── ETL 输入装配 ──────────────

def _build_etl_inputs(ds: DataSet) -> tuple[dict, dict, dict]:
    """从数据集的文件 + 映射装配 run_etl 的入参 (source_frames, mapping, bridge_frames)。"""
    files_by_spoke = {f.spoke: f for f in ds.files if f.spoke}
    files_by_name = {f.filename: f for f in ds.files}
    source_frames: dict[str, pd.DataFrame] = {}
    bridge_frames: dict[str, pd.DataFrame] = {}
    mapping: dict = {
        "hospital_code": ds.hospital_code or "H99999999999",
        "normalize_dates": True,
        "date_decisions": {},
    }
    for fm in ds.mappings:
        f = files_by_spoke.get(fm.spoke)
        if f is None:
            continue
        col_map = {sem: e.get("col") for sem, e in (fm.field_map or {}).items() if e.get("col")}
        if not col_map:
            continue
        source_frames[fm.spoke] = read_upload(f.content, f.filename)
        section: dict = {"key_mode": fm.key_mode, "columns": col_map}
        if fm.key_mode == "bridge" and fm.bridge_config:
            section["bridge"] = {
                "source_col": fm.bridge_config.get("source_col", ""),
                "canonical_col": fm.bridge_config.get("canonical_col", ""),
            }
            bf = files_by_name.get(fm.bridge_config.get("file", ""))
            if bf is not None:
                bridge_frames[fm.spoke] = read_upload(bf.content, bf.filename)
        mapping[fm.spoke] = section
        mapping["date_decisions"].update(fm.date_decisions or {})
    return source_frames, mapping, bridge_frames


def _run_etl(ds: DataSet) -> ETLResult:
    source_frames, mapping, bridge_frames = _build_etl_inputs(ds)
    return run_etl(source_frames, mapping, get_manifest(), bridge_frames=bridge_frames)


# ────────────── 连接预检（US-007） ──────────────

def run_preflight(db: Session, ds: DataSet) -> dict:
    res = _run_etl(ds)
    if res.fatal_errors:
        report = {"overall": "red", "overall_emoji": "🔴", "fatal_errors": res.fatal_errors,
                  "keys": None, "time_windows": []}
    else:
        report = build_preflight(res.spokes, get_manifest())
    ds.preflight = report
    if ds.status == "mapping":
        ds.status = "preflight"
    db.commit()
    return report


# ────────────── 入库（US-009） ──────────────

def _bare_pid(id_form: str | None, val: str) -> str:
    v = str(val or "").strip()
    if id_form == "compound":
        return v.split("-")[-1].strip()
    return v


def _is_main(flag: str) -> bool:
    return str(flag or "").strip().lower() in _MAIN_FLAG_TRUE


def _compute_filings(by: dict[str, SpokeResult]) -> dict[str, dict]:
    """从诊断/手术 ETL 结果按裸号汇聚 current_filing（主诊断 + 手术列表）。"""
    filings: dict[str, dict] = defaultdict(lambda: {"main_diagnosis": None, "surgeries": []})
    first_diag: dict[str, dict] = {}

    diag = by.get("diagnoses")
    if diag is not None:
        for _, row in diag.df.iterrows():
            pid = _bare_pid("compound", row.get("ba_id", ""))
            if not pid:
                continue
            entry = {"code": str(row.get("inhosp_diag_code", "") or "").strip(),
                     "name": str(row.get("inhosp_diag_name", "") or "").strip()}
            if _is_main(row.get("maindiag_flag", "")) and filings[pid]["main_diagnosis"] is None:
                filings[pid]["main_diagnosis"] = entry
            first_diag.setdefault(pid, entry)
        for pid, entry in first_diag.items():  # 无主诊断标志 → 取首条兜底
            if filings[pid]["main_diagnosis"] is None:
                filings[pid]["main_diagnosis"] = entry

    surg = by.get("surgeries")
    if surg is not None:
        for _, row in surg.df.iterrows():
            pid = _bare_pid("compound", row.get("ba_id", ""))
            if not pid:
                continue
            entry = {"code": str(row.get("oprn_oprt_code", "") or "").strip(),
                     "name": str(row.get("oprn_oprt_name", "") or "").strip()}
            if _is_main(row.get("main_oprn_flag", "")):
                filings[pid]["surgeries"].insert(0, entry)
            else:
                filings[pid]["surgeries"].append(entry)
    return filings


def ingest(db: Session, ds: DataSet) -> dict:
    """两道闸（必填齐 + 预检非🔴）→ 跑 ETL → 写 app_patient + app_ingest_record（幂等）。"""
    m = get_manifest()
    res = _run_etl(ds)
    if res.fatal_errors:
        raise IngestionError("入库被拦截（必填/转换错误）：" + "；".join(res.fatal_errors))

    report = build_preflight(res.spokes, m)
    if report.get("overall") == "red":
        raise IngestionError("入库被拦截：连接预检 🔴（患者键几乎不交，请检查映射）")

    ds.status = "ingesting"
    db.commit()

    by = {s.key: s for s in res.spokes}

    # 幂等：先清本数据集旧记录
    db.execute(delete(IngestRecord).where(IngestRecord.dataset_id == ds.id))
    db.execute(delete(IngestPatient).where(IngestPatient.dataset_id == ds.id))
    db.flush()

    # 写明细 + 收集 patient 集合
    row_counts: dict[str, int] = {}
    patient_ids: set[str] = set()
    for s in res.spokes:
        spoke = m.spoke(s.key)
        date_target = next((f.targets[0] for f in spoke.fields if f.is_date and f.targets), None)
        cnt = 0
        for _, row in s.df.iterrows():
            row_d = {k: ("" if pd.isna(v) else str(v)) for k, v in row.to_dict().items()}
            pid = _bare_pid(spoke.id_form, row_d.get(spoke.id_column, ""))
            if not pid:
                continue
            patient_ids.add(pid)
            db.add(IngestRecord(
                id=_id("ir_"), dataset_id=ds.id, tenant_id=ds.tenant_id,
                patient_id=pid, spoke=s.key, row_json=row_d,
                event_time=(row_d.get(date_target) if date_target else None),
            ))
            cnt += 1
        row_counts[s.key] = cnt

    # 写病案登记（current_filing），(tenant,patient_id) 唯一 → 先删同租户同号再插（重传覆盖）
    filings = _compute_filings(by)
    for pid in patient_ids:
        db.execute(
            delete(IngestPatient).where(
                IngestPatient.tenant_id == ds.tenant_id, IngestPatient.patient_id == pid
            )
        )
    db.flush()
    for pid in sorted(patient_ids):
        db.add(IngestPatient(
            id=_id("pt_"), patient_id=pid, dataset_id=ds.id,
            tenant_id=ds.tenant_id, account_id=ds.account_id,
            current_filing=filings.get(pid, {"main_diagnosis": None, "surgeries": []}),
            meta={},
        ))

    ds.row_counts = row_counts
    ds.status = "ingested"
    ds.ingested_at = _now()
    db.commit()

    # US-010 引擎供数桥（路线 A′）：物化 overlay CSV + reload，使两引擎可按 patient_id 实时审核
    from app.config import get_settings
    from app.ingestion import feed
    try:
        materialize = feed.materialize(res.spokes, ds.id, get_settings())
    except OSError as e:  # 写盘失败不回滚已入库数据，仅记 warn
        materialize = {"written": {}, "reload": {}, "note": f"overlay 物化失败: {e}"}

    return {
        "dataset_id": ds.id, "status": ds.status,
        "patient_count": len(patient_ids), "row_counts": row_counts,
        "spokes": list(row_counts.keys()), "materialize": materialize,
    }
