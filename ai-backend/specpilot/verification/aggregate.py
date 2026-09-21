"""체크리스트 항목 판정들 -> 요구사항 하나의 판정.

규칙 (엄한 쪽이 이긴다):
  불일치 하나라도 있으면 -> 불일치
  전부 미구현 후보      -> 미구현 후보
  미구현 후보가 섞여 있음 -> 부분구현
  확인필요가 있음        -> 확인필요
  부분구현이 있음        -> 부분구현
  전부 구현             -> 구현
"""
from __future__ import annotations

from collections import Counter

from specpilot.schemas import RequirementStatus, Status, Verification


def aggregate_status(verifications: list[Verification]) -> Status:
    if not verifications:
        return Status.NEEDS_REVIEW
    statuses = [v.status for v in verifications]
    if Status.MISMATCH in statuses:
        return Status.MISMATCH
    if all(s == Status.NOT_FOUND for s in statuses):
        return Status.NOT_FOUND
    if Status.NOT_FOUND in statuses:
        return Status.PARTIAL
    if Status.NEEDS_REVIEW in statuses:
        return Status.NEEDS_REVIEW
    if Status.PARTIAL in statuses:
        return Status.PARTIAL
    return Status.IMPLEMENTED


def requirement_status(requirement_id: str, verifications: list[Verification]) -> RequirementStatus:
    counts = Counter(v.status.value for v in verifications)
    return RequirementStatus(
        requirement_id=requirement_id,
        status=aggregate_status(verifications),
        item_count=len(verifications),
        counts=dict(counts),
    )
