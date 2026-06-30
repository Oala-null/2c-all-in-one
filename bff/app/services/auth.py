"""双入口 auth + 租户隔离（任务 9.1-9.4，capability: tenancy-and-access）。

- 注册入口（SaaS）→ 创建账户 + token 钱包（充值来源）
- 体验码入口（trial）→ 创建 trial session + 留资（lead）+ 绑体验码钱包
- 角色：医保局 ybj / 医疗机构 yljg / 内部员工 internal；演示控制台 = 内部员工专属
- 租户隔离：客户 A 不可见客户 B 的任务/结果
"""
from __future__ import annotations

import hashlib
import uuid

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.models import Account, AuthSession, ExperienceCode, Lead, TokenWallet, Tenant
from app.services import experience_code as code_svc
from app.services import wallet as wallet_svc

# SaaS 注册默认授予额度（充值原语；真实充值另议）
SAAS_DEFAULT_TOKENS = 1_000_000


class AuthError(Exception):
    """认证/越权错误。"""


def _new_id(prefix: str) -> str:
    return f"{prefix}_" + uuid.uuid4().hex[:16]


# ============================ Javert 用户登录（复用 142 javert_users，capability: tenancy-and-access） ============================
# Javert web 与本平台服务同一批临床用户。直接校验 142 zadig 的 javert_users（bcrypt，同库零迁移），
# 首次登录自动建一个确定性关联的 app_account（带钱包）。登录与批量导入共用 ensure_javert_account。

def _bcrypt_verify(plain: str, hashed: str) -> bool:
    """与 Javert hash_password 一致：utf-8 编码 + 截断 72 字节。"""
    import bcrypt
    try:
        return bcrypt.checkpw(plain.encode("utf-8")[:72], hashed.encode("utf-8"))
    except Exception:  # noqa: BLE001  非法 hash 等
        return False


def _jv_slug(username: str) -> str:
    return hashlib.sha1(username.encode("utf-8")).hexdigest()[:16]


def ensure_javert_account(db: Session, *, username: str, display_name: str, role: str = "yljg") -> Account:
    """据 Javert 用户名 find-or-create 关联 app_account（确定性 id，幂等）。"""
    slug = _jv_slug(username)
    acc = db.get(Account, "acc_jv_" + slug)
    if acc is not None:
        return acc
    db.merge(Tenant(id="t_jv_" + slug, name=display_name or username, role=role))
    db.merge(TokenWallet(id="w_jv_" + slug, balance_tokens=SAAS_DEFAULT_TOKENS, source="topup"))
    db.flush()
    acc = Account(
        id="acc_jv_" + slug, tenant_id="t_jv_" + slug, phone=None,
        name=display_name or username, role=role, kind="saas", wallet_id="w_jv_" + slug,
    )
    db.add(acc)
    db.flush()
    return acc


def login_with_javert_user(db: Session, *, username: str, password: str) -> tuple[Account, str]:
    """账号登录：校验 142 javert_users（bcrypt）→ 关联 app_account → 发会话。"""
    row = db.execute(
        text("SELECT username, pw_hash, display_name FROM javert_users WHERE username = :u"),
        {"u": username},
    ).first()
    if row is None or not _bcrypt_verify(password, row.pw_hash):
        raise AuthError("用户名或密码错误")
    acc = ensure_javert_account(db, username=row.username, display_name=row.display_name or row.username)
    # 更新 last_login（best-effort）
    try:
        db.execute(text("UPDATE javert_users SET last_login = SYSUTCDATETIME() WHERE username = :u"), {"u": username})
    except Exception:  # noqa: BLE001
        pass
    token = _issue_session(db, acc.id)
    return acc, token


def register_saas(db: Session, *, phone: str, name: str, org: str, role: str) -> tuple[Account, str]:
    """免码注册：创建租户 + 正式账户 + 充值来源钱包。返回 (account, token)。"""
    if role not in {"ybj", "yljg"}:
        role = "yljg"
    tenant = Tenant(id=_new_id("t"), name=org or name, role=role)
    db.add(tenant)
    db.flush()
    w = wallet_svc.create_wallet(db, balance_tokens=SAAS_DEFAULT_TOKENS, source="topup")
    acc = Account(
        id=_new_id("acc"),
        tenant_id=tenant.id,
        phone=phone,
        name=name,
        role=role,
        kind="saas",
        wallet_id=w.id,
    )
    db.add(acc)
    db.flush()
    token = _issue_session(db, acc.id)
    return acc, token


def enter_with_code(
    db: Session,
    *,
    code: str,
    phone: str | None,
    organization: str | None,
) -> tuple[Account, ExperienceCode, str]:
    """体验码进入：校验码 → 建 trial 账户（绑码钱包）→ 留资。返回 (account, code, token)。"""
    ec = code_svc.validate_for_entry(db, code)  # 过期/用完/越界由此抛 CodeError
    tenant = Tenant(id=_new_id("t"), name=ec.customer_name or organization or "试用客户", role=ec.customer_role)
    db.add(tenant)
    db.flush()
    acc = Account(
        id=_new_id("acc"),
        tenant_id=tenant.id,
        phone=phone,
        name=ec.customer_name or "试用用户",
        role=ec.customer_role,
        kind="trial",
        wallet_id=ec.wallet_id,  # 共用体验码授予的钱包
        experience_code_id=ec.id,
    )
    db.add(acc)
    # 留资
    db.add(Lead(id=_new_id("lead"), code_id=ec.id, phone=phone, organization=organization))
    db.flush()
    token = _issue_session(db, acc.id)
    return acc, ec, token


def create_internal_account(db: Session, *, name: str, phone: str = "") -> tuple[Account, str]:
    """创建内部员工账户（用于演示控制台/种子）。"""
    tenant = Tenant(id=_new_id("t"), name="内部-" + name, role="internal")
    db.add(tenant)
    db.flush()
    w = wallet_svc.create_wallet(db, balance_tokens=SAAS_DEFAULT_TOKENS, source="topup")
    acc = Account(
        id=_new_id("acc"), tenant_id=tenant.id, phone=phone, name=name,
        role="internal", kind="internal", wallet_id=w.id,
    )
    db.add(acc)
    db.flush()
    token = _issue_session(db, acc.id)
    return acc, token


def _issue_session(db: Session, account_id: str) -> str:
    token = uuid.uuid4().hex
    db.add(AuthSession(token=token, account_id=account_id))
    db.flush()
    return token


def resolve_principal(db: Session, token: str | None) -> Account:
    """bearer token → Account；无效抛 AuthError。"""
    if not token:
        raise AuthError("缺少认证令牌")
    sess = db.get(AuthSession, token)
    if sess is None:
        raise AuthError("无效令牌")
    acc = db.get(Account, sess.account_id)
    if acc is None:
        raise AuthError("账户不存在")
    return acc


def require_internal(acc: Account) -> None:
    """演示控制台 = 内部员工专属。"""
    if acc.role != "internal":
        raise AuthError("仅内部员工可访问")


def assert_owns(acc: Account, owner_account_id: str, owner_tenant_id: str) -> None:
    """租户隔离：只能访问本账户/本租户的资源。"""
    if acc.id == owner_account_id:
        return
    if acc.tenant_id == owner_tenant_id and acc.role == "internal":
        return  # 内部员工可见本租户（协助场景）
    raise AuthError("无权访问该资源（跨租户）")
