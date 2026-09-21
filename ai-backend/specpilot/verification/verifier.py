"""3단계: 체크리스트 항목 <-> 코드 판정.

흐름 (요구사항 하나 기준):
  1. 요구사항 + 그 체크리스트 항목들의 단어로 관련 코드 조각을 검색한다  -> 코드 블록 하나
  2. 항목마다 LLM 을 부른다. 코드 블록은 모든 항목에서 똑같이 보내므로 프롬프트 캐시가 먹는다.
     (첫 호출은 캐시 쓰기, 나머지 항목들은 캐시 읽기 = 입력 단가의 10%)
  3. 돌아온 근거(파일·줄)가 실제로 보여준 코드 안에 있는지 검사한다 (grounding).

검색 결과가 비어 있으면 LLM 을 부르지 않고 '확인필요' 로 둔다. 코드가 없다고 '미구현' 이라고 단정하면 안 되기 때문이다.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field

from specpilot.code.chunker import CodeChunk
from specpilot.code.formatting import format_chunks
from specpilot.code.retriever import ChunkIndex, build_query, select_chunks
from specpilot.config import VERIFY_CODE_TOKEN_BUDGET
from specpilot.llm.client import call_llm
from specpilot.llm.usage import UsageRecord
from specpilot.schemas import ChecklistItem, Requirement, Status, Verification
from specpilot.verification.grounding import ground_evidence


@dataclass
class VerificationOutcome:
    verification: Verification
    chunks: list[CodeChunk]              # LLM 에 보여준 코드 조각
    grounding_problems: list[str] = field(default_factory=list)


def select_code_for_requirement(
    req: Requirement,
    items: list[ChecklistItem],
    index: ChunkIndex,
    token_budget: int = VERIFY_CODE_TOKEN_BUDGET,
) -> list[CodeChunk]:
    texts = [req.feature, req.condition, req.action, req.expected_result, req.original_text]
    texts += [it.description for it in items]
    keywords = [kw for it in items for kw in it.keywords]
    query = build_query(texts, keywords)
    return select_chunks(index, query, token_budget)


def verify_item(
    item: ChecklistItem,
    req: Requirement,
    chunks: list[CodeChunk],
    code_block: str | None = None,
) -> tuple[VerificationOutcome, UsageRecord | None]:
    if not chunks:
        v = Verification(
            checklist_item_id=item.id,
            status=Status.NEEDS_REVIEW,
            evidence=[],
            reason="관련 코드가 검색되지 않았습니다. 코드 범위(scope)를 지정하거나 키워드를 보완하세요.",
            confidence="low",
        )
        return VerificationOutcome(verification=v, chunks=[]), None

    code_block = code_block or ("소스코드 (각 줄 앞의 '파일:줄번호' 를 근거로 그대로 인용할 것):\n" + format_chunks(chunks))
    question = (
        "요구사항:\n" + json.dumps({"id": req.id, "feature": req.feature, "original_text": req.original_text}, ensure_ascii=False, indent=2)
        + "\n\n확인할 항목:\n" + json.dumps(item.model_dump(mode="json"), ensure_ascii=False, indent=2)
    )
    result, usage = call_llm("verify", [code_block, question], Verification, cache_until_block=1)
    result.checklist_item_id = item.id
    result, problems = ground_evidence(result, chunks)
    return VerificationOutcome(verification=result, chunks=chunks, grounding_problems=problems), usage
