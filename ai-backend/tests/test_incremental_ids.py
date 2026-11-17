# 김승철: 증분 요구사항 추출 시 ID 충돌 방지 및 원자 요구사항 참조 검증
# (같은 화면 슬라이드 묶음이 들어오면서 내부 함수 대신 incremental_extract_requirements 로 확인하도록 옮김)
"""API 호출 없이 ID 충돌 해소와 같은 화면 슬라이드 묶음을 확인한다. 추출 LLM 은 슬라이드별 정해진 답을 돌려주는 가짜로 바꾼다."""
from __future__ import annotations

import re
from pathlib import Path
from unittest.mock import patch

from specpilot.requirements.incremental_extractor import extraction_groups, group_previous_requirements, incremental_extract_requirements
from specpilot.documents.document_diff import compare_document_files
from specpilot.schemas import AtomicRequirement, Requirement


def _req(rid: str, slide: int, text: str, feature: str = "회원가입") -> Requirement:
    return Requirement(id=rid, feature=feature, condition="항상", action="동작 수행", expected_result="처리 완료",
                       original_text=text, source_location=f"slide {slide}")


def _doc(path: Path, slides: dict[int, str]) -> Path:
    path.write_text("\n".join(f"--- slide {n} ---\n{body}" for n, body in sorted(slides.items())), encoding="utf-8")
    return path


def _run(tmp_path, old: dict, new: dict, previous: list[Requirement], answers: dict[int, list[Requirement]]):
    """answers: 슬라이드 번호 → 그 슬라이드를 보냈을 때 AI 가 돌려줄 요구사항. 묶음이면 묶인 슬라이드 답을 합쳐 돌려준다."""
    sent: list[list[int]] = []

    def fake_extract(text, **kwargs):
        slides = [int(n) for n in re.findall(r"^--- slide (\d+) ---$", text, flags=re.M)]
        sent.append(slides)
        return [r for n in slides for r in answers.get(n, [])], []

    with patch("specpilot.requirements.incremental_extractor.extract_requirements", side_effect=fake_extract):
        result = incremental_extract_requirements(_doc(tmp_path / "old.txt", old), _doc(tmp_path / "new.txt", new), previous)
    return result, sent


OLD = {1: "로그인 화면 설명", 2: "비밀번호는 8자리 이상", 4: "삭제할 공지 설명"}
NEW = {1: "로그인 화면 설명", 2: "비밀번호는 12자리 이상으로 바꾼다", 3: "새 알림 화면을 추가한다"}
PREVIOUS = [_req("LOGIN-001", 1, "로그인한다", "로그인"), _req("SIGNUP-001", 2, "8자리 이상"), _req("NOTICE-001", 4, "삭제할 공지", "공지")]


def test_changed_requirement_keeps_its_id_and_other_slide_ids_are_reserved(tmp_path):
    changed = _req("SIGNUP-001", 2, "12자리 이상")
    changed.atomic_requirements = [AtomicRequirement(
        id="SIGNUP-001-A1", parent_requirement_id="SIGNUP-001", feature="비밀번호", condition="항상", action="검사",
        expected_result="통과", original_text="12자리 이상", source_location="slide 2")]
    result, _ = _run(tmp_path, OLD, NEW, PREVIOUS, {2: [changed], 3: [_req("LOGIN-001", 3, "새 알림")]})
    by_id = {r.id: r for r in result.requirements}
    assert list(by_id) == ["LOGIN-001", "SIGNUP-001", "LOGIN-001-INC-001"]   # 같은 슬라이드의 ID 는 그대로, 다른 슬라이드 ID 는 바꿈
    assert by_id["SIGNUP-001"].original_text == "12자리 이상"
    assert by_id["SIGNUP-001"].atomic_requirements[0].id == "SIGNUP-001-A1"
    assert any("LOGIN-001" in w for w in by_id["LOGIN-001-INC-001"].validation_warnings)
    assert result.removed_ids == ["SIGNUP-001", "NOTICE-001"] and result.deleted_ids == ["NOTICE-001"]
    assert changed.id == "SIGNUP-001"                                          # 입력은 바꾸지 않는다


def test_exact_identity_keeps_previous_requirement_even_if_id_changes(tmp_path):
    same = _req("RENAMED-900", 2, "8자리 이상")
    result, _ = _run(tmp_path, OLD, NEW, PREVIOUS, {2: [same]})
    assert [r.id for r in result.requirements] == ["LOGIN-001", "SIGNUP-001"]
    assert result.reused_ids == ["SIGNUP-001", "LOGIN-001"] and result.extracted_ids == []


def test_duplicate_new_ids_get_deterministic_suffixes(tmp_path):
    result, _ = _run(tmp_path, OLD, NEW, PREVIOUS, {2: [_req("LOGIN-001", 2, "새 내용")], 3: [_req("LOGIN-001", 3, "다른 새 내용")]})
    assert result.extracted_ids == ["LOGIN-001-INC-001", "LOGIN-001-INC-002"]


