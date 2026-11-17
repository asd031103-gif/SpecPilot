"""팀 공통 데이터 형식 (이 파일의 변경은 팀 공지 후 진행한다).

파이프라인을 관통하는 4개 단위:
    Requirement  ->  ChecklistItem  ->  Verification  ->  TestCase
이 클래스들은 LLM 출력 스키마이자 API 응답 형식이다.

주의: LLM 출력 스키마로 쓰는 클래스는 모든 필드를 필수(required)로 둔다.
Anthropic 구조화 출력은 선택(optional) 필드 수에 제한이 있고, 필수 필드는 출력 순서도 보장된다.
"""
from __future__ import annotations

from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field, field_validator


class Status(str, Enum):
    """체크리스트 항목 / 요구사항의 구현 판정."""

    IMPLEMENTED = "구현"
    PARTIAL = "부분구현"
    MISMATCH = "불일치"
    NOT_FOUND = "미구현 후보"
    NEEDS_REVIEW = "확인필요"


class Category(str, Enum):
    """기업 자료의 DEVELOPMENT VIEW 4분류."""

    API = "API"        # Endpoint / Request / Response
    LOGIC = "LOGIC"    # Validation / Business Rule
    DATA = "DATA"      # Query / Update / Delete
    ERROR = "ERROR"    # Exception / Failure Case


class RequirementType(str, Enum):
    """요구사항의 성격.

    기능 요구사항만 저장하면 화면·업무규칙·예외·비기능 요구사항이 섞여
    나중에 누락 여부를 확인하기 어렵다. 문서 분석 단계에서 분류해 둔다.
    """

    FUNCTIONAL = "functional"
    UI = "ui"
    BUSINESS_RULE = "business_rule"
    EXCEPTION = "exception"
    NON_FUNCTIONAL = "non_functional"


class UncertaintyStatus(str, Enum):
    """요구사항 해석의 확실성 상태."""

    CLEAR = "CLEAR"
    NEEDS_REVIEW = "NEEDS_REVIEW"


class RequirementUncertainty(BaseModel):
    """원문만으로 확정할 수 없는 내용과 사람이 확인할 질문."""

    status: UncertaintyStatus = UncertaintyStatus.CLEAR
    reason: str = ""
    clarification_questions: list[str] = Field(default_factory=list)

    @field_validator("status", mode="before")
    @classmethod
    def _upper_status(cls, v):
        return v.upper() if isinstance(v, str) else v


class RequirementRelation(BaseModel):
    """다른 Requirement와의 관계. 원문 근거가 있을 때만 만든다."""

    related_requirement_id: str
    relation_type: Literal["dependency", "conflict", "duplicate", "related", "precedence"]
    reason: str


class AtomicRequirement(BaseModel):
    """코드 비교·테스트를 각각 수행할 수 있는 최소 요구사항 단위."""

    id: str
    parent_requirement_id: str
    feature: str
    condition: str
    action: str
    business_rules: list[str] = Field(default_factory=list)
    expected_result: str
    exception_cases: list[str] = Field(default_factory=list)
    original_text: str
    source_location: str
    uncertainty: RequirementUncertainty = Field(default_factory=RequirementUncertainty)


