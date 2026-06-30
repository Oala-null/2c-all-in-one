"""策展验证门（任务 6.4）+ 快照失效（任务 6.5）CLI。

跑完 119×10 预计算后：扫描结果 → 干净命中子集进菜单 + 回标 validated；
误判/空命中暂不上。

用法：
  python -m precompute.curate            # 策展（promote/withhold）
  python -m precompute.curate --invalidate  # 标记跨版本快照需重算
"""
from __future__ import annotations

import argparse

from app.db import SessionLocal, init_db
from app.services import precompute as precompute_svc


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--invalidate", action="store_true", help="标记旧版本快照 stale")
    args = parser.parse_args()

    init_db()
    db = SessionLocal()
    try:
        if args.invalidate:
            n = precompute_svc.invalidate_stale(db)
            db.commit()
            print(f"[快照失效] 标记 {n} 条预计算为 stale（需重算）")
            return
        summary = precompute_svc.curate_menu(db, "javert")
        db.commit()
        print(f"[策展验证门] 上菜单 {summary['promoted_count']} 条: {summary['promoted']}")
        print(f"[策展验证门] 暂不上 {summary['withheld_count']} 条（误判/空命中）: {summary['withheld']}")
    finally:
        db.close()


if __name__ == "__main__":
    main()
