"""유빈 담당: 1단계 구현 체크리스트 품질 테스트."""
from __future__ import annotations

import pytest

import specpilot.requirements.checklist as checklist_module
from specpilot.requirements.checklist import ChecklistQualityError, make_checklist
from specpilot.schemas import Category, ChecklistItem, ChecklistItemList, Requirement


def _requirement() -> Requirement:
    return Requirement(
        id="NOTICE-001",
        feature="공지 등록",
        condition="공지 등록 시",
        action="입력값을 검사하고 공지를 저장한다",
        business_rules=["제목은 최대 50자까지 입력한다", "첨부파일은 최대 1개, 50MB 이하이다"],
        expected_result="제한을 만족한 공지만 저장한다",
        exception_cases=["제목 또는 첨부파일 제한을 초과하면 오류 메시지를 표시한다"],
        requirement_type="business_rule",
        original_text="제목은 최대 50자까지 입력할 수 있고 첨부파일은 1개, 50MB 이하만 등록할 수 있다.",
        original_language="ko",
        translated_text="제목은 최대 50자까지 입력할 수 있고 첨부파일은 1개, 50MB 이하만 등록할 수 있다.",
        source_document="한성대 specpilot 기획서.pdf",
        source_location="p.9",
    )


def _item(category: Category, description: str, keywords: list[str] | None = None) -> ChecklistItem:
    return ChecklistItem(
        id="temporary",
        requirement_id="temporary",
        category=category,
        description=description,
        keywords=keywords or [],
    )


def _mock_checklist_result(monkeypatch, items: list[ChecklistItem]) -> None:
    monkeypatch.setattr(
        checklist_module,
        "call_llm",
        lambda *_args, **_kwargs: (ChecklistItemList(items=items), None),
    )


def test_single_checklist_item_is_allowed(monkeypatch):
    _mock_checklist_result(monkeypatch, [_item(Category.LOGIC, "제목은 최대 50자까지 입력한다")])

    items, _ = make_checklist(_requirement())

    assert len(items) == 1
    assert items[0].id == "NOTICE-001-C1"
    assert items[0].keywords == []


def test_empty_checklist_is_rejected(monkeypatch):
    _mock_checklist_result(monkeypatch, [])

    with pytest.raises(ChecklistQualityError, match="0개"):
        make_checklist(_requirement())


def test_duplicate_descriptions_are_rejected(monkeypatch):
    _mock_checklist_result(
        monkeypatch,
        [
            _item(Category.LOGIC, "제목은 최대 50자까지 입력한다"),
            _item(Category.ERROR, " 제목은 최대 50자까지 입력한다 "),
        ],
    )

    with pytest.raises(ChecklistQualityError, match="중복"):
        make_checklist(_requirement())


def test_a_notice_rule_has_logic_and_error_items(monkeypatch):
    _mock_checklist_result(
        monkeypatch,
        [
            _item(Category.LOGIC, "첨부파일은 최대 1개이며 50MB 이하만 등록한다"),
            _item(Category.ERROR, "파일 개수 또는 크기 제한을 초과하면 오류 메시지를 표시한다"),
        ],
    )

    items, _ = make_checklist(_requirement())

    assert [item.category for item in items] == [Category.LOGIC, Category.ERROR]
    assert "50MB" in items[0].description
    assert "오류 메시지" in items[1].description
