"""把 142 javert_users 全部导入为 app_account（幂等，复用 ensure_javert_account）。

每个 Javert 用户 → 一个关联 app_account（确定性 id acc_jv_<sha1>，带钱包）。
重复执行只补缺，不重复建。登录时也会自动建（本脚本只是预先「搬进来」）。

跑：BFF_DB_BACKEND=mssql NO_PROXY=192.168.31.142 PYTHONPATH=. uv run python scripts/import_javert_users.py
"""
from __future__ import annotations

from sqlalchemy import text

from app.db import SessionLocal
from app.models import Account
from app.services import auth as auth_svc


def main() -> None:
    db = SessionLocal()
    rows = db.execute(
        text("SELECT username, display_name FROM javert_users ORDER BY id")
    ).all()
    created, existed = 0, 0
    for r in rows:
        acc_id = "acc_jv_" + auth_svc._jv_slug(r.username)
        is_new = db.get(Account, acc_id) is None
        auth_svc.ensure_javert_account(db, username=r.username, display_name=r.display_name or r.username)
        if is_new:
            created += 1
        else:
            existed += 1
    db.commit()
    print(f"javert_users 共 {len(rows)} 个 → 新建 {created} / 已存在 {existed} 个 app_account")
    print("（每个账户初始 1,000,000 token = 1000 积分；用原 Javert 账号密码登录）")


if __name__ == "__main__":
    main()
