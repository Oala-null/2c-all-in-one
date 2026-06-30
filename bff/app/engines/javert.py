"""Javert 智能审核适配器（任务 3.1-3.5，capability: engine-adapter）。

点菜：用户勾选规则子集 → 跑审核 → 取 VIOLATION/INCONCLUSIVE 疑点（丢 CLEAN）。
"""
from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

import httpx

from app.config import get_settings
from app.engines.base import EngineContext
from app.engines.normalizers import normalize_javert
from app.engines.patient_source import patient_options as _shared_patient_options
from app.models import MenuRule, PrecomputeResult
from app.schemas.engine import EngineMeta
from app.schemas.finding import UnifiedFinding
from app.schemas.form import FormField, FormGroup, FormOption, FormSchema


class JavertAdapter:
    """Javert 引擎适配器。"""

    id = "javert"

    # ---- 1) meta ----
    def meta(self) -> EngineMeta:
        return EngineMeta(
            id=self.id,
            name="Javert 智能审核",
            description="LLM + 规则引擎的医保违规审核：点菜勾选规则子集，秒出确认疑点与待核项。",
            icon="ShieldCheck",
            color="#8b5cf6",  # 紫
            features=["规则点菜（M1-M8）", "违规精准定位", "双链证据", "三档疑点徽章"],
        )

    # ---- 2) menu_schema：规则多选树（按 M1-M8 分组）+ 病案选择 ----
    def menu_schema(self, ctx: EngineContext) -> FormSchema:
        q = ctx.db.query(MenuRule).filter(
            MenuRule.engine_id == self.id, MenuRule.in_menu == True
        )
        groups_map: dict[str, FormGroup] = {}
        for rule in q.order_by(MenuRule.group, MenuRule.rule_id).all():
            g = groups_map.get(rule.group)
            if g is None:
                g = FormGroup(id=rule.group, name=f"{rule.group} {rule.group_name}".strip())
                groups_map[rule.group] = g
            g.options.append(
                FormOption(
                    value=rule.rule_id,
                    label=f"{rule.rule_id} {rule.name}".strip(),
                    hint=rule.priority,
                    cost_tokens=rule.cost_tokens,
                )
            )

        return FormSchema(
            engine_id=self.id,
            title="Javert 点菜：选病案 + 勾选规则",
            fields=[
                FormField(
                    key="patient_id",
                    type="patient_select",
                    label="选择病案",
                    options=_patient_options(ctx),
                ),
                FormField(
                    key="rules",
                    type="rule_multiselect_tree",
                    label="勾选审核规则",
                    groups=list(groups_map.values()),
                ),
            ],
        )

    # ---- 3) build_request：校验点菜规则集 → {rules:[...]} ----
    def build_request(self, task_config: dict) -> dict:
        patient_id = task_config.get("patient_id")
        if not patient_id:
            raise ValueError("缺少 patient_id")
        rules = task_config.get("rules") or []
        if not rules:
            raise ValueError("至少勾选一条规则")
        if not isinstance(rules, list):
            raise ValueError("rules 必须是规则 id 列表")
        return {"patient_id": patient_id, "rules": list(rules)}

    # ---- 4) run：调 Javert POST /run-batch（SSE 中继）—— 依赖 Q6 外部 change ----
    def run(
        self,
        patient_id: str,
        request: dict,
        on_progress: Callable[[int, str], None],
    ) -> Any:
        """调 Javert 批量端点，中继 SSE，收集 result 事件为 AuditResult dict 列表。

        注：`POST /run-batch` 为 Javert 侧外部 change（Q6），本适配器按约定契约对接。
        """
        settings = get_settings()
        rules: list[str] = request["rules"]
        results: list[dict] = []
        url = f"{settings.javert_url}/api/audit/run-batch"
        payload = {"patient_id": patient_id, "rules": rules}

        with httpx.Client(timeout=settings.engine_timeout) as client:
            with client.stream("POST", url, json=payload) as resp:
                resp.raise_for_status()
                event = None
                for line in resp.iter_lines():
                    if not line:
                        continue
                    if line.startswith("event:"):
                        event = line[len("event:"):].strip()
                    elif line.startswith("data:"):
                        data = line[len("data:"):].strip()
                        if event == "result":
                            results.append(json.loads(data))
                        elif event == "trace":
                            try:
                                msg = json.loads(data).get("msg", "")
                            except json.JSONDecodeError:
                                msg = data
                            done = len(results)
                            pct = min(99, int(done / max(1, len(rules)) * 100))
                            on_progress(pct, msg)
        on_progress(100, "完成")
        return results

    # ---- 5) normalize：逐条 AuditResult → UnifiedFinding（CLEAN 丢弃） ----
    def normalize(self, raw: Any, context: EngineContext) -> list[UnifiedFinding]:
        rule_meta = {
            r.rule_id: (r.name, f"{r.group} {r.group_name}".strip())
            for r in context.db.query(MenuRule).filter(MenuRule.engine_id == self.id).all()
        }
        findings: list[UnifiedFinding] = []
        for item in raw or []:
            rid = item.get("rule_id", "")
            name, category = rule_meta.get(rid, ("", ""))
            f = normalize_javert(
                item,
                rule_name=name,
                rule_category=category,
                cost_tokens=int(item.get("cost_tokens", 0) or 0),
                raw_ref=item.get("run_id", "") or "",
            )
            if f is not None:
                findings.append(f)
        return findings

    # ---- 6) count_units：Σ 各规则 cost_tokens ----
    def count_units(self, task_config: dict, ctx: EngineContext) -> int:
        patient_id = task_config.get("patient_id", "")
        rules: list[str] = task_config.get("rules") or []
        total = 0
        for rid in rules:
            pre = (
                ctx.db.query(PrecomputeResult)
                .filter(
                    PrecomputeResult.engine_id == self.id,
                    PrecomputeResult.patient_id == patient_id,
                    PrecomputeResult.rule_id == rid,
                )
                .first()
            )
            if pre is not None:
                total += pre.cost_tokens
            else:
                mr = ctx.db.get(MenuRule, rid)
                total += mr.cost_tokens if mr else 0
        return total


def _patient_options(ctx: EngineContext) -> list[FormOption]:
    """病案下拉项（受白名单约束）：全量花名册（本地 CSV/demo 回退，US-001/002）∪ 当前租户上传病案（US-011）。"""
    return _shared_patient_options(ctx)
