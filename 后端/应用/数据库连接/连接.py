"""数据库访问层：SQLAlchemy + PyMySQL，统一走 text() 原生 SQL，方便和原库表结构对齐"""
from contextlib import contextmanager
from typing import Any, Iterable, Optional

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection

from ..配置 import DATABASE_URL

engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True,
    pool_size=10,
    max_overflow=5,
    pool_recycle=3600,
    future=True,
)


def rows(sql: str, params: Optional[dict[str, Any]] = None) -> list[dict]:
    """查询多行，返回字典列表"""
    with engine.connect() as conn:
        result = conn.execute(text(sql), params or {})
        return [dict(r._mapping) for r in result]


def one(sql: str, params: Optional[dict[str, Any]] = None) -> Optional[dict]:
    """查询单行"""
    data = rows(sql, params)
    return data[0] if data else None


def execute(sql: str, params: Optional[dict[str, Any]] = None) -> dict:
    """执行写操作，返回受影响行数与自增主键"""
    with engine.begin() as conn:
        result = conn.execute(text(sql), params or {})
        return {
            "rowcount": result.rowcount or 0,
            "insert_id": getattr(result, "lastrowid", None),
        }


def executemany(sql: str, params_list: Iterable[dict]) -> int:
    """批量写入"""
    with engine.begin() as conn:
        result = conn.execute(text(sql), list(params_list))
        return result.rowcount or 0


@contextmanager
def transaction() -> Connection:
    """事务：成功提交，异常回滚"""
    conn = engine.connect()
    trans = conn.begin()
    try:
        yield conn
        trans.commit()
    except Exception:
        trans.rollback()
        raise
    finally:
        conn.close()
