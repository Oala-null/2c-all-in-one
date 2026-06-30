"""患者花名册 Provider（US-001/002）。

**复用 Javert / zadig_agent 读取的同一批本地 CSV** 暴露「可跑患者全集」+ 病案首页 GT，
而非查 142 DB。数据中台统一表结构后，只需替换本 Provider 的实现（接口不变）。

来源（短码主键，详见 `scripts/probe_patient_roster.py`）：
- `case_notes.csv` `住院号`  → roster 短码主键（如 J66252）
- `shi_fee.csv`    `bah`     → has_fee（去 `H...-` 前缀）+ dept（`bilg_dept_name`）
- `shi_zd.csv`     `ba_id` + `maindiag_flag=1` → 主诊断（current_filing.main_diagnosis）
- `shi_ss.csv`     `ba_id` + `main_oprn_flag=1` → 主手术标记（current_filing.surgeries）

可跑全集 master = 文书 ∩ 费用（两引擎都需要文书 + 费用）。主诊断覆盖 100%、主手术 ~94.5%
（内科/保守患者无手术，`surgeries:[]` 合法）。

缺文件 / 未配置 → 回退 `DemoPatient` 种子（sqlite 测试、Mac 无引擎数据也能跑）。
"""
from __future__ import annotations

import csv
import re
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import DemoPatient

# 诊断/手术名含逗号且行大，放开字段上限
csv.field_size_limit(10 * 1024 * 1024)

_PREFIX = re.compile(r"^[^-]*-")


def _short(raw: str | None) -> str:
    """`H31010600042-J66252 ` → `J66252`；已是短码原样返回。"""
    return _PREFIX.sub("", (raw or "").strip())


@dataclass
class PatientRow:
    patient_id: str
    name: str = ""
    dept: str = ""
    has_notes: bool = False
    has_fee: bool = False
    has_main_diagnosis: bool = False
    has_main_surgery: bool = False


@dataclass
class RosterSnapshot:
    patients: dict[str, PatientRow]      # patient_id -> row（已是 master 可跑全集）
    filings: dict[str, dict]             # patient_id -> current_filing
    source: str                          # "csv" | "demo_fallback"
    counts: dict = field(default_factory=dict)  # 诊断/统计（探活、日志用）


# ============================ 路径解析 ============================

_DEFAULT_REL = {
    "notes": "zadig_agent/data/case_notes/case_notes.csv",
    "fee": "zadig_agent/data/patients/shi_fee.csv",
    "zd": "Zadig/data/ground_truth/shi_zd.csv",
    "ss": "Zadig/data/ground_truth/shi_ss.csv",
}


def _resolve_paths() -> dict[str, Path]:
    s = get_settings()
    root = Path(s.roster_data_root)
    override = {
        "notes": s.roster_notes_csv,
        "fee": s.roster_fee_csv,
        "zd": s.roster_zd_csv,
        "ss": s.roster_ss_csv,
    }
    return {k: (Path(override[k]) if override[k] else root / rel) for k, rel in _DEFAULT_REL.items()}


# ============================ CSV 装载 ============================

