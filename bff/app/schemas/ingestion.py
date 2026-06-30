"""数据接入 DTO（PRD prd-data-ingestion-field-mapping）。"""
from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class DatasetCreate(BaseModel):
    name: str = ""
    hospital_code: str | None = None


class DatasetFileView(BaseModel):
    id: str
    filename: str
    spoke: str | None
    n_rows: int
    columns: list[str]
    classify_meta: dict


class DatasetView(BaseModel):
    id: str
    name: str
    status: str
    hospital_code: str | None
    row_counts: dict
    preflight: dict | None = None
    node_positions: dict = Field(default_factory=dict)
    created_at: datetime
    ingested_at: datetime | None
    files: list[DatasetFileView] = Field(default_factory=list)


class DatasetListItem(BaseModel):
    id: str
    name: str
    status: str
    patient_count: int
    file_count: int
    created_at: datetime
    ingested_at: datetime | None


class ClassifyRequest(BaseModel):
    file_id: str
    spoke: str | None = None  # 给定=人工指定；None=自动归类


class ProfileRequest(BaseModel):
    file_id: str
    col: str
    mode: str = "sample"  # sample / full


class MappingView(BaseModel):
    spoke: str
    key_mode: str
    bridge_config: dict | None
    field_map: dict
    date_decisions: dict


class MappingPut(BaseModel):
    spoke: str
    key_mode: str = "synth"
    bridge_config: dict | None = None
    field_map: dict = Field(default_factory=dict)
    date_decisions: dict = Field(default_factory=dict)


class IngestSummary(BaseModel):
    dataset_id: str
    status: str
    patient_count: int
    row_counts: dict
    materialize: dict = Field(default_factory=dict)  # US-010 供数桥结果
    warnings: list[str] = Field(default_factory=list)
