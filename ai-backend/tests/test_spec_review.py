"""기획서 확인 필요 표시 (verification/aggregate.spec_review_reason). LLM 을 부르지 않는다."""
from __future__ import annotations

import json

from specpilot.pipeline.runner import RunResult
from specpilot.schemas import AtomicRequirement, Requirement, RequirementUncertainty, Status, Verification
from specpilot.verification.aggregate import spec_review_reason

_REVIEW = RequirementUncertainty(status="NEEDS_REVIEW", reason="'비밀번호' 가 '이름' 의 오기인지 확인 필요")


def _req(req_id: str, uncertainty: RequirementUncertainty | None = None, atomic: list[RequirementUncertainty] = ()) -> Requirement:
    atoms = [AtomicRequirement(id=f"{req_id}-A{i + 1}", parent_requirement_id=req_id, feature="f", condition="c", action="a",
                               expected_result="e", original_text="원문", source_location="slide 1", uncertainty=u)
             for i, u in enumerate(atomic)]
    return Requirement(id=req_id, feature="f", condition="c", action="a", expected_result="e", original_text="원문",
                       uncertainty=uncertainty or RequirementUncertainty(), atomic_requirements=atoms)


def test_reason_from_requirement_or_atomic_without_duplicates():
    assert spec_review_reason(_req("A-1")) == ""
    assert spec_review_reason(_req("A-2", _REVIEW, [_REVIEW])) == _REVIEW.reason      # 같은 이유는 한 번만
    other = RequirementUncertainty(status="NEEDS_REVIEW", reason="형식 미정")
    assert spec_review_reason(_req("A-3", atomic=[RequirementUncertainty(), other])) == "형식 미정"
    assert "이유 없음" in spec_review_reason(_req("A-4", RequirementUncertainty(status="NEEDS_REVIEW")))


def test_flag_keeps_status_and_survives_save_load(tmp_path):
    """표시는 판정을 바꾸지 않고, result.json 에 저장된다."""
    from specpilot.schemas import ChecklistItem

    req = _req("LOGIN-003-2", _REVIEW)
    item = ChecklistItem(id="LOGIN-003-2-C1", requirement_id="LOGIN-003-2", category="DATA", description="d", keywords=[])
    v = Verification(checklist_item_id=item.id, status=Status.NOT_FOUND, evidence=[], reason="r", confidence="medium")
    result = RunResult(requirements=[req], checklist=[item], verifications=[v])

    (s,) = result.requirement_statuses()
    assert s.status == Status.NOT_FOUND and s.spec_review == _REVIEW.reason
    result.save_json(tmp_path)
    saved = json.loads((tmp_path / "result.json").read_text(encoding="utf-8"))
    assert saved["requirement_statuses"][0]["spec_review"] == _REVIEW.reason
    (s2,) = RunResult.load_json(tmp_path).requirement_statuses()
    assert s2 == s
