"""US-011：上传病案接入两引擎点菜列表（多租户隔离）。"""
from __future__ import annotations

from app.engines.base import EngineContext
from app.engines.registry import get_registry
from app.models import Account, Tenant, TokenWallet
from app.services.auth import resolve_principal

FEES_CSV = (
    "Patient_ID,medins_list_name,det_item_fee_sumamt,fee_ocur_time,med_chrgitm_type\n"
    "770001,西药A,10,2025-02-01,西药费\n"
    "770001,检查B,80,2025-02-02,检查费\n"
).encode("utf-8")
NOTES_CSV = (
    "住院号,record_name,replace,record_date\n"
    "770001,入院记录,病情平稳,2025-02-01\n"
).encode("utf-8")
DIAG_CSV = (
    "Patient_ID,maindiag_flag,inhosp_diag_name,inhosp_diag_code\n"
    "770001,1,胆囊炎,K81.9\n"
).encode("utf-8")


def _ingest_one(client, token):
    h = {"Authorization": f"Bearer {token}"}
    ds_id = client.post("/api/datasets", json={"name": "t", "hospital_code": "szx"}, headers=h).json()["id"]
    for nm, body in (("f.csv", FEES_CSV), ("n.csv", NOTES_CSV), ("d.csv", DIAG_CSV)):
        client.post(f"/api/datasets/{ds_id}/files",
                    files={"file": (nm, body, "text/csv")}, headers=h)
    r = client.post(f"/api/datasets/{ds_id}/ingest", headers=h)
    assert r.status_code == 200, r.text


def _opt_values(schema):
    field = next(f for f in schema.fields if f.key == "patient_id")
    return {o.value for o in field.options}


def test_uploaded_patient_visible_in_both_engines(client, db, trial_token):
    _ingest_one(client, trial_token)
    acc = resolve_principal(db, trial_token)
    ctx = EngineContext(db, patient_whitelist=None, account_id=acc.id)

    javert = get_registry().resolve("javert")
    assert "770001" in _opt_values(javert.menu_schema(ctx))

    # reconfirm 仅列有 GT 的病案；770001 有主诊断 K81.9 → 应出现
    reconfirm = get_registry().resolve("drg_reconfirm")
    assert "770001" in _opt_values(reconfirm.menu_schema(ctx))


def test_cross_tenant_isolation(client, db, trial_token):
    _ingest_one(client, trial_token)

    # 另造一个不同租户的账户，不应看到该上传病案
    db.add(Tenant(id="t_other", name="他院"))
    db.add(TokenWallet(id="w_other"))
    db.add(Account(id="a_other", tenant_id="t_other", name="他院员工", wallet_id="w_other"))
    db.commit()

    ctx_other = EngineContext(db, patient_whitelist=None, account_id="a_other")
    javert = get_registry().resolve("javert")
    assert "770001" not in _opt_values(javert.menu_schema(ctx_other))


def test_reconfirm_filing_fallback_to_uploaded(client, db, trial_token):
    """reconfirm 取上传病案的 current_filing 作 recommendations。"""
    _ingest_one(client, trial_token)
    from app.engines.reconfirm import _fetch_current_filing
    cf = _fetch_current_filing("770001")
    assert cf.get("main_diagnosis", {}).get("code") == "K81.9"
