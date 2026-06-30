"""pytest 公共夹具：每测试一个全新种子库 + TestClient。"""
from __future__ import annotations

import os
import tempfile

# 必须在导入 app 之前指向独立测试库
os.environ["BFF_DB_URL"] = "sqlite:///./test_bff.db"
os.environ.setdefault("BFF_SYSTEM_VERSION", "v1-test")
os.environ.setdefault("BFF_CREDIT_RATIO", "1000")
# 引擎供数桥 overlay 写到临时目录，避免入库测试污染仓库（默认 ./_engine_overlay）
os.environ.setdefault("BFF_JAVERT_OVERLAY_DIR", tempfile.mkdtemp(prefix="bff_overlay_j_"))
os.environ.setdefault("BFF_RECONFIRM_DATA_DIR", tempfile.mkdtemp(prefix="bff_overlay_r_"))
# 默认让花名册回退 demo 种子（测试确定性、跨机一致）；test_patients 用 fixture CSV 显式覆盖。
os.environ.setdefault("BFF_ROSTER_DATA_ROOT", "/nonexistent-roster-default-xyz")
# 计费测试需真实扣减，故测试默认关演示免单；US-004 专项测试自行打开（app 运行时默认开）。
os.environ.setdefault("BFF_DEMO_FREE_LIVE", "false")

import pytest  # noqa: E402

from app.config import get_settings  # noqa: E402

get_settings.cache_clear()


@pytest.fixture(autouse=True)
def _reset_caches():
    """每测试重置花名册 + 引擎在线缓存，避免跨测试污染。"""
    from app.services.engine_health import reset_cache as reset_engine_health
    from app.services.roster import reset_roster_cache

    reset_roster_cache()
    reset_engine_health()
    yield
    reset_roster_cache()
    reset_engine_health()


@pytest.fixture()
def seed_info():
    """重建表 + mock 种子（含预计算 + 策展）。返回种子摘要。"""
    from app.db import Base, engine
    from app.seed import seed

    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    return seed(with_precompute=True)


@pytest.fixture()
def db(seed_info):
    """已种子库的 Session。"""
    from app.db import SessionLocal

    s = SessionLocal()
    try:
        yield s
    finally:
        s.close()


@pytest.fixture()
def client(seed_info):
    """TestClient（触发 lifespan：init_db + worker 池）。挂 seed_info 便于取 token/code。"""
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as c:
        c.seed_info = seed_info  # type: ignore[attr-defined]
        yield c


@pytest.fixture()
def trial_token(client):
    """用 demo 体验码进入，返回 trial 主体 token。"""
    code = client.seed_info["demo_code"]  # type: ignore[attr-defined]
    resp = client.post("/api/auth/experience-code", json={"code": code, "phone": "13800000000", "organization": "上海十院"})
    assert resp.status_code == 200, resp.text
    return resp.json()["token"]