def test_retired_id_is_not_reused_for_different_requirement(tmp_path):
    result, _ = _run(tmp_path, OLD, NEW, PREVIOUS, {3: [_req("NOTICE-001", 3, "새 기능")]})
    assert result.extracted_ids == ["NOTICE-001-INC-001"]


# ---------------------------------------------------------------- 같은 화면 슬라이드 묶음
# 1쪽: LOGIN-001 표 (요구사항 2개) · 2쪽: LOGIN-001 화면 시안 (요구사항 없음) · 3쪽: LOGIN-002 표
SCREENS = {1: "LOGIN-001 로그인 표\n이메일 형식 체크\nGoogle 로그인", 2: "LOGIN-001 화면 시안\n이메일\nGoogle로 계속하기",
           3: "LOGIN-002 회원가입 표\n비밀번호 8자"}
SCREEN_REQS = [_req("LOGIN-001-1", 1, "이메일 형식 체크", "로그인"), _req("LOGIN-001-A", 1, "Google 로그인", "로그인"),
               _req("LOGIN-002-1", 3, "비밀번호 8자")]


def test_mockup_slide_change_reads_its_table_slide_and_makes_no_duplicates(tmp_path):
    new = {**SCREENS, 2: SCREENS[2] + "\nKakao로 계속하기"}
    # 표와 시안을 함께 보내면 AI 는 표 요구사항을 같은 ID 로(문장은 조금 다르게) 다시 내고, 시안에서 새로 생긴 버튼을 하나 더 낸다
    # 표 슬라이드 요구사항을 AI 가 다르게 뽑아도(같은 ID·다른 문장 / 다른 ID·다른 문장) 표 슬라이드는 그대로이므로 예전 것을 쓴다
    reworded = _req("LOGIN-001-1", 1, "이메일 형식을 체크한다", "로그인")
    renamed = _req("LOGIN-001-1-1", 1, "포커스 아웃 시 이메일 형식을 확인한다", "로그인")
    answers = {1: [reworded, renamed, _req("LOGIN-001-A", 1, "Google 로그인", "로그인")],
               2: [_req("LOGIN-001-K", 2, "Kakao로 계속하기", "로그인")]}
    result, sent = _run(tmp_path, SCREENS, new, SCREEN_REQS, answers)
    assert sent == [[1, 2]]                                                     # 시안만이 아니라 표 슬라이드와 함께, 한 번
    assert [r.id for r in result.requirements] == ["LOGIN-001-1", "LOGIN-001-A", "LOGIN-001-K", "LOGIN-002-1"]
    assert next(r for r in result.requirements if r.id == "LOGIN-001-1").original_text == "이메일 형식 체크"   # 바뀌지 않은 표 슬라이드는 예전 그대로
    assert result.extracted_ids == ["LOGIN-001-K"] and result.removed_ids == []
    assert next(r for r in result.requirements if r.id == "LOGIN-001-K").source_location == "slide 2"


def test_table_slide_change_does_not_pull_in_mockup_without_requirements(tmp_path):
    new = {**SCREENS, 1: SCREENS[1] + "\n네이버 로그인"}
    _, sent = _run(tmp_path, SCREENS, new, SCREEN_REQS, {1: SCREEN_REQS[:2]})
    assert sent == [[1]]                                                        # 시안 슬라이드에는 요구사항이 없어 함께 읽을 필요가 없다


def test_summary_slide_mentioning_many_screens_is_read_alone(tmp_path):
    old = {**SCREENS, 4: "목차"}
    new = {**SCREENS, 4: "목차\nLOGIN-001 로그인\nLOGIN-002 회원가입\nNOTICE-001 공지"}
    prev = SCREEN_REQS + [_req("NOTICE-001-1", 3, "공지")]
    prev[-1].source_location = "slide 3"
    _, sent = _run(tmp_path, old, new, prev, {})
    assert sent == [[4]]


def test_changed_slides_of_the_same_screen_are_extracted_together(tmp_path):
    new = {**SCREENS, 1: SCREENS[1] + "\n네이버 로그인", 2: SCREENS[2] + "\n네이버로 계속하기"}
    _, sent = _run(tmp_path, SCREENS, new, SCREEN_REQS, {1: SCREEN_REQS[:2]})
    assert sent == [[1, 2]]


def test_groups_preview_without_llm(tmp_path):
    new = {**SCREENS, 2: SCREENS[2] + "\nKakao로 계속하기"}
    diff = compare_document_files(_doc(tmp_path / "o.txt", SCREENS), _doc(tmp_path / "n.txt", new))
    groups = extraction_groups(diff, group_previous_requirements(diff, SCREEN_REQS))
    assert [([c.new.number for c in g.changed], [c.new.number for c in g.context]) for g in groups] == [([2], [1])]
