"""US-002 验证：用 BFF 自己的 config + SQLAlchemy engine 真连 142 zadig。

运行：BFF_DB_BACKEND=mssql uv run python scripts/verify_mssql.py
验证点：
  1. effective_db_url() 生成正确的 mssql+pyodbc 串
  2. SQLAlchemy engine 能连上 142、跑查询
  3. 能看到 US-001 建的 19 张 app_ 表
  4. 原子扣减 SQL（UPDATE...WHERE balance>=amount）在 MSSQL 下语义生效（临时表 dry-run）
"""
from __future__ import annotations

from sqlalchemy import text

from app.config import get_settings
from app.db import engine


def main() -> None:
    s = get_settings()
    url = s.effective_db_url()
    masked = url.replace(s.mssql_password, "***") if s.mssql_password else url
    print(f"db_backend = {s.db_backend}")
    print(f"effective_db_url = {masked}")
    assert s.db_backend == "mssql", "请用 BFF_DB_BACKEND=mssql 运行"
    assert url.startswith("mssql+pyodbc://"), "URL 应为 mssql+pyodbc"

    with engine.connect() as conn:
        ver = conn.execute(text("SELECT @@VERSION")).scalar()
        db = conn.execute(text("SELECT DB_NAME()")).scalar()
        print(f"\n连接成功 ✓  库={db}")
        print(f"SQL Server: {ver.splitlines()[0].strip()}")

        n = conn.execute(text(
            "SELECT COUNT(*) FROM sys.tables WHERE name LIKE 'app[_]%'"
        )).scalar()
        print(f"\napp_ 表数量 = {n}  (期望 19)")
        assert n == 19, f"app_ 表应为 19 张，实得 {n}"

        # 原子扣减语义 dry-run：建临时表模拟钱包，验证条件 UPDATE 行为
        conn.execute(text("CREATE TABLE #w (id VARCHAR(8) PRIMARY KEY, bal BIGINT)"))
        conn.execute(text("INSERT INTO #w VALUES ('w1', 100)"))
        # 余额够：扣 60 → 影响 1 行
        ok = conn.execute(text(
            "UPDATE #w SET bal = bal - 60 WHERE id='w1' AND bal >= 60"
        )).rowcount
        # 余额不够：再扣 60（剩 40）→ 影响 0 行（不部分扣）
        blocked = conn.execute(text(
            "UPDATE #w SET bal = bal - 60 WHERE id='w1' AND bal >= 60"
        )).rowcount
        final = conn.execute(text("SELECT bal FROM #w WHERE id='w1'")).scalar()
        print(f"\n原子扣减验证: 够扣rowcount={ok}(期望1) 不够扣rowcount={blocked}(期望0) 余额={final}(期望40)")
        assert (ok, blocked, final) == (1, 0, 40), "原子扣减语义异常"

    print("\n✅ US-002 MSSQL 真连验证全部通过")


if __name__ == "__main__":
    main()
