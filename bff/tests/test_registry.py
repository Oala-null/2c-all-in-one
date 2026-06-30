"""引擎注册表单测（任务 2.4）。"""
import pytest

from app.engines.base import EngineAdapter
from app.engines.registry import (
    EngineNotFoundError,
    EngineRegistry,
    build_default_registry,
)


def test_default_registry_has_three_engines():
    reg = build_default_registry()
    assert set(reg.list_ids()) == {"javert", "drg_reconfirm", "dip_grouping"}


def test_resolve_known_engine():
    reg = build_default_registry()
    adapter = reg.resolve("javert")
    assert adapter.id == "javert"
    # 适配器满足 6 方法协议
    assert isinstance(adapter, EngineAdapter)


def test_unknown_id_rejected():
    reg = build_default_registry()
    with pytest.raises(EngineNotFoundError):
        reg.resolve("nope")


def test_duplicate_registration_rejected():
    reg = EngineRegistry()
    from app.engines.javert import JavertAdapter

    reg.register(JavertAdapter())
    with pytest.raises(ValueError):
        reg.register(JavertAdapter())
