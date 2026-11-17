"""1단계 비용 절감: system 프롬프트 캐시, 응답 재사용, 첫 호출 먼저(캐시 준비), Batch API, 1단계 정확도 측정 스크립트."""

from __future__ import annotations

import importlib.util
import json

import pytest

from specpilot import config
from specpilot.documents.parsers import read_document
from specpilot.llm.client import call_llm
from specpilot.pipeline.runner import STAGE1_STAGES, run_pipeline
from specpilot.schemas import ChecklistItemList

BACKEND_SCRIPTS = __import__("pathlib").Path(__file__).resolve().parents[1] / "scripts"


def _stage1(spec, **kwargs):
    return run_pipeline(read_document(spec), stages=STAGE1_STAGES, **kwargs)


def _snapshot(result):
    return ([r.model_dump(mode="json") for r in result.requirements], [c.model_dump(mode="json") for c in result.checklist])


def test_system_prompt_cached_only_for_stage1(fake_llm, stage1_spec, thinktree, ai_checklist):
    spring, _, _ = thinktree
    run_pipeline(read_document(stage1_spec), spring)
    by_schema = {}
    for call in fake_llm.calls:
        by_schema.setdefault(call["schema"], set()).add(call["system_cached"])
    assert by_schema["RequirementDraftList"] == {True}
    assert by_schema["ChecklistItemList"] == {True}
    assert by_schema["VerificationList"] == {True}       # 판정도 지시문 캐시 (모든 호출에 같은 지시문)
    assert by_schema["TestCaseList"] == {True}           # 테스트 지시문도 길고 모든 호출에 같다
    assert by_schema["ScreenSelection"] == {False}       # 코드 선택 지시문은 짧아 system 캐시를 켜지 않는다


def test_second_run_reuses_stage1_responses(fake_llm, stage1_spec):
    spec = stage1_spec
    first = _stage1(spec, parallel=1)
    n_first = len(fake_llm.calls)
    second = _stage1(spec, parallel=4)

    assert len(fake_llm.calls) == n_first                 # API 를 한 번도 더 부르지 않음
    assert _snapshot(second) == _snapshot(first)          # 결과도 같음
    u = second.usage.summary()
    assert u["calls"] == 0 and u["reused"] == n_first and u["total_cost_usd"] == 0


def test_reuse_key_changes_with_prompt(fake_llm, monkeypatch):
    import specpilot.llm.client as client_module

    block = ['요구사항:\n{"id": "REQ-001"}']
    call_llm("make_checklist", block, ChecklistItemList)
    call_llm("make_checklist", block, ChecklistItemList)
    assert len(fake_llm.calls) == 1

    original = client_module.load_prompt
    monkeypatch.setattr(client_module, "load_prompt", lambda stage: original(stage) + "\n- 새 규칙")
    call_llm("make_checklist", block, ChecklistItemList)
    assert len(fake_llm.calls) == 2                       # 프롬프트를 고치면 다시 부른다


def test_reuse_can_be_disabled(fake_llm, stage1_spec, monkeypatch):
    monkeypatch.setattr(config, "RESULT_CACHE_ENABLED", False)
    spec = stage1_spec
    _stage1(spec, parallel=1)
    n_first = len(fake_llm.calls)
    _stage1(spec, parallel=1)
    assert len(fake_llm.calls) == 2 * n_first


def test_parallel_checklist_runs_first_requirement_alone(fake_llm, stage1_spec, ai_checklist):
    spec = stage1_spec
    result = _stage1(spec, parallel=4)
    checklist_calls = [c for c in fake_llm.calls if c["schema"] == "ChecklistItemList"]
    assert f'"id": "{result.requirements[0].id}"' in checklist_calls[0]["text"]


def test_batch_gives_same_result_at_half_price(fake_llm, stage1_spec, monkeypatch, ai_checklist):
    monkeypatch.setattr(config, "RESULT_CACHE_ENABLED", False)
    spec = stage1_spec
    normal = _stage1(spec, parallel=1)
    batched = _stage1(spec, batch=True)

    assert _snapshot(batched) == _snapshot(normal)
    assert len(fake_llm.batches.submitted) == 2           # 추출 1번 + 체크리스트 1번
    n, b = normal.usage.summary(), batched.usage.summary()
    assert b["calls"] == n["calls"]
    assert all(s["batch_calls"] == s["calls"] for s in b["by_stage"].values())
    assert b["total_cost_usd"] == pytest.approx(n["total_cost_usd"] / 2, abs=1e-4)


def test_batch_failed_request_falls_back_to_normal_call(fake_llm, stage1_spec, ai_checklist):
    spec = stage1_spec
    fake_llm.batches.fail_first_of = "ChecklistItem"
    result = _stage1(spec, batch=True)
    assert result.items_of(result.requirements[0].id)      # 실패한 요구사항도 체크리스트가 있음
    usage = [r for r in result.usage.records if r.stage == "make_checklist"]
    assert sum(not r.batch for r in usage) == 1            # 그 하나만 일반 호출


