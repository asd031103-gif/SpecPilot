"""예전 SQLite(specpilot.db) 데이터를 지금 설정된 PostgreSQL 로 한 번 옮긴다.

실행 (ai-backend/ 폴더에서):
    python scripts/migrate_sqlite_to_postgres.py               # 기본: ./specpilot.db
    python scripts/migrate_sqlite_to_postgres.py 다른경로.db

대상 DB 는 config.DATABASE_URL (.env 의 DB_PASSWORD 등) 을 따른다.
대상 테이블에 이미 데이터가 있으면 덮어쓰지 않고 멈춘다.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import create_engine, func, select, text  # noqa: E402

from specpilot.config import BACKEND_DIR  # noqa: E402
from specpilot.db.models import Base  # noqa: E402
from specpilot.db.session import engine as target  # noqa: E402


def main() -> None:
    sqlite_path = Path(sys.argv[1]) if len(sys.argv) > 1 else BACKEND_DIR / "specpilot.db"
    if not sqlite_path.exists():
        sys.exit(f"SQLite 파일이 없습니다: {sqlite_path}")

    source = create_engine(f"sqlite:///{sqlite_path.as_posix()}")
    Base.metadata.create_all(target)
    tables = Base.metadata.sorted_tables   # 외래키 순서 (projects 먼저)

    with source.connect() as src, target.begin() as dst:
        for table in tables:
            if dst.execute(select(func.count()).select_from(table)).scalar():
                sys.exit(f"대상 DB 의 {table.name} 테이블이 비어 있지 않아 멈춥니다.")

        for table in tables:
            rows = [dict(row._mapping) for row in src.execute(select(table))]
            if rows:
                dst.execute(table.insert(), rows)
            print(f"{table.name}: {len(rows)}건")

        # id 를 직접 넣었으니 PostgreSQL 시퀀스를 다음 번호로 맞춘다
        for table in tables:
            dst.execute(text(
                f"SELECT setval(pg_get_serial_sequence('{table.name}', 'id'), "
                f"COALESCE(MAX(id), 1), MAX(id) IS NOT NULL) FROM {table.name}"
            ))

    print("완료")


if __name__ == "__main__":
    main()
