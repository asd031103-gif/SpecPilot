"""4단계: Requirement + 체크리스트 -> TestCase 목록 (두 층).

기업 자료: "기획서만 기반으로 테스트를 만드는 것이 아니라 '기획 의도 + 실제 구현 상태' 를 함께 반영".
0.3.13: 1층(generate_tests)은 판정을 보지 않고 기획서만으로 쓴다. 판정·비고는 후처리 코드가 붙인다.
0.3.14: 2층(generate_diff_tests)은 판정 뒤 불일치·부분구현 항목만, 판정 이유가 말하는 차이를 드러내는 테스트를 보탠다
(예: 코드가 고정글을 먼저 정렬 → 고정글을 섞은 데이터로 순서 확인). '작성 근거 = 판정 차이' 로 표시해 1층과 구분한다.

0.3.6: 기획서 확인 필요(추출 단계 NEEDS_REVIEW) 이유를 따로 알려 기준을 지어내지 않게 하고,
LLM 출력은 testgen/quality.postprocess 로 판정에 맞춰 정리한다 (추측성 비고 삭제, 중복 제거, 확신도 표시).
0.3.9: 요구사항에서 검토할 오류·제한 상황을 코드로 골라 알려 주고(실행마다 빠지는 상황이 없게),
테스트가 하나도 없는 체크리스트 항목이 남으면 그 항목만 한 번 더 요청한다.
"""
from __future__ import annotations

import json
import logging
import re

from specpilot.llm.client import call_llm
from specpilot.llm.usage import UsageRecord
from specpilot.schemas import ChecklistItem, DiffTestResult, Requirement, TestCase, TestCaseList, Verification
from specpilot.testgen.quality import BASIS_DIFF, DIFF_VERDICTS, _norm, _similar_expected, attach_verdicts, postprocess, redundant_diff
from specpilot.verification.aggregate import spec_review_reason

log = logging.getLogger(__name__)

# 요구사항 글에 이런 말이 있으면 그 오류·제한 상황을 검토하라고 알려 준다 (0.3.9).
# 동작을 기획서가 정했으면 오류 테스트, 안 정했으면 기획확인 — 판단은 프롬프트 규칙대로 LLM 이 한다.
SITUATION_HINTS: tuple[tuple[str, str], ...] = (
    ("필수값 누락", r"필수|입력하지 않|미입력|빈 ?값|입력란|입력 ?항목"),
    ("최솟값·최댓값", r"\d+\s*(자|자리|글자|MB|KB|건|개|회)|최대|최소|이상|이하|초과|미만"),
    ("잘못된 입력", r"형식|유효|검증|체크|숫자|이메일|전화번호|비밀번호"),
    ("중복 입력", r"중복|이미 (가입|등록|사용)|동일한"),
    ("조회 결과 없음", r"목록|리스트|검색|조회|게시물|이전글|다음글"),
    ("권한 없는 접근", r"관리자|권한|본인|로그인한|로그인 ?후|회원만|마이 ?페이지"),
    ("첨부파일 용량 초과", r"첨부|업로드|파일|MB"),
    ("API·서버 실패", r"저장|등록|수정|삭제|조회|검색|로그인|가입|전송|업로드|변경"),
    ("외부 서비스·네트워크 실패", r"SNS|소셜|Google|구글|Naver|네이버|카카오|Kakao|외부|AI|인증 메일|메일 발송"),
)


def situations_in_text(text: str) -> list[str]:
    return [name for name, pattern in SITUATION_HINTS if re.search(pattern, text or "", re.IGNORECASE)]


def requirement_text(req: Requirement | dict) -> str:
    get = (lambda k: req.get(k)) if isinstance(req, dict) else (lambda k: getattr(req, k, None))
    parts = []
    for k in ("feature", "condition", "action", "expected_result", "original_text", "screen", "business_rules", "exception_cases"):
        v = get(k) or ""
        parts.append(" ".join(v) if isinstance(v, list) else str(v))
    return " ".join(parts)


def situations_for(req: Requirement) -> list[str]:
    return situations_in_text(requirement_text(req))


def _merge_usage(a: UsageRecord, b: UsageRecord) -> UsageRecord:
    return UsageRecord(
        stage=a.stage, model=a.model,
        input_tokens=a.input_tokens + b.input_tokens, output_tokens=a.output_tokens + b.output_tokens,
        cache_read_tokens=a.cache_read_tokens + b.cache_read_tokens, cache_write_tokens=a.cache_write_tokens + b.cache_write_tokens,
        requirement_id=a.requirement_id, from_cache=a.from_cache and b.from_cache, batch=a.batch and b.batch,
        seconds=a.seconds + b.seconds,
    )


