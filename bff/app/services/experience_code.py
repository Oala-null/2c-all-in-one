"""体验码服务（任务 8.1-8.5，capability: experience-code）。

码 = 客户 + token 额度 + 有效期 + 可访问范围（引擎/病案白名单）。
点菜不固化进码；可选 preset_menu 预装一盘菜当首屏 demo。
状态机：未激活 inactive → 体验中 active → 已用完 used_up / 已过期 expired → 已转化 converted。
"""
from __future__ import annotations

import secrets
import string
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.models import ExperienceCode
from app.services import wallet as wallet_svc

_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # 去掉易混字符，人类可读


class CodeError(Exception):
    """体验码校验失败（携带状态原因）。"""

    def __init__(self, reason: str, status: str = "") -> None:
        super().__init__(reason)
        self.reason = reason
        self.status = status


def _now() -> datetime:
    # 与 models 一致：naive UTC
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _gen_code() -> str:
    blocks = ["".join(secrets.choice(_ALPHABET) for _ in range(4)) for _ in range(3)]
    return "TRIAL-" + "-".join(blocks)


def create_code(
    db: Session,
    *,
    created_by: str,
    customer_name: str,
    customer_role: str,
    scope_engines: list[str],
    patient_whitelist: list[str],
    quota_tokens: int,
    valid_days: int = 7,
    preset_menu: dict | None = None,
) -> ExperienceCode:
    """生成体验码（演示控制台，内部员工）。绑定一个 grant 来源钱包。"""
    w = wallet_svc.create_wallet(db, balance_tokens=quota_tokens, source="grant")
    code = ExperienceCode(
        id="ec_" + uuid.uuid4().hex[:16],
        code=_gen_code(),
        created_by=created_by,
        customer_name=customer_name,
        customer_role=customer_role,
        scope_engines=list(scope_engines),
        patient_whitelist=list(patient_whitelist),
        quota_tokens=quota_tokens,
        expires_at=_now() + timedelta(days=valid_days),
        status="inactive",
        preset_menu=preset_menu,
        wallet_id=w.id,
    )
    db.add(code)
    db.flush()
    return code


def get_by_code(db: Session, code: str) -> ExperienceCode | None:
    return db.query(ExperienceCode).filter(ExperienceCode.code == code).first()


def refresh_status(db: Session, ec: ExperienceCode) -> ExperienceCode:
    """根据有效期/余额刷新状态（不覆盖 converted）。"""
    if ec.status == "converted":
        return ec
    if ec.expires_at < _now():
        ec.status = "expired"
    elif wallet_svc.get_balance(db, ec.wallet_id) <= 0 and ec.status in {"active", "used_up"}:
        ec.status = "used_up"
    db.flush()
    return ec


def validate_for_entry(db: Session, code: str) -> ExperienceCode:
    """进入校验：过期/用完拒绝；inactive→active。返回可用体验码。"""
    ec = get_by_code(db, code)
    if ec is None:
        raise CodeError("体验码不存在", status="not_found")
    refresh_status(db, ec)
    if ec.status == "expired":
        raise CodeError("体验码已过期", status="expired")
    if ec.status == "used_up":
        raise CodeError("体验码额度已用完", status="used_up")
    if ec.status == "converted":
        raise CodeError("体验码已转化为正式账户", status="converted")
    if ec.status == "inactive":
        ec.status = "active"  # 首次进入激活
        db.flush()
    return ec


def check_scope(ec: ExperienceCode, *, engine_id: str, patient_id: str) -> None:
    """范围校验门：引擎或病案不在白名单 → 拒绝（在调引擎前）。"""
    if engine_id not in (ec.scope_engines or []):
        raise CodeError(f"引擎 {engine_id} 不在体验码范围内", status="out_of_scope")
    if patient_id not in (ec.patient_whitelist or []):
        raise CodeError(f"病案 {patient_id} 不在体验码白名单内", status="out_of_scope")


def mark_used_up_if_empty(db: Session, ec: ExperienceCode) -> None:
    """额度耗尽 → 转 used_up。"""
    if ec.status == "active" and wallet_svc.get_balance(db, ec.wallet_id) <= 0:
        ec.status = "used_up"
        db.flush()


def convert(db: Session, ec: ExperienceCode) -> None:
    """转化为正式账户。"""
    ec.status = "converted"
    db.flush()
