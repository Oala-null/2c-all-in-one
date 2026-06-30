"""EngineAdapter 契约（任务 2.1，capability: engine-adapter）。

新接一个公司产品 = 实现这 6 个方法并注册；平台其余组件（前端、体验码、
token 钱包、normalizer 流水线、任务编排）零改动。
"""
from __future__ import annotations

from collections.abc import Callable
from typing import Any, Protocol, runtime_checkable

from sqlalchemy.orm import Session

from app.schemas.engine import EngineMeta
from app.schemas.finding import UnifiedFinding
from app.schemas.form import FormSchema


class EngineContext:
    """适配器运行上下文：DB 会话 + 当前主体可见范围（病案白名单等）。"""

    def __init__(
        self,
        db: Session,
        patient_whitelist: list[str] | None = None,
        account_id: str | None = None,
    ) -> None:
        self.db = db
        self.patient_whitelist = patient_whitelist
        self.account_id = account_id


@runtime_checkable
class EngineAdapter(Protocol):
    """引擎适配器协议——恰好 6 个方法。"""

    id: str

    def meta(self) -> EngineMeta:
        """引擎市场卡片元信息（名/图标/主题色/特性）。"""

    def menu_schema(self, ctx: EngineContext) -> FormSchema:
        """点菜动态表单契约，驱动前端任务向导。"""

    def build_request(self, task_config: dict) -> dict:
        """校验点菜配置 → 引擎请求载荷。非法配置抛 ValueError。"""

    def run(
        self,
        patient_id: str,
        request: dict,
        on_progress: Callable[[int, str], None],
    ) -> Any:
        """调用外部引擎，返回原始结果。on_progress(进度0-100, 文案)。"""

    def normalize(self, raw: Any, context: EngineContext) -> list[UnifiedFinding]:
        """引擎原始结果 → 统一三档疑点列表。"""

    def count_units(self, task_config: dict, ctx: EngineContext) -> int:
        """该任务预估 output token 成本（用于钱包预扣判定）。"""
