"""种子脚本：构建可直接演示的数据库。

- 预置 demo 病案（含 current_filing）+ Javert 规则菜单
- 内部员工账户（演示控制台）
- 一个 demo 体验码（含预装菜 preset_menu）
- mock 预计算（Javert × 病案 + reconfirm 盲评）+ 策展验证门

用法：python -m app.seed
"""
from __future__ import annotations

from app.config import get_settings
from app.db import SessionLocal, init_db
from app.models import (
    Account,
    CreditPack,
    DemoPatient,
    ExperienceCode,
    MenuRule,
    PricingCatalog,
)
from app.services import auth as auth_svc
from app.services import experience_code as code_svc
from app.services import precompute as precompute_svc
from precompute import store
from precompute.mock_data import (
    load_demo_patients,
    load_javert_rules,
    synth_javert_result,
    synth_reconfirm_response,
)


# 补充 demo 病案（mock_data 仅 3 个，凑齐 PRD 指定的 6 个；真实 current_filing 由 US-013 真预计算补）
EXTRA_DEMO_PATIENTS = [
    {"patient_id": "J40485", "name": "备用测试患者", "dept": "综合", "current_filing": {}},
    {"patient_id": "K33745", "name": "编码工作站患者", "dept": "病案科", "current_filing": {}},
    {"patient_id": "J13365", "name": "骨科患者", "dept": "骨科", "current_filing": {}},
]

# 定价目录默认值（OQ-1：数值待真实 token 实测后回填）。value_credit 单位=积分/个疑点。
DEFAULT_PRICING = [
    {"engine_id": "javert", "module_id": "fee_compliance", "module_name": "费用合规监测",
     "base_credit_per_case": 5, "token_markup": 1.5, "vconf": 50, "vrev": 15, "vinfo": 0},
    {"engine_id": "javert", "module_id": "diag_rationality", "module_name": "诊疗合理性审核",
     "base_credit_per_case": 5, "token_markup": 1.5, "vconf": 50, "vrev": 15, "vinfo": 0},
    # reconfirm 纯算力费（D4）：review 准确率未保证，按 token 计价对用户透明；REJECT 不计疑点价值费
    {"engine_id": "drg_reconfirm", "module_id": "coding_audit", "module_name": "编码与分组审核",
     "base_credit_per_case": 3, "token_markup": 1.5, "vconf": 0, "vrev": 0, "vinfo": 0},
    {"engine_id": "dip_grouping", "module_id": "fee_special", "module_name": "费用专项分析",
     "base_credit_per_case": 5, "token_markup": 1.2, "vconf": 30, "vrev": 10, "vinfo": 0},
]

# RMB 积分包（OQ-2：定价/赠送比例待运营确认）。credits/bonus 单位=积分。
DEFAULT_CREDIT_PACKS = [
    {"id": "pack_99", "name": "入门包", "rmb_price": 99, "credits": 1000, "bonus_credits": 0, "sort_order": 1},
    {"id": "pack_499", "name": "标准包", "rmb_price": 499, "credits": 5000, "bonus_credits": 500, "sort_order": 2},
    {"id": "pack_1999", "name": "专业包", "rmb_price": 1999, "credits": 20000, "bonus_credits": 4000, "sort_order": 3},
]


