"""UnifiedFinding —— 引擎无关统一疑点（任务 5.1，capability: unified-finding）。

每个引擎的 normalize() 都映射成这一种结构。C 端只认它。
"""
from __future__ import annotations

from pydantic import BaseModel, Field

from app.schemas.common import Evidence, RuleRef, Verdict


class UnifiedFinding(BaseModel):
    """统一疑点。

    必填：engine / finding_id / patient_id / verdict / confidence / summary / reasoning /
          evidence[] / cost_tokens / raw_ref；rule 对无规则引擎可为 None。
    """

    engine: str = Field(description="引擎 id，如 javert / drg_reconfirm")
    finding_id: str = Field(description="疑点唯一 id")
    patient_id: str
    verdict: Verdict = Field(description="统一三档")
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    rule: RuleRef | None = Field(default=None, description="规则引用；无规则引擎为 None")
    summary: str = Field(description="一句话摘要（C 端卡片标题）")
    reasoning: str = Field(default="", description="推理依据")
    evidence: list[Evidence] = Field(default_factory=list, description="双链证据")
    gate_tag: str | None = Field(default=None, description="门控标记（Javert：缺文书/单次放过/低置信降级）")
    cost_tokens: int = Field(description="该疑点对应的 output token 成本（计量必填）")
    raw_ref: str = Field(description="回指引擎原始记录的指针（审计/举证必填）")
    trace: dict | None = Field(default=None, description="可选推理 trace")
