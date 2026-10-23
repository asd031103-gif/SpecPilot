"""LLM이 추출한 요구사항을 저장·비교하기 전에 일관된 형태로 정리한다."""

from __future__ import annotations

import re
import unicodedata

from specpilot.schemas import (
    AtomicRequirement,
    Requirement,
    RequirementRelation,
    RequirementUncertainty,
)

_SPACE = re.compile(r"[ \t\r\f\v]+")
_BLANK_LINES = re.compile(r"\n{3,}")
_ID_SEPARATORS = re.compile(r"[\s_./]+")
_DASHES = re.compile(r"-+")


def normalize_text(value: str) -> str:
    """보이는 내용은 유지하면서 공백·줄바꿈 차이만 없앤다."""
    value = unicodedata.normalize("NFC", value or "")
    lines = [_SPACE.sub(" ", line).strip() for line in value.splitlines()]
    return _BLANK_LINES.sub("\n\n", "\n".join(lines)).strip()


def normalize_requirement_id(value: str, fallback_index: int) -> str:
    """REQ-001처럼 검색과 DB 키로 안전한 요구사항 ID를 만든다."""
    cleaned = _ID_SEPARATORS.sub("-", normalize_text(value).upper())
    cleaned = _DASHES.sub("-", cleaned).strip("-")
    return cleaned or f"REQ-{fallback_index:03d}"


def normalize_text_list(values: list[str]) -> list[str]:
    """업무규칙·예외 목록에서 공백 항목을 제거하고 같은 문장을 한 번만 남긴다."""
    normalized: list[str] = []
    seen: set[str] = set()
    for value in values:
        cleaned = normalize_text(value)
        if cleaned and cleaned not in seen:
            normalized.append(cleaned)
            seen.add(cleaned)
    return normalized


def _normalize_uncertainty(value: RequirementUncertainty) -> RequirementUncertainty:
    return RequirementUncertainty(
        status=value.status,
        reason=normalize_text(value.reason),
        clarification_questions=normalize_text_list(value.clarification_questions),
    )


def _normalize_relations(
    relations: list[RequirementRelation],
    requirement_id: str,
) -> list[RequirementRelation]:
    """관계의 중복·자기 참조를 제거하되, 원문 요구사항 자체는 삭제하지 않는다."""
    normalized: list[RequirementRelation] = []
    seen: set[tuple[str, str, str]] = set()
    for relation in relations:
        related_id = normalize_requirement_id(relation.related_requirement_id, 1)
        reason = normalize_text(relation.reason)
        if not reason or related_id == requirement_id:
            continue
        key = (related_id, relation.relation_type, reason)
        if key not in seen:
            normalized.append(
                RequirementRelation(
                    related_requirement_id=related_id,
                    relation_type=relation.relation_type,
                    reason=reason,
                )
            )
            seen.add(key)
    return normalized


def _normalize_atomic_requirements(
    requirement: Requirement,
    requirement_id: str,
) -> list[AtomicRequirement]:
    """원자 항목을 정리한다. LLM이 빠뜨리면 부모 요구사항 하나를 안전한 기본 원자 항목으로 만든다."""
    source = requirement.atomic_requirements or [
        AtomicRequirement(
            id=f"{requirement_id}-A1",
            parent_requirement_id=requirement_id,
            feature=requirement.feature,
            condition=requirement.condition,
            action=requirement.action,
            business_rules=requirement.business_rules,
            expected_result=requirement.expected_result,
            exception_cases=requirement.exception_cases,
            original_text=requirement.original_text,
            source_location=requirement.source_location,
            uncertainty=requirement.uncertainty,
        )
    ]
    normalized: list[AtomicRequirement] = []
    for index, atomic in enumerate(source, start=1):
        normalized.append(
            AtomicRequirement(
                id=f"{requirement_id}-A{index}",
                parent_requirement_id=requirement_id,
                feature=normalize_text(atomic.feature),
                condition=normalize_text(atomic.condition),
                action=normalize_text(atomic.action),
                business_rules=normalize_text_list(atomic.business_rules),
                expected_result=normalize_text(atomic.expected_result),
                exception_cases=normalize_text_list(atomic.exception_cases),
                original_text=normalize_text(atomic.original_text),
                source_location=normalize_text(atomic.source_location),
                uncertainty=_normalize_uncertainty(atomic.uncertainty),
            )
        )
    return normalized


def normalize_requirements(requirements: list[Requirement]) -> list[Requirement]:
    """요구사항의 텍스트와 ID를 정리하고, 중복 ID에는 -2, -3을 붙인다."""
    seen: dict[str, int] = {}
    used_ids: set[str] = set()
    normalized: list[Requirement] = []
    for index, requirement in enumerate(requirements, start=1):
        req_id = normalize_requirement_id(requirement.id, index)
        base_id = req_id
        seen[base_id] = seen.get(base_id, 0) + 1
        if seen[base_id] > 1:
            suffix = seen[base_id]
            req_id = f"{base_id}-{suffix}"
            while req_id in used_ids:
                suffix += 1
                req_id = f"{base_id}-{suffix}"
            seen[base_id] = suffix
        used_ids.add(req_id)
        # [수정] model_copy(update=...)는 Pydantic 재검증을 건너뛴다.
        # 공백만 있던 값이 normalize_text() 후 빈 값이 되는 경우도 막기 위해
        # Requirement 생성자로 다시 검증한다.
        normalized.append(
            Requirement(
                **{
                    "id": req_id,
                    "feature": normalize_text(requirement.feature),
                    "condition": normalize_text(requirement.condition),
                    "action": normalize_text(requirement.action),
                    # [추가] 새 요구사항 필드도 원문과 같은 정리 규칙을 적용한다.
                    "business_rules": normalize_text_list(requirement.business_rules),
                    "expected_result": normalize_text(requirement.expected_result),
                    "exception_cases": normalize_text_list(requirement.exception_cases),
                    "requirement_type": requirement.requirement_type,
                    "original_text": normalize_text(requirement.original_text),
                    "original_language": requirement.original_language,
                    "translated_text": normalize_text(requirement.translated_text)
                    or (normalize_text(requirement.original_text) if requirement.original_language == "ko" else ""),
                    "source_document": normalize_text(requirement.source_document),
                    "source_location": normalize_text(requirement.source_location),
                    "screen": normalize_text(requirement.screen),
                    "atomic_requirements": _normalize_atomic_requirements(requirement, req_id),
                    "uncertainty": _normalize_uncertainty(requirement.uncertainty),
                    "relations": _normalize_relations(requirement.relations, req_id),
                    "validation_warnings": normalize_text_list(requirement.validation_warnings),
                    "validation_errors": normalize_text_list(requirement.validation_errors),
                }
            )
        )
    return normalized
