"""引擎注册表（任务 2.2）：按 engine id 解析，未知 id 报错。"""
from __future__ import annotations

from app.engines.base import EngineAdapter


class EngineNotFoundError(KeyError):
    """未知 engine id。"""


class EngineRegistry:
    """适配器注册表。注册即上架引擎市场 + 可在任务向导选中。"""

    def __init__(self) -> None:
        self._adapters: dict[str, EngineAdapter] = {}

    def register(self, adapter: EngineAdapter) -> None:
        if adapter.id in self._adapters:
            raise ValueError(f"引擎 id 重复注册: {adapter.id}")
        self._adapters[adapter.id] = adapter

    def resolve(self, engine_id: str) -> EngineAdapter:
        try:
            return self._adapters[engine_id]
        except KeyError as exc:
            raise EngineNotFoundError(f"未知引擎 id: {engine_id}") from exc

    def list_ids(self) -> list[str]:
        return list(self._adapters)

    def all(self) -> list[EngineAdapter]:
        return list(self._adapters.values())


def build_default_registry() -> EngineRegistry:
    """构建默认注册表（Javert 监管 + DRG-Reconfirm 编码反查 + DIP/DRG 分组测算）。"""
    from app.engines.grouping import GroupingAdapter
    from app.engines.javert import JavertAdapter
    from app.engines.reconfirm import ReconfirmAdapter

    registry = EngineRegistry()
    registry.register(JavertAdapter())
    registry.register(ReconfirmAdapter())
    registry.register(GroupingAdapter())
    return registry


# 进程内单例
_registry: EngineRegistry | None = None


def get_registry() -> EngineRegistry:
    global _registry
    if _registry is None:
        _registry = build_default_registry()
    return _registry
