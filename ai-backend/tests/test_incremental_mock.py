# 김승철: 증분 요구사항 추출 모의 테스트 (Claude API 호출 없음)
"""실제 PPTX 로 변경 감지·부분 추출·기존 결과 재사용을 테스트한다.

수정본은 원본(data/thinktree/spec_v0_2.pptx)을 테스트 안에서 고쳐 만든다: 4번 슬라이드 문구 수정, 7번 뒤에 새 슬라이드,
원래 10번 슬라이드 삭제. 기존 요구사항은 슬라이드당 1개씩 가상으로 만들고 LLM 추출 함수는 모의 함수로 바꾼다.
실제 추출 품질 검증은 아니다. 원본 PPTX 가 없으면 건너뛴다.
"""
from __future__ import annotations

import copy
import re
from pathlib import Path
from unittest.mock import patch

import pytest

from specpilot.documents.document_diff import compare_document_texts, split_document_units
from specpilot.documents.parsers import read_document
from specpilot.requirements.incremental_extractor import incremental_extract_requirements
from specpilot.schemas import Requirement

OLD_PATH = Path(__file__).resolve().parents[1] / "data/thinktree/spec_v0_2.pptx"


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


def _modified_pptx(tmp_path: Path) -> Path:
    """4번 슬라이드 문구 수정, 7번 뒤에 새 슬라이드 삽입, 원래 10번 슬라이드 삭제."""
    from pptx import Presentation
    from pptx.util import Inches

    prs = Presentation(OLD_PATH)
    ids = prs.slides._sldIdLst
    s4 = prs.slides[3]
    box = next(sh for sh in s4.shapes if sh.has_text_frame and sh.text_frame.text.strip())
    box.text_frame.paragraphs[-1].add_run().text = " 수정된 문구"
    # 새 슬라이드를 먼저 만든다 (지운 뒤에 만들면 파일 이름이 겹쳐 다른 슬라이드를 덮어쓴다)
    new = prs.slides.add_slide(prs.slide_layouts[0])
    new.shapes.add_textbox(Inches(1), Inches(1), Inches(6), Inches(1)).text_frame.text = "새 화면 NEW-001 설명 문구"
    old10 = list(ids)[9]
    prs.part.drop_rel(old10.rId)                                   # 원래 10번 삭제 (연결까지 끊는다)
    ids.remove(old10)
    new_id = list(ids)[-1]
    ids.remove(new_id)
    ids.insert(7, new_id)                                          # 7번 뒤 (새 8번)
    path = tmp_path / "spec_v0_2_modified.pptx"
    prs.save(path)
    return path


def test_document_diff_pages_and_shift():
    old = "--- page 1 ---\nA 화면 설명\n--- page 2 ---\nB 화면 설명\n--- page 3 ---\nC 화면 설명"
    new = "--- page 1 ---\nA 화면 설명\n--- page 2 ---\n새 화면 Z 전혀 다른 내용입니다\n--- page 3 ---\nB 화면 설명 수정\n--- page 4 ---\nC 화면 설명"
    diff = compare_document_texts(old, new)
    assert diff.counts() == {"unchanged": 2, "modified": 1, "added": 1, "deleted": 0}
    moved = next(c for c in diff.changes if c.old and c.old.number == 3)
    assert moved.status == "unchanged" and moved.new.number == 4      # 번호가 밀려도 같은 슬라이드


@pytest.fixture
def pptx_pair(tmp_path):
    if not OLD_PATH.is_file():
        pytest.skip(f"{OLD_PATH} 가 없어 건너뜀 (ThinkTree 기획서를 data/thinktree/ 에 넣으면 실행)")
    return OLD_PATH, _modified_pptx(tmp_path)


def test_incremental_extracts_only_changed_slides(pptx_pair):
    old_path, new_path = pptx_pair
    old_units = split_document_units(read_document(old_path))
    assert all(u.kind == "slide" for u in old_units), "PPTX 슬라이드 파싱에 실패했습니다."
    previous = [make_requirement(f"MOCK-OLD-{u.number:02d}", u.number, u.content, old_path.name) for u in old_units]
    snapshot = copy.deepcopy([r.model_dump(mode="json") for r in previous])
    calls: list[int] = []

    def fake_extract(spec_text: str, *, parallel: int, source_document: str):
        slide = int(re.match(r"--- slide (\d+) ---", spec_text).group(1))
        calls.append(slide)
        return [make_requirement(f"MOCK-NEW-{slide:02d}", slide, spec_text, source_document)], []

    with patch("specpilot.requirements.incremental_extractor.extract_requirements", side_effect=fake_extract):
        result = incremental_extract_requirements(old_path, new_path, previous_requirements=previous, parallel=1)

    n = len(old_units)
    assert result.diff.counts() == {"unchanged": n - 2, "modified": 1, "added": 1, "deleted": 1}, result.diff.counts()
    assert sorted(calls) == [4, 8], f"변경된 슬라이드 외에 추출을 시도했습니다: {calls}"   # 동시에 추출하므로 순서는 보지 않는다
    assert len(result.reused_ids) == n - 2
    assert result.replaced_ids == ["MOCK-OLD-04"] and result.deleted_ids == ["MOCK-OLD-10"]
    assert set(result.removed_ids) == {"MOCK-OLD-04", "MOCK-OLD-10"}
    ids = [r.id for r in result.requirements]
    assert len(ids) == n and len(set(ids)) == n
    moved = next(r for r in result.requirements if r.id == "MOCK-OLD-08")
    assert moved.source_location == "slide 9"                          # 새 슬라이드가 끼어 번호가 밀림
    assert [r.model_dump(mode="json") for r in previous] == snapshot, "입력 요구사항이 수정됐습니다."


def test_same_document_calls_no_llm(pptx_pair):
    old_path, _ = pptx_pair
    previous = [make_requirement(f"MOCK-OLD-{u.number:02d}", u.number, u.content, old_path.name)
                for u in split_document_units(read_document(old_path))]
    with patch("specpilot.requirements.incremental_extractor.extract_requirements", side_effect=AssertionError("추출 호출")):
        same = incremental_extract_requirements(old_path, old_path, previous_requirements=previous)
    assert len(same.reused_ids) == len(previous) and not same.extracted_ids and not same.removed_ids


def test_unclear_location_stops_before_llm(pptx_pair):
    old_path, new_path = pptx_pair
    previous = [make_requirement(f"MOCK-OLD-{u.number:02d}", u.number, u.content, old_path.name)
                for u in split_document_units(read_document(old_path))]
    previous[0].source_location = "위치 확인 필요"
    with patch("specpilot.requirements.incremental_extractor.extract_requirements", side_effect=AssertionError("추출 호출")):
        with pytest.raises(ValueError, match="출처|위치"):
            incremental_extract_requirements(old_path, new_path, previous_requirements=previous)
