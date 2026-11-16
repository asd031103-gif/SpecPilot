# 김승철: 증분 요구사항 추출 모의 테스트 (Claude API 호출 없음)
"""실제 PPTX 두 파일로 변경 감지·부분 추출·기존 결과 재사용을 테스트한다.

실행 위치: ai-backend
    python tests/test_incremental_mock.py

이 스크립트는 기존 요구사항을 슬라이드당 1개씩 가상으로 만들고,
LLM 추출 함수를 모의 함수로 교체한다. 실제 추출 품질 검증은 아니다.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from specpilot.documents.document_diff import split_document_units
from specpilot.documents.parsers import read_document
from specpilot.requirements.incremental_extractor import incremental_extract_requirements
from specpilot.schemas import Requirement


OLD_PATH = Path("data/thinktree/spec_v0_2.pptx")
NEW_PATH = Path("data/thinktree/spec_v0_2_modified.pptx")


def make_requirement(rid: str, slide_number: int, text: str, filename: str) -> Requirement:
    return Requirement(
        id=rid,
        feature=f"슬라이드 {slide_number} 모의 요구사항",
        condition="테스트 실행 시",
        action="기획서의 해당 부분을 확인한다",
        expected_result="변경 사항이 정확히 반영된다",
        original_text=text[:120] or "텍스트 없는 슬라이드",
        source_document=filename,
        source_location=f"slide {slide_number}",
    )


def main() -> int:
    if not OLD_PATH.is_file() or not NEW_PATH.is_file():
        print("오류: data/thinktree/에 원본과 수정본 PPTX를 모두 넣어주세요.")
        return 1

    old_units = split_document_units(read_document(OLD_PATH))
    assert all(u.kind == "slide" for u in old_units), "PPTX 슬라이드 파싱에 실패했습니다."
    previous = [
        make_requirement(f"MOCK-OLD-{u.number:02d}", u.number, u.content, OLD_PATH.name)
        for u in old_units
    ]
    original_snapshot = [r.model_dump(mode="json") for r in previous]

    calls: list[int] = []

    def fake_extract(spec_text: str, *, parallel: int, source_document: str):
        match = re.match(r"--- slide (\d+) ---", spec_text)
        assert match, "LLM에 전달된 입력에 슬라이드 출처가 없습니다."
        slide_number = int(match.group(1))
        calls.append(slide_number)
        return ([make_requirement(
            f"MOCK-NEW-{slide_number:02d}", slide_number, spec_text, source_document
        )], [])

    # 핵심: LLM 호출 함수를 교체하여 실제 API 요청을 100% 차단한다.
    with patch("specpilot.requirements.incremental_extractor.extract_requirements", side_effect=fake_extract) as mock_llm:
        result = incremental_extract_requirements(
            OLD_PATH, NEW_PATH, previous_requirements=previous, parallel=1
        )
        assert mock_llm.call_count == 2, f"부분 재추출 호출 횟수가 다릅니다: {mock_llm.call_count}"

    assert result.diff.counts() == {
        "unchanged": 13, "modified": 1, "added": 1, "deleted": 1
    }, result.diff.counts()
    assert calls == [4, 8], f"변경된 슬라이드 외에 추출을 시도했습니다: {calls}"
    assert len(result.reused_ids) == 13, result.reused_ids
    assert len(result.extracted_ids) == 2, result.extracted_ids
    assert result.replaced_ids == ["MOCK-OLD-04"], result.replaced_ids
    assert result.deleted_ids == ["MOCK-OLD-10"], result.deleted_ids
    assert set(result.removed_ids) == {"MOCK-OLD-04", "MOCK-OLD-10"}
    assert len(result.requirements) == 15, len(result.requirements)
    assert len({r.id for r in result.requirements}) == len(result.requirements)
    assert "MOCK-OLD-10" not in {r.id for r in result.requirements}
    assert "MOCK-OLD-04" not in {r.id for r in result.requirements}
    assert "MOCK-OLD-08" in {r.id for r in result.requirements}
    moved = next(r for r in result.requirements if r.id == "MOCK-OLD-08")
    assert moved.source_location == "slide 9", moved.source_location
    assert [r.model_dump(mode="json") for r in previous] == original_snapshot, "입력 요구사항이 수정됐습니다."

    # 동일 문서 비교: 모든 이전 요구사항을 재사용하고 LLM을 호출하지 않아야 한다.
    with patch("specpilot.requirements.incremental_extractor.extract_requirements", side_effect=AssertionError("변경 없는 문서를 추출했습니다")) as mock_llm:
        same = incremental_extract_requirements(OLD_PATH, OLD_PATH, previous_requirements=previous)
        assert mock_llm.call_count == 0
    assert len(same.reused_ids) == len(previous)
    assert not same.extracted_ids and not same.removed_ids

    # 불명확한 출처는 재사용하지 않고 오류 처리해야 한다.
    ambiguous = [req.model_copy(deep=True) for req in previous]
    ambiguous[0].source_location = "위치 확인 필요"
    with patch("specpilot.requirements.incremental_extractor.extract_requirements", side_effect=AssertionError("위치 검증 전에 LLM을 호출했습니다")):
        try:
            incremental_extract_requirements(OLD_PATH, NEW_PATH, previous_requirements=ambiguous)
        except ValueError as exc:
            assert "출처" in str(exc) or "위치" in str(exc)
        else:
            raise AssertionError("출처가 불분명한 요구사항을 허용했습니다")

    print("[통과] 변경 감지: 변경 없음 13 / 수정 1 / 추가 1 / 삭제 1")
    print(f"[통과] 모의 LLM 호출: {calls}번 슬라이드만 {len(calls)}회")
    print(f"[통과] 요구사항 재사용: {len(result.reused_ids)}개")
    print(f"[통과] 요구사항 재추출: {len(result.extracted_ids)}개")
    print(f"[통과] 수정/삭제된 기존 요구사항 무효화: {len(result.removed_ids)}개")
    print("[통과] 슬라이드 번호 이동: 기존 slide 8 -> 새 slide 9")
    print("[통과] 기존 요구사항 불변, 병합 ID 중복 없음")
    print("[통과] 변경 없는 문서의 LLM 호출 0회")
    print("[통과] 출처 불명확 시 안전하게 중단")
    print("모든 모의 테스트 통과. 실제 API 호출: 0회")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except AssertionError as exc:
        print(f"[실패] {exc}")
        sys.exit(1)
