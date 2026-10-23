"""specpilot_v2.patch 에서 옮긴 것: --only 정확한 접두사, 판정 실패 격리, API 오류 감싸기, 잘린 호출 비용."""

from __future__ import annotations

import pytest

from specpilot.llm.client import LLMError, LLMTruncatedError, call_llm
from specpilot.pipeline.runner import RunResult, run_pipeline
from specpilot.schemas import ChecklistItemList, Requirement, Status


def _req(rid: str) -> Requirement:
    return Requirement(id=rid, feature="f", condition="c", action="a", expected_result="e", original_text="o")


def test_only_prefix_does_not_match_longer_number(fake_llm):
    existing = RunResult(requirements=[_req("LOGIN-002-1"), _req("LOGIN-002-10"), _req("LOGIN-002-1-2")])
    sub = run_pipeline(None, None, stages=("checklist",), existing=existing, only_prefixes=["LOGIN-002-1"])
    assert [r.id for r in sub.requirements] == ["LOGIN-002-1", "LOGIN-002-1-2"]   # LOGIN-002-10 은 빠짐


def test_only_prefix_warns_about_unmatched_values(fake_llm):
    messages = []
    existing = RunResult(requirements=[_req("LOGIN-002-1")])
    run_pipeline(None, None, stages=("checklist",), existing=existing, only_prefixes=["LOGIN-002-1", "NOPE"],
                 progress=lambda stage, done, total, msg: messages.append(msg))
    assert any("NOPE" in m for m in messages)


def test_verify_failure_marks_items_needs_review_and_keeps_others(fake_llm, thinktree, monkeypatch):
    spring, _, result_json = thinktree
    existing = RunResult.load_json(result_json.parent)
    original_create = fake_llm.create

    def flaky_create(**params):
        text = params["messages"][0]["content"][-1]["text"]
        if params["output_config"]["format"]["schema"]["title"] == "VerificationList" and '"LOGIN-002-C"' in text:
            fake_llm.truncate_next = True          # LOGIN-002-C 판정만 max_tokens 로 잘림
        return original_create(**params)

    monkeypatch.setattr(fake_llm, "create", flaky_create)
    result = run_pipeline(None, spring, stages=("verify",), existing=existing,
                          only_prefixes=["LOGIN-002-C", "NOTICE-001-2-1"])                # 실행 전체가 멈추지 않는다

    failed = result.verifications_of("LOGIN-002-C")
    assert failed and all(v.status == Status.NEEDS_REVIEW and v.reason.startswith("[LLM 오류") for v in failed)
    assert any(v.status != Status.NEEDS_REVIEW for v in result.verifications_of("NOTICE-001-2-1"))   # 다른 요구사항은 정상 판정
    assert sum(r.stage.startswith("verify") for r in result.usage.records) == len(result.requirements)  # 잘린 호출 비용도 집계


def test_api_error_becomes_llm_error(fake_llm, monkeypatch):
    import anthropic
    import httpx2

    def boom(**params):
        raise anthropic.APIConnectionError(request=httpx2.Request("POST", "https://api.anthropic.com/v1/messages"))

    monkeypatch.setattr(fake_llm, "create", boom)
    with pytest.raises(LLMError, match="API 오류"):
        call_llm("make_checklist", ['요구사항:\n{"id": "REQ-001"}'], ChecklistItemList)


def test_truncated_error_carries_usage(fake_llm):
    fake_llm.truncate_next = True
    with pytest.raises(LLMTruncatedError) as info:
        call_llm("make_checklist", ['요구사항:\n{"id": "REQ-001"}'], ChecklistItemList)
    assert info.value.usage is not None and info.value.usage.output_tokens > 0