# ---------------------------------------------------------------------------
# 1. Requirement  (기획서 -> 요구사항)
# ---------------------------------------------------------------------------
class Requirement(BaseModel):
    id: str = Field(description="요구사항 ID. 예: REQ-004")
    feature: str = Field(description="기능 이름 (5단어 이내)")
    condition: str = Field(description="언제 / 어떤 조건에서")
    action: str = Field(description="시스템이 수행하는 처리")
    # [추가] 처리(action)와 업무규칙을 분리해야 5회/10회 같은 기준값을 코드와 비교할 수 있다.
    business_rules: list[str] = Field(
        default_factory=list,
        description="코드로 확인할 수 있는 업무 규칙 목록. 없으면 빈 배열",
    )
    expected_result: str = Field(description="기대 결과")
    # [추가] 오류·실패 조건을 별도 보관한다. 이후 ERROR 체크리스트 생성의 근거가 된다.
    exception_cases: list[str] = Field(
        default_factory=list,
        description="오류·실패·예외 상황 목록. 없으면 빈 배열",
    )
    # [추가] 기능 / 화면 / 업무규칙 / 예외 / 비기능을 구분해 누락 점검에 사용한다.
    requirement_type: RequirementType = RequirementType.FUNCTIONAL
    original_text: str = Field(description="기획서 원문 문장 그대로")
    # [추가] 일본어·영어 원문도 UI에서 한국어 번역문과 함께 보여주기 위한 값이다.
    original_language: Literal["ko", "ja", "en", "mixed"] = "ko"
    translated_text: str = Field(
        default="",
        description="original_text 전체의 한국어 번역문. 원문이 한국어이면 원문과 동일"
    )
    # [추가] Requirement Traceability의 시작점: 어떤 문서의 어느 위치에서 왔는지 보관한다.
    source_document: str = Field(default="입력 문서", description="원본 기획·요구사항 문서 파일명")
    source_location: str = Field(
        default="문서 내 위치 확인 필요",
        description="원문 위치. 예: p.12, slide 3, 시트 회원/행 8, 2.1 로그인"
    )
    # [추가] 이 요구사항이 속한 기획서 화면. 표를 행마다 요구사항으로 나누면 "이 버튼은 삭제 팝업 안에 있다" 같은 화면 정보가
    # 행에서 떨어진다. 화면 고르기·판정이 그 정보를 쓰도록 추출 때 함께 남긴다. 예전 결과에는 없으므로 기본값은 빈 문자열.
    screen: str = Field(default="", description="속한 기획서 화면. 팝업이면 '띄우는 화면 > 팝업 이름'")
    # [추가] 하나의 부모 요구사항 안에 있는 독립 검증 단위를 별도 ID로 보관한다.
    # 기본값은 기존 저장 데이터와 호환하기 위한 것이며, normalizer가 비어 있으면 1개를 만든다.
    atomic_requirements: list[AtomicRequirement] = Field(default_factory=list)
    # [추가] 모호한 조건·수치·결과는 추측하지 않고 사람 확인 항목으로 남긴다.
    uncertainty: RequirementUncertainty = Field(default_factory=RequirementUncertainty)
    # [추가] 중복·충돌·의존 관계는 원문 요구사항을 삭제하지 않고 관계로 기록한다.
    relations: list[RequirementRelation] = Field(default_factory=list)
    # [추가] 추출 과정에서 발견한 경고·오류를 결과 JSON과 DB에 남긴다.
    validation_warnings: list[str] = Field(default_factory=list)
    validation_errors: list[str] = Field(default_factory=list)

    @field_validator("requirement_type", "original_language", mode="before")
    @classmethod
    def _lower_enum_like(cls, v):
        # 구조화 출력이 enum 값의 대소문자를 완전히 보장하지 않으므로 방어적으로 소문자화
        return v.lower() if isinstance(v, str) else v


class RequirementList(BaseModel):
    requirements: list[Requirement]


# ---------------------------------------------------------------------------
# 1'. RequirementDraft  (LLM 이 실제로 출력하는 형식)
# ---------------------------------------------------------------------------
# Requirement 는 저장·API 용 전체 형식이고, LLM 에는 이 평면(flat) 형식만 요구한다.
# 이유: Anthropic 구조화 출력은 중첩 객체·선택 필드·enum 이 많으면 "Schema is too complex" 로 거부한다.
#       (2026-09-18 실제 발생) 그래서 모든 필드를 필수 문자열/문자열 배열로 두고, 객체 변환은 서버가 한다.
class RequirementDraft(BaseModel):
    id: str = Field(description="요구사항 ID. 예: REQ-004, LOGIN-001-3-1")
    feature: str = Field(description="기능 이름 (5단어 이내, 한국어)")
    condition: str = Field(description="언제 / 어떤 조건에서. 없으면 '항상'")
    action: str = Field(description="시스템이 수행하는 처리")
    business_rules: list[str] = Field(description="코드로 확인할 기준값·정책. 없으면 빈 배열")
    expected_result: str = Field(description="기대 결과")
    exception_cases: list[str] = Field(description="오류·실패·예외 조건과 결과. 없으면 빈 배열")
    requirement_type: str = Field(description="functional | ui | business_rule | exception | non_functional")
    original_language: str = Field(description="ko | ja | en | mixed")
    original_text: str = Field(description="기획서 원문 문장 그대로")
    translated_text: str = Field(description="원문이 한국어가 아니면 한국어 번역. 한국어면 빈 문자열")
    source_location: str = Field(description="원문 위치. 예: slide 3, p.12, 시트 회원 행 8")
    screen: str = Field(description="속한 기획서 화면 이름. 팝업이면 '띄우는 화면 > 팝업 이름'. 알 수 없으면 빈 문자열")
    uncertainty_status: str = Field(description="CLEAR | NEEDS_REVIEW")
    uncertainty_reason: str = Field(description="NEEDS_REVIEW 인 이유. CLEAR 면 빈 문자열")
    clarification_questions: list[str] = Field(description="사람이 확인할 질문. 없으면 빈 배열")


class RequirementDraftList(BaseModel):
    requirements: list[RequirementDraft]


_VALID_TYPES = {t.value for t in RequirementType}
_VALID_LANGS = {"ko", "ja", "en", "mixed"}


