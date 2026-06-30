"""DIP/DRG 分组 + 盈亏测算适配器（第 6 个 EngineAdapter）。

设计要点（见 design/redesign_clinician_2c.md · P3）：
- 真正的分组器是「同事的外部服务」，工作区内尚无实现。本适配器：
    * grouping_stub=False → 调外部 grouping_url（契约见下方 run() 注释），热插拔；
    * grouping_stub=True  → 用内置 stub 做「病种匹配 + 分值×点值」测算。
- 支付公式是真实机制（预测支付 = 病种分值 × 地区点值），但 stub 的
  分值表 / 点值 / 参考费用是占位值，输出全程标注「测算」，绝不冒充真值。
- 与 reconfirm/Javert 不同，分组结果天然是 info（本单进哪个病种、医保大概付多少），
  仅在「超支预警」时升级为 confirmed_issue。
"""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

import httpx

from app.config import get_settings
from app.engines.base import EngineContext
from app.engines.javert import _patient_options
from app.engines.normalizers import normalize_grouping
from app.models import DemoPatient, PrecomputeResult
from app.schemas.engine import EngineMeta
from app.schemas.finding import UnifiedFinding
from app.schemas.form import FormField, FormSchema

# 分组测算单次成本（确定性，远低于 LLM 引擎）
GROUPING_DEFAULT_COST = 1500

# 超支预警阈值：实际费用超过预测支付该比例 → 升级为 confirmed_issue
OVERRUN_RATIO = 0.10

# —— 内置 stub 病种表（占位，对接正式分组器后由其替代）——
# ICD-10 前缀 → (DIP 病种名, 病种分值, 参考实际费用/元)
_STUB_DIP_TABLE: dict[str, tuple[str, float, float]] = {
    "C73": ("甲状腺恶性肿瘤·甲状腺切除术", 285.0, 27000.0),
    "E05": ("甲状腺功能亢进症·药物治疗", 78.0, 9000.0),
    "E04": ("结节性甲状腺肿·甲状腺部分切除", 196.0, 19500.0),
    "I21": ("急性心肌梗死·介入治疗", 420.0, 41000.0),
    "I63": ("脑梗死·内科治疗", 165.0, 17500.0),
}
_STUB_DEFAULT = ("未知病种（待分组器确认）", 100.0, 12000.0)


def _stub_group(main_dx_code: str) -> tuple[str, float, float]:
    code = (main_dx_code or "").upper()
    for prefix, row in _STUB_DIP_TABLE.items():
        if code.startswith(prefix):
            return row
    return _STUB_DEFAULT


class GroupingAdapter:
    """DIP/DRG 分组 + 盈亏测算引擎适配器。"""

    id = "dip_grouping"

    # ---- 1) meta ----
    def meta(self) -> EngineMeta:
        return EngineMeta(
            id=self.id,
            name="DIP/DRG 分组测算",
            description="预测本次住院入哪个病种/分组，按分值×地区点值测算医保支付与盈亏，提示超支与高套低编风险。",
            icon="Boxes",
            color="#10b981",  # 绿
            features=["病种/分组预测", "医保支付测算", "盈亏(结余/超支)", "超支预警"],
        )

    # ---- 2) menu_schema：仅选病案（分组输入取自病案首页/费用） ----
    def menu_schema(self, ctx: EngineContext) -> FormSchema:
        return FormSchema(
            engine_id=self.id,
            title="DIP/DRG 分组测算：选病案即可",
            fields=[
                FormField(
                    key="patient_id",
                    type="patient_select",
                    label="选择病案（分组输入取自病案首页主诊断/主手术）",
                    options=_patient_options(ctx),
                ),
            ],
        )

    # ---- build_request ----
    def build_request(self, task_config: dict) -> dict:
        patient_id = task_config.get("patient_id")
        if not patient_id:
            raise ValueError("缺少 patient_id")
        return {"patient_id": patient_id}

    # ---- 3) run：外部分组器优先，stub 兜底 ----
    def run(
        self,
        patient_id: str,
        request: dict,
        on_progress: Callable[[int, str], None],
    ) -> Any:
        """返回分组结果 dict：
          {patient_id, dip_code, dip_name, point(分值), point_value(点值),
           predicted_payment(预测支付), actual_fee(实际费用), profit_loss(盈亏=支付-费用),
           is_stub(bool), _cost_tokens}
        外部分组器契约（grouping_stub=False 时 POST {grouping_url}/api/group）：
          req  {patient_id, main_diagnosis:{code,name}, surgeries:[{code,name}], total_fee?}
          resp {dip_code, dip_name, point, point_value, predicted_payment, actual_fee, ...}
        """
        settings = get_settings()
        on_progress(15, "读取病案首页与费用")

        # 取病案首页主诊断（分组关键输入）
        from app.db import SessionLocal
        db = SessionLocal()
        try:
            patient = db.get(DemoPatient, patient_id)
            filing = (patient.current_filing if patient else {}) or {}
        finally:
            db.close()
        main_dx = (filing.get("main_diagnosis") or {})
        main_dx_code = main_dx.get("code", "") or ""

        if not settings.grouping_stub:
            # —— 热插拔：调同事的正式分组器 ——
            on_progress(40, "提交外部分组器")
            try:
                with httpx.Client(timeout=settings.engine_timeout) as client:
                    resp = client.post(
                        f"{settings.grouping_url}/api/group",
                        json={
                            "patient_id": patient_id,
                            "main_diagnosis": main_dx,
                            "surgeries": filing.get("surgeries") or [],
                        },
                    )
                    resp.raise_for_status()
                    data = resp.json()
                data.setdefault("patient_id", patient_id)
                data.setdefault("is_stub", False)
                data.setdefault("_cost_tokens", GROUPING_DEFAULT_COST)
                on_progress(100, "分组完成")
                return data
            except Exception:  # noqa: BLE001  外部不可达 → 退回 stub，保证可演示
                on_progress(60, "外部分组器不可达，回退测算")

        # —— stub 测算（分值×点值机制真实，数值占位）——
        on_progress(70, "分值×点值测算")
        dip_name, point, ref_fee = _stub_group(main_dx_code)
        point_value = settings.dip_point_value
        predicted = round(point * point_value, 2)
        actual = round(ref_fee, 2)
        on_progress(100, "测算完成（stub）")
        return {
            "patient_id": patient_id,
            "dip_code": f"DIP-{(main_dx_code or 'NA')[:5]}",
            "dip_name": dip_name,
            "point": point,
            "point_value": point_value,
            "predicted_payment": predicted,
            "actual_fee": actual,
            "profit_loss": round(predicted - actual, 2),
            "is_stub": True,
            "_cost_tokens": GROUPING_DEFAULT_COST,
        }

    # ---- 4) normalize：分组结果 → info(病种/支付/盈亏) + 超支时 confirmed_issue ----
    def normalize(self, raw: Any, context: EngineContext) -> list[UnifiedFinding]:
        cost = int((raw.get("_cost_tokens") if isinstance(raw, dict) else 0) or GROUPING_DEFAULT_COST)
        return normalize_grouping(raw, cost_tokens=cost, overrun_ratio=OVERRUN_RATIO)

    # ---- count_units：分组测算成本（命中预计算取其值，否则默认） ----
    def count_units(self, task_config: dict, ctx: EngineContext) -> int:
        patient_id = task_config.get("patient_id", "")
        pre = (
            ctx.db.query(PrecomputeResult)
            .filter(
                PrecomputeResult.engine_id == self.id,
                PrecomputeResult.patient_id == patient_id,
            )
            .first()
        )
        return pre.cost_tokens if pre else GROUPING_DEFAULT_COST
