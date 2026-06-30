"""字段映射适配层 —— 可换源的临床数据契约（US-001）。

集中定义**每个源**的：文件名、病人键列、键匹配方式、中文列→规范英文 key 别名。
loader / overview / hit_resolver 一律走这里取元数据，**不在业务代码里散落硬编码列名**。
将来接「统一数据中台」（不同字段映射）时，只改本文件即可，业务层零改动。

实测表头依据（`Javert/data/`）：
  - 文书 case_notes.csv  : 住院号, 事件时间, 阶段, 子阶段, 内容, 来源文件（中文列，键=住院号 精确）
  - 费用 shi_fee.csv     : bah, fee_ocur_time, cnt, pric, det_item_fee_sumamt, med_list_codg,
                           medins_list_codg, medins_list_name, prodname, spec, medins_chrgitm_type …
                           （英文列，键=bah 复合串如 "H31010600042-J13365" → 包含匹配）
  - 检验 sy_检验.csv      : 键=zyh（住院号），report_dt / result / rpt_itemname / …（US-002 用）
  - 检查 sy_patient_examination.csv : 键=zyh，reportDate / checkConclusion / …（US-002 用）
  - 首页·诊断 shi_zd.xls / 首页·手术 shi_ss.xls : 键=住院号/id（US-003 用）
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class MatchMode(str, Enum):
    """病人键匹配方式。"""

    EXACT = "exact"        # 列值 strip 后 == patient_id（文书/检验/检查/首页）
    CONTAINS = "contains"  # 列值 包含 patient_id（费用 bah 是复合串）


@dataclass(frozen=True)
class SourceSpec:
    """一个临床数据源的接入契约。"""

    key: str                              # 逻辑源名：notes/fees/lab/exam/dx/surgery
    filename: str                         # 相对 BFF_CLINICAL_DATA_DIR 的文件名
    patient_key: str                      # 病人键所在列
    match: MatchMode                      # 键匹配方式
    column_aliases: dict[str, str] = field(default_factory=dict)  # 原始列 → 规范英文 key

    def rename_map(self) -> dict[str, str]:
        """仅返回该源实际声明的列别名（loader 用 df.rename 时按存在列过滤）。"""
        return dict(self.column_aliases)


# ===== 6 个源的接入契约（key/file/match 为骨架；列别名按需声明）=====

NOTES = SourceSpec(
    key="notes",
    filename="case_notes.csv",
    patient_key="住院号",
    match=MatchMode.EXACT,
    # 文书是中文列 → 规范英文 key（前端不直接吃中文列）
    column_aliases={
        "住院号": "patient_id",
        "事件时间": "ts",
        "阶段": "section",
        "子阶段": "subsection",
        "内容": "content",
        "来源文件": "source",
    },
)

FEES = SourceSpec(
    key="fees",
    filename="shi_fee.csv",
    patient_key="bah",
    match=MatchMode.CONTAINS,
    # 费用列本身已是英文规范名，无需改名（保持 verbatim 供编码富集/锚点比对）
    column_aliases={},
)

# —— 以下源在后续故事接入（US-002 检验/检查、US-003 首页）；此处先登记骨架 ——

LAB = SourceSpec(
    key="lab",
    filename="sy_检验.csv",
    patient_key="zyh",
    match=MatchMode.EXACT,
)

EXAM = SourceSpec(
    key="exam",
    filename="sy_patient_examination.csv",
    patient_key="zyh",
    match=MatchMode.EXACT,
)

# 首页两表病人键是 ba_id（复合串 "H31010600042-J61556 "），pid = 末段去空格。
# 不走 MatchMode（loader 是一次性全表建索引而非逐病人过滤），列检测在 case_home 内做容错。
DX = SourceSpec(
    key="dx",
    filename="shi_zd.xls",
    patient_key="ba_id",
    match=MatchMode.EXACT,
)

SURGERY = SourceSpec(
    key="surgery",
    filename="shi_ss.xls",
    patient_key="ba_id",
    match=MatchMode.EXACT,
)


# 全源登记表（按逻辑源名查 spec）
SOURCES: dict[str, SourceSpec] = {
    s.key: s for s in (NOTES, FEES, LAB, EXAM, DX, SURGERY)
}
