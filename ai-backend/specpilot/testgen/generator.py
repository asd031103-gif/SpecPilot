"""4단계: Requirement + 체크리스트 판정 -> TestCase 목록.

기업 자료: "기획서만 기반으로 테스트를 만드는 것이 아니라 '기획 의도 + 실제 구현 상태' 를 함께 반영".
그래서 판정 결과(불일치·미구현)를 같이 넣어 note 에 현재 코드와 다른 점이 남게 한다.
"""
from __future__ import annotations

import json

from specpilot.llm.client import call_llm
from specpilot.llm.usage import UsageRecord
from specpilot.schemas import ChecklistItem, Requirement, TestCase, TestCaseList, Verification


def generate_tests(
    req: Requirement,
    items: list[ChecklistItem],
    verifications: list[Verification],
) -> tuple[list[TestCase], UsageRecord]:
    by_item = {v.checklist_item_id: v for v in verifications}
    checklist_view = [
        {
            "id": it.id,
            "category": it.category.value,
            "description": it.description,
            "status": by_item[it.id].status.value if it.id in by_item else "미검증",
            "reason": by_item[it.id].reason if it.id in by_item else "",
        }
        for it in items
    ]
    tc_prefix = req.id.replace("REQ-", "TC-", 1) if req.id.startswith("REQ-") else "TC-" + req.id   # REQ-004 -> TC-004, LOGIN-001-2 -> TC-LOGIN-001-2
    block = (
        "요구사항:\n" + json.dumps(req.model_dump(), ensure_ascii=False, indent=2)
        + "\n\n체크리스트와 코드 검증 결과:\n" + json.dumps(checklist_view, ensure_ascii=False, indent=2)
        + f"\n\n테스트 ID 는 {tc_prefix}-1, {tc_prefix}-2 ... 형식으로 붙이세요."
    )
    result, usage = call_llm("gen_tests", [block], TestCaseList)
    tests: list[TestCase] = []
    for i, tc in enumerate(result.test_cases, start=1):
        tc.requirement_id = req.id
        if not tc.id.startswith(tc_prefix):
            tc.id = f"{tc_prefix}-{i}"
        tests.append(tc)
    return tests, usage
