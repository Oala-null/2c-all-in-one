"""数据接入路由（PRD prd-data-ingestion-field-mapping US-003~009）。

客户自助上传 → 归类 → 映射 → 预检 → 入库。全程租户隔离（current_principal）。
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Account, DataSet
from app.routers.deps import current_principal
from app.schemas.ingestion import (
    ClassifyRequest,
    DatasetCreate,
    DatasetFileView,
    DatasetListItem,
    DatasetView,
    IngestSummary,
    MappingPut,
    MappingView,
    ProfileRequest,
)
from app.services import ingestion as svc

router = APIRouter(prefix="/api/datasets", tags=["ingestion"])


def _file_view(f) -> DatasetFileView:
    return DatasetFileView(
        id=f.id, filename=f.filename, spoke=f.spoke, n_rows=f.n_rows,
        columns=f.columns or [], classify_meta=f.classify_meta or {},
    )


def _dataset_view(ds: DataSet) -> DatasetView:
    return DatasetView(
        id=ds.id, name=ds.name, status=ds.status, hospital_code=ds.hospital_code,
        row_counts=ds.row_counts or {}, preflight=ds.preflight,
        node_positions=ds.node_positions or {},
        created_at=ds.created_at, ingested_at=ds.ingested_at,
        files=[_file_view(f) for f in sorted(ds.files, key=lambda x: x.uploaded_at)],
    )


def _resolve(db: Session, acc: Account, dataset_id: str) -> DataSet:
    try:
        return svc.get_dataset(db, acc, dataset_id)
    except svc.IngestionError as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


def _guard(fn):
    """svc.IngestionError → 400。"""
    try:
        return fn()
    except svc.IngestionError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


# ────────────── 数据集 ──────────────

@router.post("", response_model=DatasetView)
def create_dataset(body: DatasetCreate, acc: Account = Depends(current_principal),
                   db: Session = Depends(get_db)) -> DatasetView:
    ds = svc.create_dataset(db, acc, body.name, body.hospital_code)
    return _dataset_view(ds)


@router.get("", response_model=list[DatasetListItem])
def list_datasets(acc: Account = Depends(current_principal),
                  db: Session = Depends(get_db)) -> list[DatasetListItem]:
    return [
        DatasetListItem(
            id=ds.id, name=ds.name, status=ds.status, patient_count=pc, file_count=fc,
            created_at=ds.created_at, ingested_at=ds.ingested_at,
        )
        for ds, pc, fc in svc.list_datasets(db, acc)
    ]


@router.get("/manifest")
def manifest_meta(acc: Account = Depends(current_principal)) -> dict:
    """spoke 元信息（语义字段/必填/日期/键形态），供前端映射面板渲染（US-015）。"""
    from app.ingestion import get_manifest
    m = get_manifest()
    return {
        "spokes": [
            {
                "key": k, "name": s.name, "id_form": s.id_form,
                "has_bridge": s.via_bridge is not None,
                "fields": [
                    {"key": f.key, "name": f.name, "required": f.required, "is_date": f.is_date}
                    for f in s.fields
                ],
            }
            for k, s in m.tabular_spokes().items()
        ]
    }


@router.get("/{dataset_id}", response_model=DatasetView)
def get_dataset(dataset_id: str, acc: Account = Depends(current_principal),
                db: Session = Depends(get_db)) -> DatasetView:
    return _dataset_view(_resolve(db, acc, dataset_id))


# ────────────── 上传 + 归类 ──────────────

@router.post("/{dataset_id}/files", response_model=DatasetFileView)
async def upload_file(dataset_id: str, file: UploadFile = File(...),
                      acc: Account = Depends(current_principal),
                      db: Session = Depends(get_db)) -> DatasetFileView:
    ds = _resolve(db, acc, dataset_id)
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="空文件")
    f = _guard(lambda: svc.add_file(db, ds, file.filename or "upload.csv", content))
    return _file_view(f)


@router.post("/{dataset_id}/classify", response_model=DatasetFileView)
def classify(dataset_id: str, body: ClassifyRequest,
             acc: Account = Depends(current_principal),
             db: Session = Depends(get_db)) -> DatasetFileView:
    ds = _resolve(db, acc, dataset_id)
    f = _guard(lambda: svc.reclassify(db, ds, body.file_id, body.spoke))
    return _file_view(f)


# ────────────── 列剖析 + 日期歧义 ──────────────

@router.post("/{dataset_id}/profile")
def profile(dataset_id: str, body: ProfileRequest,
            acc: Account = Depends(current_principal),
            db: Session = Depends(get_db)) -> dict:
    ds = _resolve(db, acc, dataset_id)
    return _guard(lambda: svc.profile_file_column(db, ds, body.file_id, body.col, body.mode))


@router.post("/{dataset_id}/date-ambiguities")
def date_ambiguities(dataset_id: str, acc: Account = Depends(current_principal),
                     db: Session = Depends(get_db)) -> list[dict]:
    ds = _resolve(db, acc, dataset_id)
    return _guard(lambda: svc.date_ambiguities(db, ds))


# ────────────── 映射 ──────────────

@router.get("/{dataset_id}/mapping", response_model=list[MappingView])
def get_mapping(dataset_id: str, acc: Account = Depends(current_principal),
                db: Session = Depends(get_db)) -> list[MappingView]:
    ds = _resolve(db, acc, dataset_id)
    return [MappingView(**mm) for mm in svc.get_mappings(db, ds)]


@router.put("/{dataset_id}/mapping")
def put_mapping(dataset_id: str, body: MappingPut,
                acc: Account = Depends(current_principal),
                db: Session = Depends(get_db)) -> dict:
    ds = _resolve(db, acc, dataset_id)
    return _guard(lambda: svc.put_mapping(
        db, ds, spoke=body.spoke, key_mode=body.key_mode, bridge_config=body.bridge_config,
        field_map=body.field_map, date_decisions=body.date_decisions,
    ))


@router.put("/{dataset_id}/layout")
def save_layout(dataset_id: str, body: dict,
                acc: Account = Depends(current_principal),
                db: Session = Depends(get_db)) -> dict:
    """持久化 ER 流向图节点拖拽位置（US-014）。"""
    ds = _resolve(db, acc, dataset_id)
    ds.node_positions = body.get("node_positions", {}) or {}
    db.commit()
    return {"node_positions": ds.node_positions}


# ────────────── 预检 + 入库 ──────────────

@router.post("/{dataset_id}/preflight")
def preflight(dataset_id: str, acc: Account = Depends(current_principal),
              db: Session = Depends(get_db)) -> dict:
    ds = _resolve(db, acc, dataset_id)
    return _guard(lambda: svc.run_preflight(db, ds))


@router.post("/{dataset_id}/ingest", response_model=IngestSummary)
def ingest(dataset_id: str, acc: Account = Depends(current_principal),
           db: Session = Depends(get_db)) -> IngestSummary:
    ds = _resolve(db, acc, dataset_id)
    result = _guard(lambda: svc.ingest(db, ds))
    return IngestSummary(**result)
