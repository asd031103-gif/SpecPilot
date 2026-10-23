"""DB 테이블 정의 (SQLAlchemy 2.0 스타일).

schemas.py 의 4개 단위를 그대로 테이블로 옮긴 것이고, 여기에 프로젝트(분석 단위)와 LLM 호출 로그가 붙는다.
개발 중엔 SQLite 파일 하나, 나중에 PostgreSQL 로 바꿔도 이 파일은 그대로다.
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import JSON, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def _now() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    owner_id: Mapped[int] = mapped_column(Integer, index=True)   # Java users.id
    name: Mapped[str] = mapped_column(String(200))
    spec_path: Mapped[str] = mapped_column(String(500))
    code_root: Mapped[str] = mapped_column(String(500))
    scope_paths: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(20), default="created")   # created | running | done | error
    progress: Mapped[dict] = mapped_column(JSON, default=dict)          # {"stage":..., "done":..., "total":..., "message":...}
    error: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_now, onupdate=_now)

    requirements: Mapped[list["RequirementRow"]] = relationship(back_populates="project", cascade="all, delete-orphan")
    checklist_items: Mapped[list["ChecklistItemRow"]] = relationship(back_populates="project", cascade="all, delete-orphan")
    verifications: Mapped[list["VerificationRow"]] = relationship(back_populates="project", cascade="all, delete-orphan")
    test_cases: Mapped[list["TestCaseRow"]] = relationship(back_populates="project", cascade="all, delete-orphan")
    llm_calls: Mapped[list["LLMCallRow"]] = relationship(back_populates="project", cascade="all, delete-orphan")


class RequirementRow(Base):
    __tablename__ = "requirements"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"), index=True)
    req_id: Mapped[str] = mapped_column(String(50), index=True)
    feature: Mapped[str] = mapped_column(String(300))
    condition: Mapped[str] = mapped_column(Text)
    action: Mapped[str] = mapped_column(Text)
    expected_result: Mapped[str] = mapped_column(Text)
    original_text: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="")          # 집계 판정
    shown_code: Mapped[list] = mapped_column(JSON, default=list)         # 판정 때 보여준 코드 조각
    code_selection: Mapped[dict] = mapped_column(JSON, default=dict)     # 고른 화면·컴포넌트와 이유 (codemap.navigator)
    extra: Mapped[dict] = mapped_column(JSON, default=dict)              # 1단계 확장 필드(업무규칙·예외·출처·불확실성 등)

    project: Mapped[Project] = relationship(back_populates="requirements")


class ChecklistItemRow(Base):
    __tablename__ = "checklist_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"), index=True)
    item_id: Mapped[str] = mapped_column(String(60), index=True)
    req_id: Mapped[str] = mapped_column(String(50), index=True)
    category: Mapped[str] = mapped_column(String(10))
    description: Mapped[str] = mapped_column(Text)
    keywords: Mapped[list] = mapped_column(JSON, default=list)

    project: Mapped[Project] = relationship(back_populates="checklist_items")


class VerificationRow(Base):
    __tablename__ = "verifications"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"), index=True)
    item_id: Mapped[str] = mapped_column(String(60), index=True)
    status: Mapped[str] = mapped_column(String(20))
    reason: Mapped[str] = mapped_column(Text)
    confidence: Mapped[str] = mapped_column(String(10))
    evidence: Mapped[list] = mapped_column(JSON, default=list)
    grounding_problems: Mapped[list] = mapped_column(JSON, default=list)
    model: Mapped[str] = mapped_column(String(60), default="")

    project: Mapped[Project] = relationship(back_populates="verifications")


class TestCaseRow(Base):
    __tablename__ = "test_cases"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"), index=True)
    tc_id: Mapped[str] = mapped_column(String(60), index=True)
    req_id: Mapped[str] = mapped_column(String(50), index=True)
    title: Mapped[str] = mapped_column(String(300))
    precondition: Mapped[str] = mapped_column(Text)
    steps: Mapped[str] = mapped_column(Text)
    input: Mapped[str] = mapped_column(Text)
    expected: Mapped[str] = mapped_column(Text)
    note: Mapped[str] = mapped_column(Text, default="")

    project: Mapped[Project] = relationship(back_populates="test_cases")


class LLMCallRow(Base):
    __tablename__ = "llm_calls"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"), index=True)
    stage: Mapped[str] = mapped_column(String(40))
    model: Mapped[str] = mapped_column(String(60))
    requirement_id: Mapped[str] = mapped_column(String(50), default="")   # 요구사항별 호출이면 그 ID
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cache_read_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cache_write_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)

    project: Mapped[Project] = relationship(back_populates="llm_calls")
