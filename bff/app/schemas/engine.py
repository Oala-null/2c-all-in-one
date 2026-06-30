"""引擎元信息（meta() 产出）—— 驱动引擎市场卡片。"""
from __future__ import annotations

from pydantic import BaseModel


class EngineMeta(BaseModel):
    """引擎市场卡片元信息。"""

    id: str
    name: str
    description: str
    icon: str
    color: str  # 卡片主题色（Javert 紫 / DRG-DIP 青）
    features: list[str] = []
