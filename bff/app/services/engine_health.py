"""引擎在线探活（US-005）。

给前端「引擎在线/离线 + 延迟」用于按钮置灰；给 live worker 做硬门（离线即明确失败，绝不 mock）。
只探有真实 HTTP 端点的引擎（javert / drg_reconfirm）；stub 引擎（dip_grouping）无端点、不在此列。

短 TTL 缓存（默认 10s）：避免 `/api/patients` / 频繁轮询每次都真探，引擎状态也不会秒级翻转。
"""
from __future__ import annotations

import time
from datetime import datetime, timezone

import httpx

from app.config import get_settings

# engine_id -> 探活 URL 构造（/docs 探活，<500 视为在线）
_ENGINE_URLS = {
    "javert": lambda s: f"{s.javert_url}/docs",
    "drg_reconfirm": lambda s: f"{s.reconfirm_url}/docs",
}

_TTL_SECONDS = 10.0
_cache: tuple[float, dict[str, dict]] | None = None


def has_endpoint(engine_id: str) -> bool:
    """该引擎是否走真实 HTTP 端点（需在线门）。stub 引擎返回 False。"""
    return engine_id in _ENGINE_URLS


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _probe(url: str) -> tuple[bool, int | None]:
    # trust_env=False：直连内网引擎，不受系统 HTTP 代理干扰
    t0 = time.monotonic()
    try:
        with httpx.Client(timeout=2.0, trust_env=False) as client:
            r = client.get(url)
            online = r.status_code < 500
    except Exception:  # noqa: BLE001
        return False, None
    return online, round((time.monotonic() - t0) * 1000)


def engine_status(engine_id: str) -> dict:
    """单引擎实时探活（不走缓存）。"""
    builder = _ENGINE_URLS.get(engine_id)
    if builder is None:
        return {"engine_id": engine_id, "online": False, "latency_ms": None, "checked_at": _now_iso()}
    online, latency = _probe(builder(get_settings()))
    return {"engine_id": engine_id, "online": online, "latency_ms": latency, "checked_at": _now_iso()}


def all_statuses(force: bool = False) -> dict[str, dict]:
    """全部带端点引擎的在线状态（TTL 缓存）。"""
    global _cache
    now = time.monotonic()
    if not force and _cache is not None and (now - _cache[0]) < _TTL_SECONDS:
        return _cache[1]
    statuses = {eid: engine_status(eid) for eid in _ENGINE_URLS}
    _cache = (now, statuses)
    return statuses


def is_online(engine_id: str) -> bool:
    """live worker 门用：有端点且探活在线才 True；无端点引擎（stub）视为 True（不拦）。"""
    if not has_endpoint(engine_id):
        return True
    return all_statuses().get(engine_id, {}).get("online", False)


def reset_cache() -> None:
    global _cache
    _cache = None
