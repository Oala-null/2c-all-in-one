"""健康检查 + 依赖探活（任务 1.4）。"""
from __future__ import annotations

import httpx
from fastapi import APIRouter
from sqlalchemy import text

from app.config import get_settings
from app.db import engine

router = APIRouter(tags=["health"])


def _probe_http(url: str) -> bool:
    # trust_env=False：直连内网引擎，不受系统 HTTP 代理干扰（内网 IP 无需走代理）
    try:
        with httpx.Client(timeout=2.0, trust_env=False) as client:
            r = client.get(url)
            return r.status_code < 500
    except Exception:  # noqa: BLE001
        return False


@router.get("/api/health")
def health() -> dict:
    """平台 + 依赖（Javert / reconfirm / DB）可达性。"""
    settings = get_settings()
    db_ok = True
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception:  # noqa: BLE001
        db_ok = False

    deps = {
        "db": db_ok,
        "javert": _probe_http(f"{settings.javert_url}/docs"),
        "reconfirm": _probe_http(f"{settings.reconfirm_url}/docs"),
    }
    return {
        "status": "ok" if db_ok else "degraded",
        "version": settings.system_version,
        "dependencies": deps,
    }