def generate_tests(
    req: Requirement,
    items: list[ChecklistItem],
    verifications: list[Verification],
) -> tuple[list[TestCase], UsageRecord]:
    # 0.3.13: 판정(상태·확신도·이유)은 LLM 에 보내지 않는다. 테스트는 기획서 기준이고, 판정·비고는 후처리가 붙인다.
    # 그래서 틀린 판정이 테스트 내용으로 번지지 않고, 다시 판정해도 테스트를 다시 만들 필요가 없다.
    checklist_view = [{"id": it.id, "category": it.category.value, "description": it.description} for it in items]
    tc_prefix = req.id.replace("REQ-", "TC-", 1) if req.id.startswith("REQ-") else "TC-" + req.id   # REQ-004 -> TC-004, LOGIN-001-2 -> TC-LOGIN-001-2
    review = spec_review_reason(req)
    situations = situations_for(req)
    limit = max(5, len(items))
    block = (
        "요구사항:\n" + json.dumps(req.model_dump(), ensure_ascii=False, indent=2)
        + ("\n\n기획서 확인 필요: " + review if review else "")
        + "\n\n체크리스트:\n" + json.dumps(checklist_view, ensure_ascii=False, indent=2)
        + ("\n\n이 요구사항에서 검토할 오류·제한 상황: " + ", ".join(situations) if situations else "")
        + f"\n\n테스트는 최대 {limit}개입니다 (체크리스트 항목 {len(items)}개는 모두 하나 이상의 테스트로 확인)."
        + f"\n\n테스트 ID 는 {tc_prefix}-1, {tc_prefix}-2 ... 형식으로 붙이세요."
    )
    result, usage = call_llm("gen_tests", [block], TestCaseList)
    drafts = list(result.test_cases)

    # 0.3.9: 테스트가 하나도 없는 항목이 있으면 그 항목만 한 번 더 요청한다 (11/17: 6개 항목 요구사항에서 2개 누락).
    item_ids = {it.id for it in items}
    covered = {d.checklist_item_id.strip() for d in drafts}
    missing = [it for it in items if it.id not in covered]
    if missing and drafts:
        retry = (
            block
            + "\n\n이미 작성한 테스트:\n"
            + json.dumps([{"checklist_item_id": d.checklist_item_id, "title": d.title} for d in drafts], ensure_ascii=False)
            + "\n\n아직 테스트가 없는 체크리스트 항목: " + ", ".join(it.id for it in missing)
            + "\n이 항목들만 확인하는 테스트를 항목당 1개씩 작성하세요. 이미 작성한 테스트와 겹치지 않게 합니다."
        )
        extra, usage2 = call_llm("gen_tests", [retry], TestCaseList)
        added = [d for d in extra.test_cases if d.checklist_item_id.strip() in item_ids - covered]
        drafts += added
        usage = _merge_usage(usage, usage2)
        log.info("[tests] %s 빠진 항목 %d개 재요청 → %d개 추가", req.id, len(missing), len(added))

    for i, d in enumerate(drafts, start=1):
        if not d.id.startswith(tc_prefix):
            d.id = f"{tc_prefix}-{i}"
    tests, stats = postprocess(drafts, req.id, items, verifications, spec_review=review)
    if stats:
        log.info("[tests] %s 후처리: %s", req.id, dict(stats))
    # 중복을 지우면 번호가 비므로 다시 매긴다
    for i, tc in enumerate(tests, start=1):
        tc.id = f"{tc_prefix}-{i}"
    return tests, usage