def draft_to_requirement(draft: RequirementDraft, source_document: str) -> Requirement:
    """LLM 초안 -> 저장용 Requirement. enum 값이 어긋나면 기본값으로 보정하고 경고를 남긴다."""
    warnings: list[str] = []
    rtype = draft.requirement_type.strip().lower()
    if rtype not in _VALID_TYPES:
        warnings.append(f"requirement_type '{draft.requirement_type}' 을 functional 로 보정")
        rtype = RequirementType.FUNCTIONAL.value
    lang = draft.original_language.strip().lower()
    if lang not in _VALID_LANGS:
        warnings.append(f"original_language '{draft.original_language}' 을 ko 로 보정")
        lang = "ko"
    status = draft.uncertainty_status.strip().upper()
    if status not in {u.value for u in UncertaintyStatus}:
        unclear = bool(draft.uncertainty_reason or draft.clarification_questions)
        status = UncertaintyStatus.NEEDS_REVIEW.value if unclear else UncertaintyStatus.CLEAR.value
    return Requirement(
        id=draft.id,
        feature=draft.feature,
        condition=draft.condition,
        action=draft.action,
        business_rules=draft.business_rules,
        expected_result=draft.expected_result,
        exception_cases=draft.exception_cases,
        requirement_type=rtype,
        original_text=draft.original_text,
        original_language=lang,
        translated_text=draft.translated_text,
        source_document=source_document,
        source_location=draft.source_location or "문서 내 위치 확인 필요",
        screen=draft.screen.strip(),
        uncertainty=RequirementUncertainty(
            status=status, reason=draft.uncertainty_reason, clarification_questions=draft.clarification_questions,
        ),
        validation_warnings=warnings,
    )


# ---------------------------------------------------------------------------
# 2. ChecklistItem  (요구사항 -> 개발자가 확인할 세부 항목)
# ---------------------------------------------------------------------------
class ChecklistItem(BaseModel):
    id: str = Field(description="항목 ID. 예: REQ-004-C1")
    requirement_id: str
    category: Category
    description: str = Field(description="코드에서 확인해야 할 내용 한 문장")
    # 1단계에서는 코드 검색을 하지 않는다. 다음 단계가 필요하면 사용하되 빈 배열도 허용한다.
    keywords: list[str] = Field(description="관련 코드 검색에 쓸 식별자 후보. 1단계에서는 빈 배열 가능")

    @field_validator("id", "requirement_id", "description")
    @classmethod
    def _checklist_text_must_not_be_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("체크리스트 필수 텍스트 필드는 비어 있을 수 없습니다")
        return cleaned

    @field_validator("category", mode="before")
    @classmethod
    def _normalize_category(cls, v):
        # 구조화 출력은 enum 값의 대소문자를 완전히 보장하지 않으므로 방어적으로 대문자화
        return v.upper() if isinstance(v, str) else v


class ChecklistItemList(BaseModel):
    items: list[ChecklistItem]


# ---------------------------------------------------------------------------
# 3. Verification  (체크리스트 항목 <-> 코드 판정 + 근거)
# ---------------------------------------------------------------------------
class Evidence(BaseModel):
    file: str = Field(description="코드 앞에 붙은 파일 경로 그대로")
    start_line: int
    end_line: int
    note: str = Field(description="이 코드가 항목의 어떤 부분에 해당하는지")


class Verification(BaseModel):
    checklist_item_id: str
    status: Status
    evidence: list[Evidence]
    reason: str = Field(description="판정 이유. 확인한 값(상수, 메시지 문자열)을 그대로 인용")
    confidence: Literal["high", "medium", "low"]

    @field_validator("confidence", mode="before")
    @classmethod
    def _normalize_confidence(cls, v):
        return v.lower() if isinstance(v, str) else v


class VerificationList(BaseModel):
    """판정 단계 LLM 응답. 요구사항 하나의 항목들을 한 번에 판정한다."""

    verifications: list[Verification]


# ---------------------------------------------------------------------------
# 4. TestCase  (요구사항 + 판정 결과 -> 테스트 케이스)
# ---------------------------------------------------------------------------
TEST_TYPES = ("정상", "오류", "경계", "기획확인")
# 0.3.9: 테스트가 확인하는 상황 (기업 평가 기준 '테스트 케이스의 품질' 의 목록 + 화면 표시)
PERSPECTIVES = (
    "정상 입력", "화면 표시", "잘못된 입력", "필수값 누락", "최솟값·최댓값", "권한 없는 접근", "조회 결과 없음",
    "중복 입력", "API·서버 실패", "첨부파일 용량 초과", "외부 서비스·네트워크 실패",
)