def _load_id_col(path: Path, id_col: str) -> set[str]:
    out: set[str] = set()
    with open(path, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            sid = _short(row.get(id_col))
            if sid:
                out.add(sid)
    return out


def _load_fee(path: Path) -> tuple[set[str], dict[str, str]]:
    """返回 (有费用短码集, 短码 -> 开单科室)。"""
    ids: set[str] = set()
    dept: dict[str, str] = {}
    with open(path, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            sid = _short(row.get("bah"))
            if not sid:
                continue
            ids.add(sid)
            if sid not in dept:
                d = (row.get("bilg_dept_name") or "").strip()
                if d:
                    dept[sid] = d
    return ids, dept


def _load_diag(path: Path) -> tuple[set[str], dict[str, dict]]:
    """主诊断：返回 (有主诊断短码集, 短码 -> {code,name})。"""
    main_ids: set[str] = set()
    main_by: dict[str, dict] = {}
    with open(path, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            if (row.get("maindiag_flag") or "").strip() != "1":
                continue
            sid = _short(row.get("ba_id"))
            if not sid or sid in main_by:
                continue
            main_ids.add(sid)
            main_by[sid] = {
                "code": (row.get("diag_code") or "").strip(),
                "name": (row.get("diag_name") or "").strip(),
            }
    return main_ids, main_by


def _load_surgery(path: Path) -> tuple[set[str], dict[str, list[dict]]]:
    """返回 (有主手术短码集, 短码 -> 全部手术 [{code,name,is_main}])。"""
    main_ids: set[str] = set()
    by_pid: dict[str, list[dict]] = {}
    with open(path, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            sid = _short(row.get("ba_id"))
            if not sid:
                continue
            code = (row.get("oprn_oprt_code") or "").strip()
            name = (row.get("oprn_oprt_name") or "").strip()
            is_main = (row.get("main_oprn_flag") or "").strip() == "1"
            if not code and not name:
                continue
            by_pid.setdefault(sid, []).append({"code": code, "name": name, "is_main": is_main})
            if is_main:
                main_ids.add(sid)
    # 主手术排前
    for rows in by_pid.values():
        rows.sort(key=lambda r: (not r["is_main"]))
    return main_ids, by_pid


# ============================ Provider ============================

class PatientRosterProvider:
    """读本地 CSV 构建 roster 快照（懒加载 + 进程内缓存）。"""

    def __init__(self) -> None:
        self._snap: RosterSnapshot | None = None

    def reset(self) -> None:
        """清缓存（测试 / 数据换源后调）。"""
        self._snap = None

    def snapshot(self, db: Session) -> RosterSnapshot:
        if self._snap is None:
            self._snap = self._build(db)
        return self._snap

    def _build(self, db: Session) -> RosterSnapshot:
        paths = _resolve_paths()
        # 文书表是 roster 主键来源；缺它就回退 demo 种子
        if not paths["notes"].exists() or not paths["fee"].exists():
            return self._build_fallback(db, reason=f"缺 CSV（notes={paths['notes'].exists()} fee={paths['fee'].exists()}）")

        notes = _load_id_col(paths["notes"], "住院号")
        fee_ids, dept_by = _load_fee(paths["fee"])
        zd_ids, zd_by = (_load_diag(paths["zd"]) if paths["zd"].exists() else (set(), {}))
        ss_ids, ss_by = (_load_surgery(paths["ss"]) if paths["ss"].exists() else (set(), {}))

        master = notes & fee_ids
        patients: dict[str, PatientRow] = {}
        filings: dict[str, dict] = {}
        for pid in master:
            patients[pid] = PatientRow(
                patient_id=pid,
                name="",                               # CSV 无姓名，仅 demo/种子有
                dept=dept_by.get(pid, ""),
                has_notes=True,
                has_fee=True,
                has_main_diagnosis=pid in zd_ids,
                has_main_surgery=pid in ss_ids,
            )
            filings[pid] = {
                "main_diagnosis": zd_by.get(pid),
                "surgeries": [{"code": s["code"], "name": s["name"]} for s in ss_by.get(pid, [])],
            }

        counts = {
            "source": "csv",
            "notes": len(notes),
            "fee": len(fee_ids),
            "master": len(master),
            "main_diagnosis": len(master & zd_ids),
            "main_surgery": len(master & ss_ids),
            "no_surgery": len(master - ss_ids),
        }
        return RosterSnapshot(patients=patients, filings=filings, source="csv", counts=counts)

    def _build_fallback(self, db: Session, *, reason: str) -> RosterSnapshot:
        """CSV 缺失 → 用 DemoPatient 种子（current_filing 已含主诊断/手术）。"""
        patients: dict[str, PatientRow] = {}
        filings: dict[str, dict] = {}
        for p in db.query(DemoPatient).all():
            filing = p.current_filing or {}
            md = filing.get("main_diagnosis") or None
            surgeries = filing.get("surgeries") or []
            patients[p.patient_id] = PatientRow(
                patient_id=p.patient_id,
                name=p.name or "",
                dept=p.dept or "",
                has_notes=True,
                has_fee=True,
                has_main_diagnosis=bool(md and (md.get("code") or md.get("name"))),
                has_main_surgery=bool(surgeries),
            )
            filings[p.patient_id] = {"main_diagnosis": md, "surgeries": surgeries}
        return RosterSnapshot(
            patients=patients, filings=filings, source="demo_fallback",
            counts={"source": "demo_fallback", "reason": reason, "master": len(patients)},
        )

    def list_patients(self, db: Session, whitelist: list[str] | None = None) -> list[PatientRow]:
        snap = self.snapshot(db)
        rows = sorted(snap.patients.values(), key=lambda r: r.patient_id)
        if whitelist is not None:
            wl = set(whitelist)
            rows = [r for r in rows if r.patient_id in wl]
        return rows

    def build_current_filing(self, db: Session, patient_id: str) -> dict | None:
        """reconfirm review 模式喂入的病案首页已填码。无主手术 → surgeries:[]（合法）。"""
        return self.snapshot(db).filings.get(patient_id)


_provider: PatientRosterProvider | None = None


def get_roster_provider() -> PatientRosterProvider:
    global _provider
    if _provider is None:
        _provider = PatientRosterProvider()
    return _provider


def reset_roster_cache() -> None:
    """换源 / 测试用：清 Provider 缓存。"""
    if _provider is not None:
        _provider.reset()
