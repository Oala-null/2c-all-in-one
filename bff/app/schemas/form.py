"""FormSchema —— menu_schema() 产出的前端动态表单契约（任务 2.3）。

前端任务向导用一个共享的 schema 驱动渲染器渲染所有引擎的配置步，
而非每引擎硬编码表单：
- Javert  → 规则多选树（按 M1-M8 分组）
- Reconfirm → 仅选病案（无额外配置项）
"""
from __future__ import annotations

from pydantic import BaseModel, Field


class FormOption(BaseModel):
    """单个可选项（如一条规则）。"""

    value: str
    label: str
    hint: str = ""          # 如 priority / 命中说明
    cost_tokens: int = 0    # 该项预估成本（菜单展示）


class FormGroup(BaseModel):
    """可选项分组（如 Javert 的 M1-M8 一组）。"""

    id: str
    name: str
    options: list[FormOption] = Field(default_factory=list)


class FormField(BaseModel):
    """一个表单字段。type 决定前端用哪种控件渲染。"""

    key: str
    type: str  # patient_select / rule_multiselect_tree
    label: str
    required: bool = True
    # patient_select 用 options；rule_multiselect_tree 用 groups
    options: list[FormOption] = Field(default_factory=list)
    groups: list[FormGroup] = Field(default_factory=list)


class FormSchema(BaseModel):
    """完整动态表单契约。"""

    engine_id: str
    title: str
    fields: list[FormField] = Field(default_factory=list)
