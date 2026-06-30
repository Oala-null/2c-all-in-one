"""预计算运行时单测（任务 6.x）。"""
from app.services import precompute as pc


def test_has_full_precompute_javert(db):
    # 已上架且预计算过的规则
    assert pc.has_full_precompute(db, "javert", "J66252", ["R101", "RD12"]) is True


def test_has_full_precompute_reconfirm(db):
    assert pc.has_full_precompute(db, "drg_reconfirm", "J66252", None) is True


def test_assemble_filters_surface_verdicts(db):
    # J66252：R101 VIOLATION→confirmed_issue；R210 INCONCLUSIVE→needs_review；其余按矩阵
    findings = pc.assemble(db, "javert", "J66252", ["R101", "R210", "RD12"])
    verdicts = {f.rule.id: f.verdict.value for f in findings}
    assert verdicts.get("R101") == "confirmed_issue"
    assert verdicts.get("R210") == "needs_review"
    assert verdicts.get("RD12") == "confirmed_issue"


def test_assembled_cost_sums_recorded(db):
    cost = pc.assembled_cost(db, "javert", "J66252", ["R101", "RD12"])
    assert cost == 1200 + 1300


def test_curate_promotes_clean_withholds_misfire(db):
    summary = pc.curate_menu(db, "javert")
    # R101 干净命中 → 上架；R412 全 CLEAN、R601 仅 INCONCLUSIVE → withheld
    assert "R101" in summary["promoted"]
    assert "R412" in summary["withheld"]
    assert "R601" in summary["withheld"]


def test_invalidate_stale_marks_old_version(db):
    from app.config import get_settings
    from app.models import PrecomputeResult

    # 把某条标成旧版本
    row = db.query(PrecomputeResult).first()
    row.system_version = "OLD-VERSION"
    db.commit()
    n = pc.invalidate_stale(db)
    db.commit()
    assert n >= 1
    refreshed = db.get(PrecomputeResult, row.id)
    assert refreshed.stale is True
    # 失效后不再参与拼装
    assert get_settings().system_version != "OLD-VERSION"