def seed(with_precompute: bool = True) -> dict:
    init_db()
    db = SessionLocal()
    version = get_settings().system_version
    try:
        # 1) demo 病案（mock 3 个 + 补充 3 个 = 6 个）
        for p in [*load_demo_patients(), *EXTRA_DEMO_PATIENTS]:
            db.merge(DemoPatient(
                patient_id=p["patient_id"], name=p["name"], dept=p["dept"],
                current_filing=p.get("current_filing", {}), meta={},
            ))
        # 2) Javert 规则菜单（初始未上架，待策展门促成）
        rule_fix = {r["rule_id"]: r for r in load_javert_rules()}
        for r in rule_fix.values():
            db.merge(MenuRule(
                rule_id=r["rule_id"], engine_id="javert", group=r["group"],
                group_name=r["group_name"], name=r["name"], priority=r["priority"],
                status="ready", cost_tokens=r["cost_tokens"], in_menu=False, validated=False,
            ))
        # 2.5) 定价目录（DB 驱动，US-005）+ RMB 积分包（US-006），幂等 merge
        for pr in DEFAULT_PRICING:
            db.merge(PricingCatalog(
                id=f"price_{pr['engine_id']}_{pr['module_id']}",
                engine_id=pr["engine_id"], module_id=pr["module_id"], module_name=pr["module_name"],
                base_credit_per_case=pr["base_credit_per_case"], token_markup=pr["token_markup"],
                value_credit_confirmed=pr["vconf"], value_credit_review=pr["vrev"],
                value_credit_info=pr["vinfo"], active=True,
            ))
        for pk in DEFAULT_CREDIT_PACKS:
            db.merge(CreditPack(
                id=pk["id"], name=pk["name"], rmb_price=pk["rmb_price"],
                credits=pk["credits"], bonus_credits=pk["bonus_credits"],
                active=True, sort_order=pk["sort_order"],
            ))
        db.commit()

        # 3) 内部员工 + 演示控制台（幂等：已存在则复用，避免重复种）
        INTERNAL_NAME = "张三(售前)"
        acc = db.query(Account).filter(
            Account.kind == "internal", Account.name == INTERNAL_NAME
        ).first()
        if acc is None:
            acc, internal_token = auth_svc.create_internal_account(db, name=INTERNAL_NAME)
            db.commit()
        else:
            internal_token = auth_svc._issue_session(db, acc.id)  # 复用账户，发新会话
            db.commit()

        # 4) demo 体验码（含预装菜）；固定 code 对齐前端 /hub 的 DEFAULT_CODE，
        #    scope 含 dip_grouping，使新分组引擎在演示中可见。idempotent upsert（不删，避免 FK）。
        DEMO_CODE = "TRIAL-PKDP-F3VC-VTQB"
        SCOPE = ["javert", "drg_reconfirm", "dip_grouping"]
        WHITELIST = ["J66252", "K03341"]
        PRESET = {"engine": "javert", "patient_id": "J66252", "rules": ["R101", "RD12"]}
        ec = db.query(ExperienceCode).filter(ExperienceCode.code == DEMO_CODE).first()
        if ec is None:
            ec = code_svc.create_code(
                db,
                created_by=acc.id,
                customer_name="上海十院意向客户",
                customer_role="yljg",
                scope_engines=SCOPE,
                patient_whitelist=WHITELIST,
                quota_tokens=5_000_000,  # 分层计价下每任务约百级积分(×1000 token)，给足演示额度
                valid_days=7,
                preset_menu=PRESET,
            )
            ec.code = DEMO_CODE
        else:
            ec.scope_engines = SCOPE
            ec.patient_whitelist = WHITELIST
            ec.preset_menu = PRESET
        db.commit()

        summary = {}
        if with_precompute:
            rules = db.query(MenuRule).filter(MenuRule.engine_id == "javert").all()
            # 仅对有 mock 数据的病案做 mock 预计算；补充病案留给 US-013 真预计算
            mock_map = {p["patient_id"]: p for p in load_demo_patients()}
            patients = [p for p in db.query(DemoPatient).all() if p.patient_id in mock_map]
            # Javert：病案 × 规则。跳过 DB 里存在但本地 fixture 无的历史漂移规则（如 142 上
            # 旧种子留下的 R103 等），避免 KeyError 中断整个 seed（否则后续策展门跑不到 → 菜单空）。
            for p in patients:
                for rule in rules:
                    fix = rule_fix.get(rule.rule_id)
                    if fix is None:
                        continue
                    audit = synth_javert_result(p.patient_id, fix)
                    store.upsert_javert(db, audit, rule, version)
            # reconfirm：每病案一次盲评
            for p in patients:
                store.upsert_reconfirm(db, synth_reconfirm_response(mock_map[p.patient_id]), p, version)
            db.commit()
            # 策展验证门
            summary = precompute_svc.curate_menu(db, "javert")
            db.commit()

        result = {
            "internal_token": internal_token,
            "internal_account_id": acc.id,
            "demo_code": ec.code,
            "demo_code_quota": ec.quota_tokens,
            "menu_promoted": summary.get("promoted", []),
            "menu_withheld": summary.get("withheld", []),
        }
        return result
    finally:
        db.close()


if __name__ == "__main__":
    info = seed()
    print("=" * 60)
    print("✅ 种子完成")
    print(f"  内部员工 token : {info['internal_token']}")
    print(f"  内部员工 acc   : {info['internal_account_id']}")
    print(f"  demo 体验码    : {info['demo_code']}  (额度 {info['demo_code_quota']} token)")
    print(f"  上架规则       : {info['menu_promoted']}")
    print(f"  暂不上架       : {info['menu_withheld']} (策展门拦下：误判/空命中)")
    print("=" * 60)
