"""患者花名册 `GET /api/patients`（US-002）+ PatientRosterProvider（US-001）。"""
from __future__ import annotations

from pathlib import Path

import pytest

FIX = Path(__file__).parent / "fixtures" / "roster"
NONEXISTENT = "/nonexistent-roster-root-xyz"


def _clear_caches() -> None:
    from app.config import get_settings
    from app.services.roster import reset_roster_cache

    get_settings.cache_clear()
    reset_roster_cache()


@pytest.fixture()
def csv_roster(monkeypatch):
    """把 roster 四件套指向 fixture CSV（跨机确定性）。"""
    monkeypatch.setenv("BFF_ROSTER_NOTES_CSV", str(FIX / "case_notes.csv"))
    monkeypatch.setenv("BFF_ROSTER_FEE_CSV", str(FIX / "shi_fee.csv"))
    monkeypatch.setenv("BFF_ROSTER_ZD_CSV", str(FIX / "shi_zd.csv"))
    monkeypatch.setenv("BFF_ROSTER_SS_CSV", str(FIX / "shi_ss.csv"))
    _clear_caches()
    yield
    _clear_caches()


@pytest.fixture()
def demo_fallback(monkeypatch):
    """data_root 指向不存在目录 → 回退 DemoPatient 种子。"""
    monkeypatch.setenv("BFF_ROSTER_DATA_ROOT", NONEXISTENT)
    monkeypatch.delenv("BFF_ROSTER_NOTES_CSV", raising=False)
    monkeypatch.delenv("BFF_ROSTER_FEE_CSV", raising=False)
    monkeypatch.delenv("BFF_ROSTER_ZD_CSV", raising=False)
    monkeypatch.delenv("BFF_ROSTER_SS_CSV", raising=False)
    _clear_caches()
    yield
    _clear_caches()


@pytest.fixture()
def demo_free_on(monkeypatch):
    """打开演示免单（app 运行时默认开；测试默认关，本 fixture 显式开）。"""
    monkeypatch.setenv("BFF_DEMO_FREE_LIVE", "true")
    _clear_caches()
    yield
    _clear_caches()


def _saas_token(client) -> str:
    r = client.post("/api/auth/register", json={"phone": "13900000000", "name": "测试员", "org": "测试医院", "role": "yljg"})
    assert r.status_code == 200, r.text
    return r.json()["token"]


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


# ============================ CSV 路径 ============================

def test_provider_master_is_notes_intersect_fee(csv_roster, db):
    """master = 文书∩费用：P003 有费用无文书 → 被排除。"""
    from app.services.roster import get_roster_provider

    rows = {r.patient_id: r for r in get_roster_provider().list_patients(db)}
    assert set(rows) == {"P001", "P002"}            # P003 无文书被排除
    assert rows["P001"].dept == "普外科"             # 科室取自 fee bilg_dept_name
    assert rows["P001"].has_main_surgery is True
    assert rows["P002"].has_main_surgery is False    # 内科无手术（合法）
    assert rows["P002"].has_main_diagnosis is True


def test_build_current_filing_empty_surgery_is_legal(csv_roster, db):
    from app.services.roster import get_roster_provider

    prov = get_roster_provider()
    f1 = prov.build_current_filing(db, "P001")
    assert f1["main_diagnosis"]["code"] == "K35.800"
    assert [s["code"] for s in f1["surgeries"]] == ["47.0900"]

    f2 = prov.build_current_filing(db, "P002")
    assert f2["main_diagnosis"]["code"] == "I20.000"
    assert f2["surgeries"] == []                      # 无手术 → 空数组而非缺页


def test_list_patients_endpoint_csv(csv_roster, client):
    token = _saas_token(client)
    r = client.get("/api/patients", headers=_auth(token))
    assert r.status_code == 200, r.text
    by_id = {p["patient_id"]: p for p in r.json()}
    assert set(by_id) == {"P001", "P002"}

    p2 = by_id["P002"]
    assert p2["has_main_surgery"] is False
    assert p2["has_main_diagnosis"] is True
    # 数据层面可跑：javert（文书+费用）+ drg_reconfirm（主诊断）
    assert "javert" in p2["runnable_engines"]
    assert "drg_reconfirm" in p2["runnable_engines"]
    assert "dip_grouping" not in p2["runnable_engines"]   # 未建模 stub 引擎不臆断可跑
    # has_precompute 按引擎给出 bool 字典
    assert set(p2["has_precompute"].keys()) >= {"javert", "drg_reconfirm"}


def test_list_patients_pagination(csv_roster, client):
    token = _saas_token(client)
    full = client.get("/api/patients", headers=_auth(token)).json()
    page = client.get("/api/patients?limit=1&offset=1", headers=_auth(token)).json()
    assert len(page) == 1
    assert page[0]["patient_id"] == full[1]["patient_id"]


# ============================ 回退 demo 种子 ============================

