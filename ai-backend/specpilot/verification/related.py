"""판정 맥락: 같은 기획서 안의 관련 요구사항.

"삭제할 수 없다" 같은 금지문은 누구에게·어느 화면에 적용되는지가 생략되기 쉽다. 그 범위는 같은 기획서의 다른 부분이
정해 주는 경우가 있다 (예: 다른 화면에 같은 동작의 버튼·팝업·처리가 따로 정의됨). 판정자는 요구사항을 하나씩 받으므로
그 부분을 보지 못하고 금지문을 전면 금지로 읽는다 (2026-10-08 실측: NOTICE-001-1-3, 5회 모두).

그래서 원문에 "~할 수 없다 / ~될 수 없다 / ~불가" 꼴의 금지문이 있으면, 같은 기능 묶음(ID 첫 부분, 예: NOTICE)에서
기능 이름에 그 동작이 들어간 다른 요구사항(예: '공지사항 삭제 처리')을 기획서 순서대로 참고로 붙인다.
원문에만 그 단어가 지나가는 요구사항(예: 첨부파일 x 버튼으로 삭제)은 붙이지 않는다 — 다른 대상의 같은 동작이라 혼란만 준다.
판정 대상이 아니라 범위 해석용 참고다. 지시문(verify.md)이 그렇게 쓰라고 한다.
LLM 을 부르지 않는다.
"""
from __future__ import annotations

import re

from specpilot.schemas import Requirement

MAX_RELATED = 5
MAX_TEXT_CHARS = 200

# "삭제할 수 없다", "변경될 수 없습니다", "수정 불가". 동작 이름(2글자 이상)이 바로 앞에 붙어 있을 때만.
# "입력을 할 수 없다" 처럼 조사가 끼면 동작 이름을 확정하기 어려워 잡지 않는다.
_PROHIBITION = re.compile(r"([가-힣A-Za-z]{2,})(?:할|될)\s*수\s*없|([가-힣A-Za-z]{2,})\s*불가")


def prohibited_actions(text: str) -> list[str]:
    """금지문에서 막힌 동작 이름. 예: '프론트 화면에서 삭제할 수 없다' -> ['삭제']"""
    out: list[str] = []
    for m in _PROHIBITION.finditer(text or ""):
        action = m.group(1) or m.group(2)
        if action not in out:
            out.append(action)
    return out


def _group(req_id: str) -> str:
    return req_id.split("-", 1)[0]


def find_related(req: Requirement, all_reqs: list[Requirement], max_n: int = MAX_RELATED) -> list[dict]:
    """req 의 금지문과 같은 동작을 다루는 같은 묶음의 다른 요구사항 (판정 요청에 넣을 모양). 금지문이 없으면 []."""
    actions = prohibited_actions(req.original_text)
    if not actions:
        return []
    picked = [other for other in all_reqs
              if other.id != req.id and _group(other.id) == _group(req.id) and any(a in other.feature for a in actions)]
    out = []
    for other in picked[:max_n]:
        text = other.original_text if len(other.original_text) <= MAX_TEXT_CHARS else other.original_text[:MAX_TEXT_CHARS] + "…"
        item = {"id": other.id, "feature": other.feature, "original_text": text}
        if getattr(other, "source_location", ""):
            item["source_location"] = other.source_location
        out.append(item)
    return out
