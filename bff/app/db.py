"""数据库层（任务 1.3）。

DB 选型：SQLite + SQLAlchemy 2.0（同步）。理由：
- v1 是面向客户的产品化原型，轻量 DB job 表足矣（D13，无 MQ）；
- SQLite 零运维、文件化、单文件可移植，契合 demo / 独立演示实例；
- 同步 SQLAlchemy 与 FastAPI 依赖注入是成熟路径，写库串行化天然适配「原子扣减」。
"""
from __future__ import annotations

from collections.abc import Iterator

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import get_settings


class Base(DeclarativeBase):
    """所有 ORM 模型的基类。"""


_settings = get_settings()
_db_url = _settings.effective_db_url()
_is_sqlite = _db_url.startswith("sqlite")

if _is_sqlite:
    # SQLite：check_same_thread=False 以配合 worker 线程池
    engine = create_engine(_db_url, connect_args={"check_same_thread": False}, future=True)
else:
    # MSSQL（142 zadig）：连接池 + pre_ping 自动剔除断连，fast_executemany 批插加速
    engine = create_engine(
        _db_url,
        pool_size=_settings.mssql_pool_size,
        max_overflow=_settings.mssql_max_overflow,
        pool_timeout=_settings.mssql_pool_timeout,
        pool_pre_ping=True,
        fast_executemany=True,
        future=True,
    )


@event.listens_for(engine, "connect")
def _set_sqlite_pragma(dbapi_connection, _connection_record):  # noqa: ANN001
    """SQLite 开启 WAL + 外键，保证并发读 + 写串行 + 引用完整性。MSSQL 不需要。"""
    if _is_sqlite:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False, future=True)


def get_db() -> Iterator[Session]:
    """FastAPI 依赖：每请求一个 Session。"""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    """建表（幂等）。导入 models 以注册所有表。"""
    from app import models  # noqa: F401  确保模型已注册到 Base.metadata

    Base.metadata.create_all(bind=engine)
