"""DB 연결. DATABASE_URL 은 config.py 에서 온다 (기본: 로컬 PostgreSQL 의 specpilot_ai)."""
from __future__ import annotations

import json

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import Session, sessionmaker

from specpilot.config import DATABASE_URL
from specpilot.db.models import Base

_connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(DATABASE_URL, connect_args=_connect_args, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def init_db() -> None:
    Base.metadata.create_all(engine)
    _add_missing_columns()


def _default_sql(column) -> str:
    """새 열을 붙일 때 기존 행에 채울 값. 모델의 default 가 문자열·숫자·dict·list 일 때만 쓴다."""
    if column.default is None:
        return ""
    value = column.default.arg
    if callable(value):   # default=dict / default=list 는 SQLAlchemy 가 함수로 감싸 둔다
        value = value(None)
    if isinstance(value, bool) or value is None:
        return ""
    if isinstance(value, (int, float)):
        return f" DEFAULT {value}"
    if isinstance(value, (dict, list)):
        value = json.dumps(value)
    return " DEFAULT '" + str(value).replace("'", "''") + "'"


def _add_missing_columns() -> None:
    """create_all 은 이미 있는 테이블에 열을 추가하지 않는다.
    모델에 새로 생긴 열(예: 0.3.0 의 requirements.code_selection)을 기존 DB 에 붙인다. 이름 변경·삭제는 하지 않는다."""
    inspector = inspect(engine)
    with engine.begin() as conn:
        for table in Base.metadata.sorted_tables:
            if not inspector.has_table(table.name):
                continue
            existing = {c["name"] for c in inspector.get_columns(table.name)}
            for column in table.columns:
                if column.name not in existing:
                    col_type = column.type.compile(dialect=engine.dialect)
                    conn.execute(text(f"ALTER TABLE {table.name} ADD COLUMN {column.name} {col_type}{_default_sql(column)}"))


def get_session() -> Session:
    return SessionLocal()
