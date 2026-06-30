"""跨引擎公共枚举与证据结构（capability: unified-finding 基元）。"""
from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field


class Verdict(str, Enum):
    """统一三档判定（D6）。C 端徽章/筛选/跨引擎统计只认这三档。"""

    CONFIRMED_ISSUE = "confirmed_issue"  # 确认疑点（Javert VIOLATION / reconfirm REJECT）
    NEEDS_REVIEW = "needs_review"        # 待核（Javert INCONCLUSIVE / reconfirm 编码差异）
    INFO = "info"                        # 提示性信息


class Evidence(BaseModel):
    """双链证据条目（对标 Javert Evidence：source/locator/text/anchor）。"""

    source: str = Field(description="证据来源，如 fee / note / coding / drug_indication")
    locator: str = Field(default="", description="定位，如行号/小节名/编码槽位")
    text: str = Field(description="证据摘录")
    anchor: dict | None = Field(default=None, description="精确锚点（可选，magic-link 跳转高亮用）")


class RuleRef(BaseModel):
    """规则引用（无规则引擎如 reconfirm 可为 None）。"""

    id: str
    name: str = ""
    category: str = ""  # M1-M8 组名 / 编码差异类别