def test_batch_skips_reused_requests(fake_llm, stage1_spec):
    spec = stage1_spec
    _stage1(spec, parallel=1)
    _stage1(spec, batch=True)
    assert fake_llm.batches.submitted == []                # 전부 재사용 -> 배치 제출 안 함


# ---------------------------------------------------------------------------
# scripts/eval_stage1.py
# ---------------------------------------------------------------------------
def _eval_module():
    spec = importlib.util.spec_from_file_location("eval_stage1", BACKEND_SCRIPTS / "eval_stage1.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _req(rid, original, **fields):
    base = {"id": rid, "feature": "f", "condition": "c", "action": "a", "expected_result": "e",
            "business_rules": [], "exception_cases": [], "original_text": original, "translated_text": ""}
    return base | fields


def test_eval_stage1_gold(capsys):
    ev = _eval_module()
    result = {
        "requirements": [
            _req("NOTICE-002-7-1", "첨부파일은 하나만 업로드 가능하다."),
            _req("NOTICE-002-7-2", "* error-msg: 첨부파일의 크기는 50MB이하만 가능합니다."),
            _req("LOGIN-001-2", "포커스 아웃시 이메일 형식을 체크한다."),
        ],
        "checklist": [
            {"requirement_id": "NOTICE-002-7-1", "description": "첨부파일을 하나만 허용한다"},
            {"requirement_id": "NOTICE-002-7-2", "description": "\"첨부파일의 크기는 50MB이하만 가능합니다\" 메시지 표시"},
        ],
    }
    gold = {"items": [
        {"id": "NOTICE-002-7", "must_include": ["하나", "첨부파일의 크기는 50MB이하만 가능합니다."]},
        {"id": "LOGIN-001-2", "must_include": ["이메일 형식이 올바르지 않습니다"]},
        {"id": "LOGIN-001-E", "must_include": ["로그인 정보가 올바르지 않습니다"]},
    ]}
    assert ev.evaluate_gold(result, gold) == (1, 3)
    out = capsys.readouterr().out
    assert "요구사항에 없음: 이메일 형식이 올바르지 않습니다" in out
    assert "LOGIN-001-E" in out and "요구사항 없음" in out


def test_eval_stage1_compare_finds_lost_values():
    ev = _eval_module()
    old = {"requirements": [_req("NOTICE-002-1", "제목은 50자까지 입력할 수 있다.", business_rules=["제목은 50자까지"]),
                            _req("NOTICE-002-6", "2000자까지 작성 가능하다.", business_rules=["2000자까지"])],
           "checklist": []}
    new = {"requirements": [_req("NOTICE-002-1", "제목은 50자까지 입력할 수 있다.", business_rules=["제목 길이 제한"])],
           "checklist": []}
    assert ev.compare(new, old) == 2                       # 요구사항 하나 사라짐 + 50자 값 사라짐
    assert ev.compare(old, old) == 0


def test_stage1_gold_file_is_valid():
    gold = json.loads((BACKEND_SCRIPTS.parent / "sample" / "thinktree" / "ground_truth_stage1.json").read_text(encoding="utf-8"))
    ids = [g["id"] for g in gold["items"]]
    assert len(ids) == len(set(ids)) and all(g["must_include"] for g in gold["items"])


def test_verify_groups_requirements_that_see_the_same_code(fake_llm, stage1_spec, thinktree, monkeypatch):
    """같은 코드를 보는 요구사항끼리 묶어, 첫 판정이 코드를 캐시에 넣은 뒤 나머지가 읽는다. 보내는 내용은 그대로."""
    monkeypatch.setattr(config, "RESULT_CACHE_ENABLED", False)
    spring, _, _ = thinktree
    result = run_pipeline(read_document(stage1_spec), spring, parallel=4)
    verify_calls = [c for c in fake_llm.calls if c["schema"] == "VerificationList"]
    code_of = lambda c: c["text"].split("요구사항:\n", 1)[0]      # noqa: E731 - 코드 블록 (질문 앞부분)
    seen: dict[str, int] = {}
    for c in verify_calls:
        seen[code_of(c)] = seen.get(code_of(c), 0) + 1
    shared = {code for code, n in seen.items() if n > 1}
    assert shared, "테스트 기획서에 같은 코드를 보는 요구사항이 있어야 묶음을 확인할 수 있다"
    for c in verify_calls:
        assert c["cached"] == (code_of(c) in shared)                # 혼자인 요구사항은 캐시 저장 요금을 내지 않는다
    # 묶음마다 첫 판정이 모두 끝난 뒤에 나머지가 나간다 (캐시는 첫 응답 뒤에 읽을 수 있다)
    order = [code_of(c) for c in verify_calls]
    first_seen = {code: order.index(code) for code in shared}
    later = [i for i, code in enumerate(order) if code in shared and i != first_seen[code]]
    assert max(first_seen.values()) < min(later)
    # 묶어 돌려도 판정 결과의 순서·개수는 요구사항 순서 그대로
    assert [v.checklist_item_id for v in result.verifications] == [it.id for it in result.checklist]
