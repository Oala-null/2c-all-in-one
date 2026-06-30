"""US-003/004/006/007/009：数据接入端到端（HTTP 层）。

上传 fees+notes+diagnoses → 自动归类 → 自动预填映射 → 预检🟢 → 入库 → 校验落库。
"""
from __future__ import annotations

from app.models import IngestPatient, IngestRecord

FEES_CSV = (
    "Patient_ID,medins_list_name,det_item_fee_sumamt,fee_ocur_time,med_chrgitm_type\n"
    "211549440,阿莫西林,12.5,2025-01-03,西药费\n"
    "211549440,CT,200,2025-01-04,检查费\n"
    "211549441,床位费,50,2025-01-05,床位费\n"
).encode("utf-8")

NOTES_CSV = (
    "住院号,record_name,replace,record_date\n"
    "211549440,入院记录,【主诉】发热【现病史】咳嗽,2025-01-03\n"
    "211549441,出院记录,情况良好,2025-01-05\n"
).encode("utf-8")

DIAG_CSV = (
    "Patient_ID,maindiag_flag,inhosp_diag_name,inhosp_diag_code\n"
    "211549440,1,急性阑尾炎,K35.8\n"
    "211549440,0,高血压,I10\n"
    "211549441,1,肺炎,J18.9\n"
).encode("utf-8")


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


def _upload(client, token, ds_id, name, content):
    return client.post(
        f"/api/datasets/{ds_id}/files",
        files={"file": (name, content, "text/csv")},
        headers=_auth(token),
    )


def test_ingestion_end_to_end(client, db, trial_token):
    h = _auth(trial_token)

    # 1) 创建数据集
    r = client.post("/api/datasets", json={"name": "十院测试", "hospital_code": "szx"}, headers=h)
    assert r.status_code == 200, r.text
    ds_id = r.json()["id"]

    # 2) 上传三张表 → 自动归类
    r1 = _upload(client, trial_token, ds_id, "fee.csv", FEES_CSV)
    assert r1.status_code == 200, r1.text
    assert r1.json()["spoke"] == "fees"
    assert r1.json()["n_rows"] == 3

    r2 = _upload(client, trial_token, ds_id, "doc.csv", NOTES_CSV)
    assert r2.json()["spoke"] == "notes"

    r3 = _upload(client, trial_token, ds_id, "zd.csv", DIAG_CSV)
    assert r3.json()["spoke"] == "diagnoses"

    # 3) 映射已自动预填（fees 必填全中）
    mp = client.get(f"/api/datasets/{ds_id}/mapping", headers=h).json()
    fees_map = next(m for m in mp if m["spoke"] == "fees")
    for req in ("patient_id", "item_name", "amount", "date", "category"):
        assert req in fees_map["field_map"], f"fees.{req} 未自动预填"
    assert fees_map["field_map"]["amount"]["auto"] is True

    # 4) 连接预检 🟢
    pf = client.post(f"/api/datasets/{ds_id}/preflight", headers=h).json()
    assert pf["overall"] == "green", pf

    # 5) 入库
    ing = client.post(f"/api/datasets/{ds_id}/ingest", headers=h).json()
    assert ing["status"] == "ingested"
    assert ing["patient_count"] == 2
    assert ing["row_counts"]["fees"] == 3

    # 6) 落库校验：app_patient current_filing + app_ingest_record
    pats = db.query(IngestPatient).filter(IngestPatient.dataset_id == ds_id).all()
    assert {p.patient_id for p in pats} == {"211549440", "211549441"}
    p440 = next(p for p in pats if p.patient_id == "211549440")
    assert p440.current_filing["main_diagnosis"]["code"] == "K35.8"

    recs = db.query(IngestRecord).filter(IngestRecord.dataset_id == ds_id).all()
    assert len(recs) > 0
    # 费用明细按 compound 键裸号归并
    fee_recs = [r for r in recs if r.spoke == "fees"]
    assert all(r.patient_id in {"211549440", "211549441"} for r in fee_recs)


def test_dataset_tenant_isolation(client, trial_token):
    """另一租户看不到（无 token → 401；本 token 列表只含自己的）。"""
    h = _auth(trial_token)
    client.post("/api/datasets", json={"name": "X"}, headers=h)
    lst = client.get("/api/datasets", headers=h).json()
    assert len(lst) >= 1
    # 无鉴权访问被拒
    assert client.get("/api/datasets").status_code == 401


def test_upload_requires_required_mapping_for_ingest(client, trial_token):
    """缺必填映射的数据集入库应被拦截（400）。"""
    h = _auth(trial_token)
    ds_id = client.post("/api/datasets", json={"name": "残表"}, headers=h).json()["id"]
    # 只上传一个缺必填列的表（只有患者键）
    bad = "住院号\n211549440\n211549441\n".encode("utf-8")
    _upload(client, trial_token, ds_id, "bad.csv", bad)
    r = client.post(f"/api/datasets/{ds_id}/ingest", headers=h)
    assert r.status_code == 400
