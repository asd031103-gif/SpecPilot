"""요구사항이 속한 기획서 화면 이름 (예: 공지사항 수정(삭제 팝업)).

추출 때 요구사항마다 screen 필드를 남기고(extract_requirements.md), 그 필드가 없는 예전 결과에는
화면 이름 표 {화면 코드(요구사항 ID 앞 두 마디, 예: NOTICE-005): 화면 이름} 를 쓴다.

추출은 기획서 표를 행마다 요구사항 하나로 나누므로, "이 버튼이 삭제 팝업 안에 있다" 같은 화면 정보가 행에서 떨어진다.
판정·화면 고르기는 요구사항을 하나씩 보므로 그 정보를 모른다 (2026-10-11 블라인드: NOTICE-005-B 팝업 경로, LOGIN-003-2 화면 혼동).
표는 D(VER04-EXP) 의 sample/thinktree/screen_map.json 과 같은 형식 (지금은 기획서 슬라이드 머리 텍스트로 손으로 만든 것).
screen 필드도 없고 SPECPILOT_SCREEN_MAP 도 비어 있으면 아무것도 붙이지 않는다. LLM 을 부르지 않는다.
"""
from __future__ import annotations

import json
from collections import Counter
from functools import lru_cache
from pathlib import Path

from specpilot.config import BACKEND_DIR, SCREEN_MAP_PATH
from specpilot.schemas import Requirement


@lru_cache(maxsize=4)
def _load(path: str) -> dict[str, str]:
    p = Path(path)
    if not p.is_absolute():
        p = BACKEND_DIR / p
    data = json.loads(p.read_text(encoding="utf-8"))
    return {k: v for k, v in data.items() if not k.startswith("_") and isinstance(v, str)}


def screen_code(req_id: str) -> str:
    """요구사항 ID 앞 두 마디. LOGIN-003-2 -> LOGIN-003"""
    return "-".join(req_id.split("-")[:2])


def spec_screen_of(req: Requirement, path: str = SCREEN_MAP_PATH) -> str:
    """요구사항이 속한 기획서 화면 이름. 추출 때 남긴 req.screen 이 먼저, 없으면 화면 이름 표. 둘 다 없으면 ''."""
    if req.screen:
        return req.screen
    if not path:
        return ""
    return _load(path).get(screen_code(req.id), "")


def build_screen_map(requirements: list[Requirement]) -> dict[str, str]:
    """추출 결과의 screen 필드로 화면 이름 표를 만든다 (화면 코드마다 가장 많이 나온 값).

    screen 필드가 없는 예전 기준선에 같은 형식의 표로 끼워 쓰거나, 손으로 만든 표와 비교할 때 쓴다 (scripts/make_screen_map.py).
    """
    counts: dict[str, Counter[str]] = {}
    for req in requirements:
        if req.screen and len(req.id.split("-")) >= 3:
            counts.setdefault(screen_code(req.id), Counter())[req.screen] += 1
    return {code: c.most_common(1)[0][0] for code, c in counts.items()}
