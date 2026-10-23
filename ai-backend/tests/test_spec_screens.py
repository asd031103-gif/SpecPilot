"""요구사항이 속한 기획서 화면 이름 (verification/spec_screens.py). LLM 을 부르지 않는다."""
from __future__ import annotations

import json
from pathlib import Path

from specpilot.schemas import Requirement
from specpilot.verification.spec_screens import build_screen_map, spec_screen_of


def _req(req_id: str, screen: str = "") -> Requirement:
    return Requirement(id=req_id, feature="f", condition="c", action="a", expected_result="e",
                       original_text="원문", screen=screen)


def test_screen_field_first_then_map(tmp_path: Path):
    """추출 때 남긴 screen 이 먼저, 없으면 화면 코드로 표에서, 둘 다 없으면 빈 값."""
    table = tmp_path / "screen_map.json"
    table.write_text(json.dumps({"_설명": "x", "ORDER-002": "주문 상세 > 취소 확인 팝업"}, ensure_ascii=False),
                     encoding="utf-8")
    assert spec_screen_of(_req("ORDER-002-B", screen="주문 상세"), str(table)) == "주문 상세"
    assert spec_screen_of(_req("ORDER-002-B"), str(table)) == "주문 상세 > 취소 확인 팝업"
    assert spec_screen_of(_req("ORDER-009-1"), str(table)) == ""
    assert spec_screen_of(_req("ORDER-002-B"), "") == ""          # 표 꺼짐


def test_build_screen_map_uses_most_common_value_per_screen_code():
    reqs = [_req("ORDER-002-0", "주문 상세 > 취소 확인 팝업"), _req("ORDER-002-A", "주문 상세 > 취소 확인 팝업"),
            _req("ORDER-002-B", "취소 확인 팝업"), _req("ORDER-001-1", "주문 목록"),
            _req("ORDER-001-2"), _req("REQ-001", "어딘가")]       # screen 없음 / 화면 코드 없는 ID 는 빼고
    assert build_screen_map(reqs) == {"ORDER-002": "주문 상세 > 취소 확인 팝업", "ORDER-001": "주문 목록"}


def test_requirement_without_screen_field_still_loads():
    """screen 필드가 없는 예전 결과(output/result.json)도 그대로 읽힌다."""
    data = _req("ORDER-001-1").model_dump()
    data.pop("screen")
    assert Requirement(**data).screen == ""
