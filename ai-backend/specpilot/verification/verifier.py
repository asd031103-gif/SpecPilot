"""3단계: 체크리스트 항목 <-> 코드 판정.

흐름 (요구사항 하나 기준):
  1. 코드 지도에서 고른 화면·컴포넌트와 그 의존 코드가 코드 조각으로 들어온다 (codemap.navigator → codemap.context)
     -> 코드 블록 하나
  2. 항목들을 묶어 LLM 을 한 번 부른다 (VERIFY_BATCH_SIZE 개씩). 항목마다 부르면 같은 코드 블록을
     항목 수만큼 다시 보내고 시간도 그만큼 걸리기 때문이다. 묶음이 여러 개일 때만 코드 블록을 캐시한다.
     LLM 이 빠뜨린 항목은 '확인필요' 로 채운다.
  3. 돌아온 근거(파일·줄)가 실제로 보여준 코드 안에 있는지 검사한다 (grounding).

LLM 호출이 실패하면(잘림·스키마 불일치·API 오류) 그 묶음의 항목만 '확인필요' 로 두고 계속 간다.
고른 코드가 없으면 LLM 을 부르지 않고 '확인필요' 로 둔다. 코드가 없다고 '미구현' 이라고 단정하면 안 되기 때문이다.
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field

from specpilot.code.chunk import CodeChunk
from specpilot.code.formatting import format_chunks
from specpilot.config import VERIFY_BATCH_SIZE, VERIFY_STAGE
from specpilot.llm.client import LLMError, call_llm
from specpilot.llm.usage import UsageRecord
from specpilot.schemas import ChecklistItem, Requirement, Status, Verification, VerificationList
from specpilot.verification.grounding import ground_evidence
from specpilot.verification.spec_screens import spec_screen_of

log = logging.getLogger(__name__)


@dataclass
class VerificationOutcome:
    verification: Verification
    chunks: list[CodeChunk]              # LLM 에 보여준 코드 조각
    grounding_problems: list[str] = field(default_factory=list)


CODE_BLOCK_HEADER = "소스코드 (근거는 조각 제목 '### 파일:' 의 경로 + 줄 앞 번호를 그대로 인용할 것):\n"


def _needs_review(item: ChecklistItem, reason: str) -> Verification:
    return Verification(checklist_item_id=item.id, status=Status.NEEDS_REVIEW, evidence=[], reason=reason, confidence="low")


def verify_items(
    items: list[ChecklistItem],
    req: Requirement,
    chunks: list[CodeChunk],
    code_block: str | None = None,
    batch_size: int = VERIFY_BATCH_SIZE,
    screens: list[str] | None = None,
    related: list[dict] | None = None,
    share_code: bool = False,
) -> tuple[list[VerificationOutcome], list[UsageRecord]]:
    """요구사항 하나의 항목들을 batch_size 개씩 묶어 판정한다. 결과는 items 순서대로.

    screens: 코드 선택 단계에서 고른 화면 이름 (관련 높은 순). candidate_screens 로 보낸다.
        판정 대상 화면으로 못박지 않는다 — 고르기가 틀린 화면을 맨 앞에 두면 판정이 그 화면에 고정되기 때문이다
        (예: 원문에 다른 화면 이름이 섞인 요구사항). 판정자가 원문과 코드를 보고 후보 중에서 정한다.
    related: 같은 기획서의 관련 요구사항 (verification.related.find_related). related_requirements 로 보낸다.
        금지문의 범위(누구에게·어느 화면에)를 해석할 때 쓰는 참고이고, 판정 대상이 아니다.
    share_code: 다른 요구사항도 똑같은 코드 블록을 보낸다 (runner 가 묶어 돌린다). 그러면 코드 블록까지 캐시해
        다음 요구사항은 코드를 입력 단가의 10% 로 읽는다. 보내는 내용은 같아서 판정은 바뀌지 않는다.
    """
    if not items:
        return [], []
    if not chunks:
        reason = "관련 화면·코드를 찾지 못했습니다. 코드 범위(scope)나 화면 요약(code_selection)을 확인하세요."
        return [VerificationOutcome(verification=_needs_review(it, reason), chunks=[]) for it in items], []

    code_block = code_block or (CODE_BLOCK_HEADER + format_chunks(chunks))
    req_data: dict = {"id": req.id, "feature": req.feature, "original_text": req.original_text}
    if spec_screen := spec_screen_of(req):
        req_data["spec_screen"] = spec_screen
    if getattr(req, "source_location", ""):
        req_data["source_location"] = req.source_location
    if screens:
        req_data["candidate_screens"] = screens
    if related:
        req_data["related_requirements"] = related
    req_json = json.dumps(req_data, ensure_ascii=False, indent=2)
    batch_size = max(1, batch_size)
    # 캐시는 같은 코드 블록을 두 번 이상 보낼 때만 이득이다 (저장 1.25배, 재사용 0.1배).
    # 호출이 한 번뿐이면 저장 요금만 더 내므로 끈다.
    cache_until_block = 1 if share_code or len(items) > batch_size else 0
    outcomes: list[VerificationOutcome] = []
    usages: list[UsageRecord] = []
    for start in range(0, len(items), batch_size):
        batch = items[start:start + batch_size]
        question = (
            "요구사항:\n" + req_json
            + f"\n\n확인할 항목 ({len(batch)}개, 항목마다 판정 하나씩):\n"
            + json.dumps([it.model_dump(mode="json") for it in batch], ensure_ascii=False, indent=2)
        )
        try:
            result, usage = call_llm(VERIFY_STAGE, [code_block, question], VerificationList, cache_until_block=cache_until_block)
        except LLMError as err:
            # 묶음 하나의 실패(max_tokens 잘림, 스키마 불일치, API 오류)가 실행 전체를 취소하지 않게 한다.
            # 그때까지 판정한 다른 요구사항의 결과(와 비용)를 버리지 않기 위해서다.
            log.warning("[verify] %s 판정 실패 -> 확인필요: %s", req.id, err)
            if getattr(err, "usage", None) is not None:
                err.usage.requirement_id = req.id
                usages.append(err.usage)
            reason = f"[LLM 오류 -> 확인필요] {err}"[:500]
            outcomes += [VerificationOutcome(verification=_needs_review(it, reason), chunks=chunks) for it in batch]
            continue
        usage.requirement_id = req.id
        usages.append(usage)
        by_id = {v.checklist_item_id.strip(): v for v in result.verifications}
        for it in batch:
            v = by_id.get(it.id)
            if v is None:
                outcomes.append(VerificationOutcome(verification=_needs_review(it, "LLM 응답에 이 항목의 판정이 없습니다."), chunks=chunks))
                continue
            v, problems = ground_evidence(v, chunks)
            outcomes.append(VerificationOutcome(verification=v, chunks=chunks, grounding_problems=problems))
    return outcomes, usages