class TestCaseDraft(BaseModel):
    """LLM 이 채우는 테스트 케이스 (0.3.6). 유형·확인 항목·기획 확인 질문을 반드시 채우게 필수 필드로 둔다.

    0.3.13: LLM 은 판정을 보지 않으므로 비고(note)·검토 메모(review_memo)를 쓰지 않는다 — 비고는 판정에서 코드가 만든다.
    """

    __test__ = False   # pytest 가 테스트 클래스로 모으지 않게

    id: str = Field(description="테스트 ID. 예: TC-004-1")
    requirement_id: str
    checklist_item_id: str = Field(description="이 테스트가 확인하는 체크리스트 항목 ID 하나. 예: LOGIN-001-2-C1")
    test_type: str = Field(description="정상 | 오류 | 경계 | 기획확인 중 하나")
    perspective: str = Field(description="확인하는 상황 하나: " + " | ".join(PERSPECTIVES))
    title: str
    precondition: str
    steps: str
    input: str = Field(description="실제로 넣을 구체적인 값. '50자 길이의 문자열' 같은 설명 대신 만드는 방법까지 적는다")
    expected: str = Field(description="기획서 기준 기대 결과. 화면에서 관찰할 수 있는 결과로 쓴다")
    spec_question: str = Field(description="test_type 이 기획확인일 때 기획자에게 물을 질문. 아니면 빈 문자열")


class TestCaseList(BaseModel):
    test_cases: list[TestCaseDraft]


class DiffSkip(BaseModel):
    """0.3.16 2층: 판정 차이 테스트를 쓰지 않은 항목과 그 근거."""
    checklist_item_id: str = Field(description="건너뛴 항목 ID")
    covered_by: str = Field(description="이 차이를 이미 드러내는 1층 테스트 ID. 판정 이유가 원문과 맞지 않아 건너뛰면 빈 문자열")
    reason: str = Field(description="건너뛴 이유 한 문장")


class DiffTestResult(BaseModel):
    """0.3.16 2층 출력: 대상 항목마다 테스트(test_cases) 아니면 건너뜀(skipped) 중 하나."""
    test_cases: list[TestCaseDraft]
    skipped: list[DiffSkip]


class TestCase(BaseModel):
    __test__ = False   # pytest 가 테스트 클래스로 모으지 않게

    id: str = Field(description="테스트 ID. 예: TC-004-1")
    requirement_id: str
    title: str
    precondition: str
    steps: str
    input: str
    expected: str = Field(description="기획서 기준 기대 결과")
    note: str = Field(description="현재 구현과 다른 점 등. 없으면 빈 문자열")
    # 0.3.6: 예전 result.json·DB 를 그대로 읽을 수 있게 기본값을 둔다.
    checklist_item_id: str = ""
    test_type: str = ""
    perspective: str = ""    # 0.3.9 검증 관점 (PERSPECTIVES)
    spec_question: str = ""
    review_memo: str = ""    # 판정과 별개인 테스트 단계 의견 (판정이 구현인데 다른 점을 적은 경우). 판정 재검토 후보
    verdict: str = ""        # 연결된 체크리스트 항목의 판정 (LLM 출력 아님, 생성 후 붙인다)
    basis: str = Field(default="", description="작성 근거. 빈 값 = 기획서, '판정 차이' = 판정 이유를 보고 차이를 겨냥한 테스트 (0.3.14)")


# ---------------------------------------------------------------------------
# 5. FixSuggestion  (틀린 요구사항 + 판정에 쓴 코드 -> 고칠 코드 추천, 코드 검토 탭)
# ---------------------------------------------------------------------------
class FixHunk(BaseModel):
    file: str = Field(description="코드 조각 제목의 파일 경로 그대로")
    start_line: int = Field(description="바꿀 첫 줄 번호. 끼워 넣을 때는 이 줄 앞에 들어간다")
    end_line: int = Field(description="바꿀 마지막 줄 번호 (포함). 끼워 넣을 때는 start_line - 1")
    new_text: str = Field(description="그 줄들을 대신할 코드. 줄번호 없이, 들여쓰기 그대로. 지울 때는 빈 문자열")


class FixSuggestion(BaseModel):
    summary: str = Field(description="무엇을 왜 바꾸는지 한두 문장. 고칠 수 없는 항목이 있으면 그 이유")
    hunks: list[FixHunk]


# ---------------------------------------------------------------------------
# 파이프라인 결과 요약 (LLM 출력 아님, API/DB 용)
# ---------------------------------------------------------------------------
class RequirementStatus(BaseModel):
    requirement_id: str
    status: Status
    item_count: int
    counts: dict[str, int]
    # 추출 단계가 원문만으로 확정할 수 없다고 표시한(NEEDS_REVIEW) 요구사항의 이유. 판정(status)은 바꾸지 않고 따로 알린다.
    spec_review: str = ""
