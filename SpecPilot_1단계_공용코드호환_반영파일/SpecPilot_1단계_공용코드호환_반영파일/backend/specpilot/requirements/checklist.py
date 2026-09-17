"""1단계: Requirement 하나 -> ChecklistItem 목록.

기업 자료의 "AUTO IMPLEMENTATION CHECKLIST": 요구사항을 API / LOGIC / DATA / ERROR 관점의 확인 항목으로 쪼갠다.
keywords는 다음 코드 분석 단계에서 선택적으로 사용할 수 있다.
"""
from __future__ import annotations

import json

from specpilot.llm.client import call_llm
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


def make_checklist(req: Requirement) -> tuple[list[ChecklistItem], UsageRecord]:
    block = "요구사항:\n" + json.dumps(req.model_dump(), ensure_ascii=False, indent=2)
    result, usage = call_llm("make_checklist", [block], ChecklistItemList)

    if not result.items:
        raise ChecklistQualityError(f"{req.id}: 체크리스트가 0개입니다.")

    items = [
        _normalize_item(item, req.id, index)
        for index, item in enumerate(result.items, start=1)
    ]
    descriptions = [item.description.casefold() for item in items]
    if len(descriptions) != len(set(descriptions)):
        raise ChecklistQualityError(f"{req.id}: 같은 설명의 체크리스트 항목이 중복되었습니다.")
    return items, usage
