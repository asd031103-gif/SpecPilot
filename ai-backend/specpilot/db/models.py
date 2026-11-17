"""DB 테이블 정의 (SQLAlchemy 2.0 스타일).

schemas.py 의 4개 단위를 그대로 테이블로 옮긴 것이고, 여기에 프로젝트(분석 단위)와 LLM 호출 로그가 붙는다.
개발 중엔 SQLite 파일 하나, 나중에 PostgreSQL 로 바꿔도 이 파일은 그대로다.
"""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text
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
    code_versions: Mapped[list["CodeVersionRow"]] = relationship(back_populates="project", cascade="all, delete-orphan")
    spec_versions: Mapped[list["SpecVersionRow"]] = relationship(back_populates="project", cascade="all, delete-orphan")


class CodeVersionRow(Base):
    """코드 버전. 처음 올린 코드가 v1(행 없음)이고, 다시 올리거나 코드 검토 탭에서 저장할 때마다 한 줄씩 생긴다.

    직전 버전과 비교한 결과(바뀐 파일, 그 파일을 근거로 쓴 요구사항)를 함께 남겨, 고른 요구사항만 다시 판정하게 한다.
    코드 자체는 data/projects/<id>/versions/v<n>/ 에 통째로 복사해 둔다 (api/main.py).
    """

    __tablename__ = "code_versions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(String(20))                  # upload | editor
    files: Mapped[list] = mapped_column(JSON, default=list)          # [{file, status, added, removed}]
    affected: Mapped[list] = mapped_column(JSON, default=list)       # 바뀐 파일을 근거·판정 코드로 쓴 요구사항 ID
    rejudged: Mapped[list] = mapped_column(JSON, default=list)       # 이 버전에서 다시 판정한 요구사항 ID
    unchanged_count: Mapped[int] = mapped_column(Integer, default=0)  # 나머지 요구사항 수 (이전 판정을 그대로 쓴다)
    new_code: Mapped[list] = mapped_column(JSON, default=list)        # 새로 생긴 파일·함수가 있는 파일 (미구현 후보 안내용)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)

    project: Mapped[Project] = relationship(back_populates="code_versions")


class SpecVersionRow(Base):
    """기획서 버전. 처음 올린 기획서가 v1(행 없음)이고, 수정본을 올릴 때마다 한 줄씩 생긴다.

    올리면 먼저 pending (AI 없이 비교만 한 미리보기). 사용자가 [추출]을 누르면 바뀐 슬라이드/페이지만 다시 추출하고 applied.
    취소하거나 다른 수정본을 올리면 discarded. 파일은 data/projects/<id>/spec_versions/v<n><확장자> 에 둔다.
    """

    __tablename__ = "spec_versions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    filename: Mapped[str] = mapped_column(String(300))               # 사용자가 올린 파일 이름
    path: Mapped[str] = mapped_column(String(500))                   # 서버에 보관한 파일
    status: Mapped[str] = mapped_column(String(20), default="pending")   # pending | applied | discarded
    mode: Mapped[str] = mapped_column(String(20), default="incremental")  # incremental(바뀐 부분만) | full(전체 다시)
    mode_reason: Mapped[str] = mapped_column(Text, default="")       # full 인 이유 (슬라이드 구분 없음 등)
    units: Mapped[list] = mapped_column(JSON, default=list)          # 슬라이드/페이지별 비교 [{status, old, new, title, requirements, with}]
    counts: Mapped[dict] = mapped_column(JSON, default=dict)         # {unchanged, modified, added, deleted}
    estimate_usd: Mapped[float | None] = mapped_column(Float, nullable=True)   # 추출 예상 비용 (정가)
    extract_units: Mapped[int] = mapped_column(Integer, default=0)   # AI 추출 호출 수 (같은 화면 슬라이드 묶음마다). 0 이면 예전 기록
    # 추출 뒤 결과 (applied 일 때)
    added: Mapped[list] = mapped_column(JSON, default=list)          # 새로 생긴 요구사항 ID
    changed: Mapped[list] = mapped_column(JSON, default=list)        # 내용이 바뀐 요구사항 ID (다시 판정 필요)
    kept: Mapped[list] = mapped_column(JSON, default=list)           # 다시 추출했지만 내용이 같아 판정을 그대로 쓴 ID
    removed: Mapped[list] = mapped_column(JSON, default=list)        # 없어진 요구사항 ID
    unchanged_count: Mapped[int] = mapped_column(Integer, default=0)  # 바뀌지 않은 슬라이드의 요구사항 수 (그대로 씀)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
    applied_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    project: Mapped[Project] = relationship(back_populates="spec_versions")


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
    # 판정 뒤 코드가 바뀌어 다시 판정이 필요하다는 표시. 버전이 바뀌어도 쌓이고, 이 요구사항을 다시 판정하면 비운다.
    # [{version, files, reason}] — reason: changed(판정에 쓴 파일이 바뀜) | new_code(미구현 후보인데 새 코드가 생김)
    #   | spec(기획서 수정본에서 새로 생기거나 내용이 바뀜. version 은 기획서 버전, previous_status 는 바뀌기 전 판정)
    stale: Mapped[list] = mapped_column(JSON, default=list)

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
    # 0.3.6 (기존 DB 에는 session._add_missing_columns 가 열을 붙인다)
    checklist_item_id: Mapped[str] = mapped_column(String(80), default="")
    test_type: Mapped[str] = mapped_column(String(20), default="")
    perspective: Mapped[str] = mapped_column(String(40), default="")
    spec_question: Mapped[str] = mapped_column(Text, default="")
    review_memo: Mapped[str] = mapped_column(Text, default="")
    verdict: Mapped[str] = mapped_column(String(20), default="")
    basis: Mapped[str] = mapped_column(String(20), default="")   # 0.3.14 작성 근거: 빈 값 = 기획서, '판정 차이'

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
    seconds: Mapped[float] = mapped_column(Float, default=0.0)   # 요청~응답 시간 (배치 호출은 0)
    batch: Mapped[bool] = mapped_column(Boolean, default=False)   # 반값 분석(Message Batches)으로 부른 호출. cost_usd 는 할인된 값
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)

    project: Mapped[Project] = relationship(back_populates="llm_calls")


class LLMBatchRow(Base):
    """반값 분석으로 보낸 배치. 서버가 꺼졌다 켜져 같은 분석을 다시 돌리면 같은 요청은 이 배치의 결과를 받아 쓴다."""

    __tablename__ = "llm_batches"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"), index=True)
    batch_id: Mapped[str] = mapped_column(String(80), index=True)
    stage: Mapped[str] = mapped_column(String(200))
    keys: Mapped[list] = mapped_column(JSON, default=list)          # 요청 키 (llm/result_cache.request_key)
    ended: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_now)
