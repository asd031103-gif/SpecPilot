"""1단계: Requirement 하나 -> ChecklistItem 목록.

기업 자료의 "AUTO IMPLEMENTATION CHECKLIST": 요구사항을 API / LOGIC / DATA / ERROR 관점의 확인 항목으로 쪼갠다.
keywords는 다음 코드 분석 단계에서 선택적으로 사용할 수 있다.
"""

from __future__ import annotations

import json
from collections.abc import Callable

from specpilot.llm.client import call_llm, call_llm_batch
from specpilot.llm.usage import UsageRecord
from specpilot.requirements.normalizer import normalize_text, normalize_text_list
from specpilot.schemas import ChecklistItem, ChecklistItemList, Requirement


class ChecklistQualityError(ValueError):
    """LLM이 생성한 구현 체크리스트가 원문 요구사항 검토에 쓰기 어려울 때 발생한다."""


def _normalize_item(item: ChecklistItem, requirement_id: str, index: int) -> ChecklistItem:
    """체크리스트 항목을 정리하고 ID를 코드에서 결정한다."""
    description = normalize_text(item.description)
    # 다음 단계에서 쓰일 수 있는 키워드는 대소문자 중복만 제거한다. 1단계에서는 빈 배열도 허용한다.
    keywords: list[str] = []
    seen_keywords: set[str] = set()
    for keyword in normalize_text_list(item.keywords):
        key = keyword.casefold()
        if key not in seen_keywords:
            keywords.append(keyword)
            seen_keywords.add(key)

    if not description:
        raise ChecklistQualityError(f"{requirement_id}: 체크리스트 설명이 비어 있습니다.")
    # [수정] LLM이 만든 ID는 신뢰하지 않고, 순서대로 유일한 ID를 부여한다.
    return ChecklistItem(
        id=f"{requirement_id}-C{index}",
        requirement_id=requirement_id,
        category=item.category,
        description=description,
        keywords=keywords,
    )


def _fallback_item(req: Requirement) -> ChecklistItem:
    """LLM 이 항목을 하나도 안 만들었을 때: 요구사항 자체를 확인 항목 하나로 쓴다 (실행을 멈추지 않기 위해)."""
    return ChecklistItem(
        id=f"{req.id}-C1",
        requirement_id=req.id,
        category="LOGIC",
        description=normalize_text(f"{req.condition} {req.action} -> {req.expected_result}"),
        keywords=[],
    )


def _checklist_block(req: Requirement) -> str:
    # 프롬프트가 실제로 읽는 필드만 보낸다. atomic_requirements·relations·경고 같은 부가 필드는 입력 토큰만 늘린다.
    fields = {"id", "feature", "condition", "action", "business_rules", "expected_result", "exception_cases",
              "requirement_type", "original_text", "source_location"}
    return "요구사항:\n" + json.dumps(req.model_dump(mode="json", include=fields), ensure_ascii=False, indent=2)


def _finish_checklist(req: Requirement, result: ChecklistItemList, strict: bool) -> list[ChecklistItem]:
    """LLM 응답을 정리한다: ID 부여, 중복 제거, 0개면 대체 항목."""
    if not result.items:
        if strict:
            raise ChecklistQualityError(f"{req.id}: 체크리스트가 0개입니다.")
        req.validation_warnings.append("체크리스트 0개 -> 요구사항 자체를 확인 항목 1개로 대체")
        return [_fallback_item(req)]

    items: list[ChecklistItem] = []
    seen: set[str] = set()
    dropped = 0
    for raw in result.items:
        candidate = _normalize_item(raw, req.id, len(items) + 1)
        key = candidate.description.casefold()
        if key in seen:
            dropped += 1
            continue
        seen.add(key)
        items.append(candidate)
    if dropped:
        if strict:
            raise ChecklistQualityError(f"{req.id}: 같은 설명의 체크리스트 항목이 중복되었습니다.")
        req.validation_warnings.append(f"중복 체크리스트 항목 {dropped}개 제거")
    return items


def make_checklist(req: Requirement, *, strict: bool = False) -> tuple[list[ChecklistItem], UsageRecord]:
    """요구사항 하나의 체크리스트를 만든다.

    strict=False(기본): 품질 문제(0개, 중복)를 고쳐서 계속 진행한다. 병렬 실행 중 요구사항 하나 때문에
        전체 실행이 죽지 않게 하기 위해서다. 문제는 요구사항의 validation_warnings 에 남긴다.
    strict=True: 예전처럼 ChecklistQualityError 를 올린다 (프롬프트 품질 테스트용).
    """
    result, usage = call_llm("make_checklist", [_checklist_block(req)], ChecklistItemList)
    return _finish_checklist(req, result, strict), usage


def make_checklists_batch(
    reqs: list[Requirement],
    on_wait: Callable[[int, int], None] | None = None,
) -> list[tuple[list[ChecklistItem], UsageRecord]]:
    """make_checklist 와 같은 요청을 Message Batches API 로 한 번에 보낸다 (단가 50%, CLI 전용). 순서는 reqs 와 같다."""
    answers = call_llm_batch("make_checklist", [[_checklist_block(r)] for r in reqs], ChecklistItemList, on_wait=on_wait)
    return [(_finish_checklist(req, result, False), usage) for req, (result, usage) in zip(reqs, answers)]