def generate_diff_tests(
    req: Requirement,
    items: list[ChecklistItem],
    verifications: list[Verification],
    existing: list[TestCase],
) -> tuple[list[TestCase], UsageRecord | None]:
    """2층: 불일치·부분구현 항목에 판정 이유가 말하는 차이를 드러내는 테스트를 항목당 최대 1개 보탠다 (0.3.14).

    0.3.16: 항목마다 '테스트' 아니면 '건너뜀 + 근거' 를 반드시 내게 한다. 근거는 그 차이를 이미 드러내는 1층 테스트 ID
    (같은 항목이어야 함) 또는 '판정 이유가 원문과 맞지 않음'. 결정이 없거나 근거가 틀린 항목만 한 번 더 묻는다.
    (0.3.14·0.3.15 실측: '필요 없으면 쓰지 않음' 재량 때문에 실행마다 겨냥 항목이 9개씩 바뀌고, 고정글 정렬 함정을 한 번 놓침)
    해당 항목이 없으면 LLM 을 부르지 않는다.
    """
    by_item = {v.checklist_item_id: v for v in verifications}
    targets = [it for it in items if it.id in by_item and by_item[it.id].status.value in DIFF_VERDICTS]
    if not targets:
        return [], None
    tc_prefix = req.id.replace("REQ-", "TC-", 1) if req.id.startswith("REQ-") else "TC-" + req.id
    existing_item = {t.id: t.checklist_item_id for t in existing}
    kept: list[TestCase] = []
    skipped: dict[str, str] = {}
    usage: UsageRecord | None = None
    todo = targets
    for _attempt in range(2):
        drafts, skips, u = _ask_diff(req, todo, by_item, existing, retry=_attempt > 0)
        usage = u if usage is None else _merge_usage(usage, u)
        todo_ids = {it.id for it in todo}
        tests, stats = postprocess([d for d in drafts if d.checklist_item_id.strip() in todo_ids], req.id, todo, verifications)
        for t in tests:
            if t.checklist_item_id in {k.checklist_item_id for k in kept}:
                continue   # 항목당 1개
            same = next((e for e in existing if _norm(t.input) == _norm(e.input)
                         and (_norm(t.expected) == _norm(e.expected) or _similar_expected(t.expected, e.expected))), None)
            if same is not None or redundant_diff(t, existing):
                skipped[t.checklist_item_id] = f"1층 {same.id if same else '테스트'} 와 같은 확인 (코드가 제거)"
                continue
            t.basis = BASIS_DIFF
            kept.append(t)
        for sk in skips:
            iid = sk.checklist_item_id.strip()
            if iid not in todo_ids or iid in skipped or any(k.checklist_item_id == iid for k in kept):
                continue
            cited = sk.covered_by.strip()
            if cited and existing_item.get(cited) != iid:
                continue   # 다른 항목이거나 없는 테스트를 근거로 댔다 -> 결정 없음으로 보고 다시 묻는다
            skipped[iid] = f"{cited} 가 이미 드러냄: {sk.reason}" if cited else f"판정 이유가 원문과 맞지 않음: {sk.reason}"
        decided = {k.checklist_item_id for k in kept} | set(skipped)
        todo = [it for it in targets if it.id not in decided]
        if not todo:
            break
    order = [it.id for it in targets]
    kept.sort(key=lambda t: order.index(t.checklist_item_id))
    for i, t in enumerate(kept, start=1):
        t.id = f"{tc_prefix}-D{i}"
    attach_verdicts(kept, verifications)   # basis 를 붙인 뒤 다시 (2층 기획확인에도 판정 비고)
    log.info("[tests] %s 판정 차이 테스트 %d개 / 건너뜀 %d개 %s / 결정 없음 %s", req.id, len(kept), len(skipped),
             skipped, [it.id for it in todo])
    return kept, usage


def _ask_diff(req: Requirement, targets: list[ChecklistItem], by_item: dict[str, Verification],
              existing: list[TestCase], retry: bool) -> tuple[list, list, UsageRecord]:
    tc_prefix = req.id.replace("REQ-", "TC-", 1) if req.id.startswith("REQ-") else "TC-" + req.id
    target_ids = {it.id for it in targets}
    req_view = {k: getattr(req, k) for k in ("id", "feature", "screen", "original_text", "expected_result", "business_rules")
                if hasattr(req, k)}
    item_view = [{"id": it.id, "description": it.description, "verdict": by_item[it.id].status.value,
                  "verdict_reason": _SCREEN_PREFIX_RE.sub("", by_item[it.id].reason or "")} for it in targets]
    have = [{"id": t.id, "checklist_item_id": t.checklist_item_id, "title": t.title, "precondition": t.precondition,
             "input": t.input, "expected": t.expected} for t in existing if t.checklist_item_id in target_ids]
    block = (
        "요구사항:\n" + json.dumps(req_view, ensure_ascii=False, indent=2)
        + "\n\n판정에서 기획서와 다르다고 본 항목 (항목마다 test_cases 에 테스트 1개, 아니면 skipped 에 1개 — 반드시 둘 중 하나):\n"
        + json.dumps(item_view, ensure_ascii=False, indent=2)
        + "\n\n이미 있는 테스트 (1층, 기획서 기준):\n" + json.dumps(have, ensure_ascii=False, indent=2)
        + f"\n\n테스트 ID 는 {tc_prefix}-D1, {tc_prefix}-D2 ... 형식으로 붙이세요."
    )
    if retry:
        block += ("\n\n다시 묻습니다: 위 항목은 앞 답에서 결정이 없거나, 건너뛴 근거로 댄 테스트 ID 가 없거나 다른 항목의 것이었습니다. "
                  "테스트를 쓰거나, 같은 항목의 1층 테스트 ID 를 정확히 대세요.")
    result, usage = call_llm("gen_diff_tests", [block], DiffTestResult)
    return result.test_cases, result.skipped, usage


_SCREEN_PREFIX_RE = re.compile(r"^\[판정 대상 화면:[^\]]*\]\s*")
