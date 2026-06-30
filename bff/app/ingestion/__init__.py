"""客户数据接入（data-ingestion）：Javert onboarding 能力移植。

从 Javert 的 manifest 驱动 ETL + 可视化字段映射移植，IO 从"读写本地 CSV"
改为"读上传文件字节 / 写 142 DB"。详见 PRD prd-data-ingestion-field-mapping.md。
"""
from __future__ import annotations

from app.ingestion.manifest_loader import (
    Bridge,
    FieldSpec,
    Manifest,
    ManifestError,
    Spoke,
    get_field_alias,
    get_manifest,
    load_manifest,
    reset_manifest_cache,
)

__all__ = [
    "Bridge",
    "FieldSpec",
    "Manifest",
    "ManifestError",
    "Spoke",
    "get_field_alias",
    "get_manifest",
    "load_manifest",
    "reset_manifest_cache",
]
