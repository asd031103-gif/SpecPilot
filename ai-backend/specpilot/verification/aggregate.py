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

from specpilot.schemas import Requirement, RequirementStatus, Status, UncertaintyStatus, Verification


def aggregate_status(verifications: list[Verification]) -> Status:
    if not verifications:
        return Status.NEEDS_REVIEW
    statuses = [v.status for v in verifications]
    if Status.MISMATCH in statuses:
        return Status.MISMATCH
    if all(s == Status.NOT_FOUND for s in statuses):
        return Status.NOT_FOUND
    if Status.NOT_FOUND in statuses:
        # 0.3.6: 일부라도 구현(구현·부분구현)이 있어야 부분구현. 미구현 후보 + 확인필요만 있으면 구현된 것이 없으니 미구현 후보.
        # (예전 규칙은 이 경우도 부분구현으로 묶었다 — 10/7 실험의 '집계 v2' 수정, LOGIN-001-2)
        if any(s in (Status.IMPLEMENTED, Status.PARTIAL) for s in statuses):
            return Status.PARTIAL
        return Status.NOT_FOUND
    if Status.NEEDS_REVIEW in statuses:
        return Status.NEEDS_REVIEW
    if Status.PARTIAL in statuses:
        return Status.PARTIAL
    return Status.IMPLEMENTED


def spec_review_reason(requirement: Requirement) -> str:
    """추출 단계의 NEEDS_REVIEW 이유 (요구사항 자체 + 세부 요구사항). 없으면 빈 문자열.

    기획서 오기·문장 잘림·수치 누락 등 기획서 쪽 문제라 판정과 별개로 사람이 확인해야 한다.
    """
    uncertainties = [requirement.uncertainty] + [a.uncertainty for a in requirement.atomic_requirements]
    reasons: list[str] = []
    for u in uncertainties:
        if u.status != UncertaintyStatus.NEEDS_REVIEW:
            continue
        reason = u.reason.strip() or "원문만으로 확정할 수 없음 (이유 없음)"
        if reason not in reasons:
            reasons.append(reason)
    return " / ".join(reasons)


def requirement_status(requirement_id: str, verifications: list[Verification], spec_review: str = "") -> RequirementStatus:
    counts = Counter(v.status.value for v in verifications)
    return RequirementStatus(
        requirement_id=requirement_id,
        status=aggregate_status(verifications),
        item_count=len(verifications),
        counts=dict(counts),
        spec_review=spec_review,
    )