def test_list_patients_fallback_to_demo(demo_fallback, client):
    token = _saas_token(client)
    r = client.get("/api/patients", headers=_auth(token))
    assert r.status_code == 200, r.text
    data = r.json()
    by_id = {p["patient_id"]: p for p in data}
    assert "J66252" in by_id                          # demo 种子患者
    assert by_id["J66252"]["is_demo"] is True
    assert by_id["J66252"]["name"]                    # demo 有姓名


# ============================ US-003：放开患者选择 ============================

def test_create_task_rejects_patient_not_in_roster(demo_fallback, client):
    """花名册外 patient_id → 400（在余额预检之前拦截）。"""
    token = _saas_token(client)
    r = client.post(
        "/api/tasks",
        headers=_auth(token),
        json={"engine_id": "drg_reconfirm", "config": {"patient_id": "ZZZ_NOT_EXIST"}},
    )
    assert r.status_code == 400, r.text
    assert "花名册" in str(r.json().get("detail", ""))


def test_javert_menu_lists_full_roster(csv_roster, client):
    """javert 点菜的病案下拉来自花名册（本地 CSV），不再只读 DemoPatient。"""
    token = _saas_token(client)
    schema = client.get("/api/engines/javert/menu-schema", headers=_auth(token)).json()
    pf = next(f for f in schema["fields"] if f["key"] == "patient_id")
    vals = {o["value"] for o in pf["options"]}
    assert vals == {"P001", "P002"}


def test_reconfirm_filing_from_roster_for_csv_patient(csv_roster, db):
    """reconfirm 取 current_filing 走花名册：P002 无手术 → recommendations.surgeries 为空但有主诊断。"""
    from app.engines.reconfirm import _fetch_current_filing, filing_to_recommendations

    cf = _fetch_current_filing("P002")
    rec = filing_to_recommendations(cf)
    assert rec["main_diagnosis"]["code"] == "I20.000"
    assert rec["surgeries"] == []


# ============================ US-005：引擎在线门 ============================

def test_engine_health_endpoint(client):
    token = _saas_token(client)
    r = client.get("/api/engines/health", headers=_auth(token))
    assert r.status_code == 200, r.text
    data = r.json()
    assert {"javert", "drg_reconfirm"} <= set(data)
    for v in data.values():
        assert {"engine_id", "online", "latency_ms", "checked_at"} <= set(v)


def test_live_run_blocked_when_engine_offline(demo_fallback, db, monkeypatch):
    """引擎离线 → live 任务 failed + 明确文案，绝不 mock。"""
    from app.models import Task
    from app.services import auth as auth_svc
    from app.services import engine_health
    from app.services import tasks as task_svc

    acc, _ = auth_svc.register_saas(db, phone="13900009999", name="离线测试", org="测试", role="yljg")
    db.commit()
    t = Task(
        id="task_offline_test", account_id=acc.id, tenant_id=acc.tenant_id, name="t",
        engine_id="javert", config={"patient_id": "J66252", "rules": ["R101"]},
        status="pending", source="live", projected_tokens=100,
    )
    db.add(t)
    db.commit()

    monkeypatch.setattr(engine_health, "is_online", lambda eid: False)
    task_svc._run_live_blocking("task_offline_test")     # 直接跑，绕过 worker 池

    db.expire_all()
    t2 = db.get(Task, "task_offline_test")
    assert t2.status == "failed"
    assert "离线" in (t2.error or "")


# ============================ US-004：演示免单 ============================

def test_demo_free_live_zero_billing(demo_free_on, client, db, trial_token):
    """开演示免单：秒出/实时任务结算计 0、不扣余额，仅记 demo_free 0 流水留痕。"""
    from app.models import UsageSettlement, WalletTxn

    r = client.post(
        "/api/tasks",
        headers=_auth(trial_token),
        json={"engine_id": "javert", "config": {"patient_id": "J66252", "rules": ["R101", "RD12"]}},
    )
    assert r.status_code == 200, r.text
    task = r.json()
    assert task["consumed_tokens"] == 0                       # 不扣

    st = db.query(UsageSettlement).filter(UsageSettlement.task_id == task["id"]).one()
    assert (st.base_credits, st.value_credits, st.total_credits) == (0, 0, 0)

    tx = db.query(WalletTxn).filter(WalletTxn.task_id == task["id"], WalletTxn.reason == "demo_free").all()
    assert len(tx) == 1 and tx[0].delta_tokens == 0           # 留痕


def test_trial_whitelist_filters(demo_fallback, client, trial_token):
    """trial 体验码账户只见白名单内患者。"""
    me = client.get("/api/auth/me", headers=_auth(trial_token)).json()
    wl = set(me.get("patient_whitelist") or [])
    assert wl, "demo 体验码应带病案白名单"

    data = client.get("/api/patients", headers=_auth(trial_token)).json()
    ids = {p["patient_id"] for p in data}
    assert ids, "白名单内应有可跑患者"
    assert ids <= wl                                  # 不越界
