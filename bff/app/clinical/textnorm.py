"""药名/费用名归一工具（端口自 Javert `tools.drug_audit_lookup` 的纯函数部分）。

fee_clean 剥费用名开头括号标记；kb_stem 剥剂型前后缀得 stem；code_match 国家码精确交集。
用于命中项目把 evidence 里的项名匹配到该病人实际 fee 行。
"""
from __future__ import annotations

import re
from typing import Any

# fee 名前缀标记：(基)(集)(国谈)… 半/全角括号都剥
_PREFIX_MARKER = re.compile(r"^[（(][^（()）]*[)）]")

# KB 通用名剂型前缀
_KB_PREFIX_TOKENS = ("注射用", "吸入用")

# KB 通用名剂型后缀（长 token 在前，贪心剥最长，反复剥）
_KB_SUFFIX_TOKENS = (
    "脂肪乳注射液", "脂肪乳", "肠溶胶囊", "肠溶片", "缓释胶囊", "缓释片",
    "分散片", "咀嚼片", "泡腾片", "口崩片", "干混悬剂", "混悬液",
    "口服溶液", "口服液", "软胶囊", "滴眼液", "滴鼻液", "喷雾剂",
    "吸入剂", "凝胶剂", "乳膏剂", "注射液", "颗粒剂", "颗粒",
    "胶囊", "片剂", "糖浆", "滴丸", "软膏", "乳膏", "凝胶",
    "片", "丸", "散", "栓",
)


def fee_clean(fee_name: str) -> str:
    """剥 fee 名开头的括号标记 (基)(集)(国谈) 等。"""
    s = (fee_name or "").strip()
    while True:
        m = _PREFIX_MARKER.match(s)
        if not m:
            break
        s = s[m.end():].strip()
    return s


def kb_stem(generic_name: str) -> str:
    """KB 通用名剥剂型前后缀得 stem（反复剥，stem 不低于 2 字）。"""
    s = (generic_name or "").strip()
    for p in _KB_PREFIX_TOKENS:
        if s.startswith(p) and len(s) - len(p) >= 2:
            s = s[len(p):]
    changed = True
    while changed:
        changed = False
        for suf in _KB_SUFFIX_TOKENS:
            if s.endswith(suf) and len(s) - len(suf) >= 2:
                s = s[: -len(suf)]
                changed = True
                break
    return s


def code_match(fee_codes: set[str], kb_code_set: set[str]) -> bool:
    """国家医保药品码精确交集非空 → 命中。"""
    return bool(fee_codes & kb_code_set)


def kb_entries(drug_val: Any) -> list[dict]:
    """取某通用名 entries（新版 {entries,codes} dict / 旧版即 list）。"""
    if isinstance(drug_val, dict):
        return drug_val.get("entries", []) or []
    return drug_val or []


def kb_codes(drug_val: Any) -> list[str]:
    """取某通用名国家药品码列表（旧版无 codes → 空）。"""
    if isinstance(drug_val, dict):
        return drug_val.get("codes", []) or []
    return []
