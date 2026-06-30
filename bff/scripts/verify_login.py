"""验证 Javert 账号登录：插临时用户→测对/错/未知→验幂等→清理（不碰真实用户）。

跑：BFF_DB_BACKEND=mssql NO_PROXY=192.168.31.142 PYTHONPATH=. uv run python scripts/verify_login.py
"""
from __future__ import annotations

import bcrypt
from sqlalchemy import text

from app.db import SessionLocal
from app.services import auth as auth_svc

USER = "bff_logintest_xyz"
PW = "testpass123"


def main() -> None:
    db = SessionLocal()
    h = bcrypt.hashpw(PW.encode("utf-8")[:72], bcrypt.gensalt(12)).decode("utf-8")
    db.execute(text("DELETE FROM javert_users WHERE username=:u"), {"u": USER})
    db.execute(
        text("INSERT INTO javert_users (username, pw_hash, display_name, created_at) "
             "VALUES (:u, :h, :d, SYSUTCDATETIME())"),
        {"u": USER, "h": h, "d": "测试用户"},
    )
    db.commit()
    slug = auth_svc._jv_slug(USER)
    try:
        acc, token = auth_svc.login_with_javert_user(db, username=USER, password=PW)
        db.commit()
        print(f"✓ 正确密码登录: {acc.name} kind={acc.kind} role={acc.role} token={len(token)}位")

        acc2, _ = auth_svc.login_with_javert_user(db, username=USER, password=PW)
        db.commit()
        print(f"✓ 二次登录复用同账户: {acc.id == acc2.id}（钱包 {acc.wallet_id}）")

        for label, u, p in [("错误密码", USER, "wrong"), ("未知用户", "nonexist_zzz", "x")]:
            try:
                auth_svc.login_with_javert_user(db, username=u, password=p)
                print(f"✗ FAIL: {label} 竟通过")
            except auth_svc.AuthError:
                print(f"✓ {label}: 正确拒绝(401)")
    finally:
        db.rollback()
        db.execute(text("DELETE FROM javert_users WHERE username=:u"), {"u": USER})
        db.execute(text("DELETE FROM app_auth_session WHERE account_id=:a"), {"a": "acc_jv_" + slug})
        db.execute(text("DELETE FROM app_account WHERE id=:a"), {"a": "acc_jv_" + slug})
        db.execute(text("DELETE FROM app_wallet_txn WHERE wallet_id=:w"), {"w": "w_jv_" + slug})
        db.execute(text("DELETE FROM app_wallet WHERE id=:w"), {"w": "w_jv_" + slug})
        db.execute(text("DELETE FROM app_tenant WHERE id=:t"), {"t": "t_jv_" + slug})
        db.commit()
        print("✓ 已清理测试数据（真实 javert_users 未受影响）")


if __name__ == "__main__":
    main()
