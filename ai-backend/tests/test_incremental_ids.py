# 김승철: 증분 요구사항 추출 시 ID 충돌 방지 및 원자 요구사항 참조 검증
"""API 호출 없이 ID 충돌 해소 로직을 단위 테스트한다.

실행: ai-backend 폴더에서 python -m unittest discover -s tests -p test_incremental_ids.py -v
"""
from __future__ import annotations

import unittest

from specpilot.documents.document_diff import DocumentDiff, DocumentUnit, UnitChange
from specpilot.requirements.incremental_extractor import (
    _resolve_new_ids,
    group_previous_requirements,
)
from specpilot.schemas import AtomicRequirement, Requirement


def _unit(number: int) -> DocumentUnit:
    return DocumentUnit("slide", number, f"--- slide {number} ---\n테스트", "테스트")


def _requirement(rid: str, slide: int, text: str, feature: str = "회원가입") -> Requirement:
    return Requirement(
        id=rid,
        feature=feature,
        condition="항상",
        action="동작 수행",
        expected_result="처리 완료",
        original_text=text,
        source_location=f"slide {slide}",
    )


class IncrementalIdTests(unittest.TestCase):
    def setUp(self):
        self.previous = [
            _requirement("LOGIN-001", 1, "로그인한다", "로그인"),
            _requirement("SIGNUP-001", 2, "8자리 이상"),
            _requirement("NOTICE-001", 4, "삭제할 공지", "공지"),
        ]
        self.diff = DocumentDiff([
            UnitChange("unchanged", _unit(1), _unit(1), 1.0),
            UnitChange("modified", _unit(2), _unit(2), 0.9),
            UnitChange("added", None, _unit(3), 0.0),
            UnitChange("deleted", _unit(4), None, 0.0),
        ])
        self.previous_by_unit = group_previous_requirements(self.diff, self.previous)

    def _resolve(self, modified, added):
        return _resolve_new_ids(
            self.diff,
            self.previous_by_unit,
            {("slide", 2): (modified, []), ("slide", 3): (added, [])},
            self.previous,
        )

    def test_existing_ids_reserved_and_atomic_parent_updated(self):
        changed = _requirement("SIGNUP-001", 2, "12자리 이상")
        changed.atomic_requirements = [AtomicRequirement(
            id="SIGNUP-001-A1",
            parent_requirement_id="SIGNUP-001",
            feature="비밀번호",
            condition="항상",
            action="검사",
            expected_result="통과",
            original_text="12자리 이상",
            source_location="slide 2",
        )]
        added = _requirement("LOGIN-001", 3, "새 알림")
        resolved = self._resolve([changed], [added])
        first = resolved[("slide", 2)][0]
        second = resolved[("slide", 3)][0]
        self.assertEqual(first.id, "SIGNUP-001-INC-001")
        self.assertEqual(first.atomic_requirements[0].parent_requirement_id, first.id)
        self.assertEqual(first.atomic_requirements[0].id, "SIGNUP-001-INC-001-A1")
        self.assertEqual(second.id, "LOGIN-001-INC-001")
        self.assertEqual(changed.id, "SIGNUP-001")  # 입력 불변
        self.assertEqual(changed.atomic_requirements[0].id, "SIGNUP-001-A1")

    def test_exact_identity_can_preserve_previous_id(self):
        same = _requirement("SIGNUP-001", 2, "8자리 이상")
        resolved = self._resolve([same], [])
        self.assertEqual(resolved[("slide", 2)][0].id, "SIGNUP-001")

    def test_duplicate_new_ids_get_deterministic_suffixes(self):
        duplicate = _requirement("LOGIN-001", 2, "새 내용")
        second = _requirement("LOGIN-001", 3, "다른 새 내용")
        resolved = self._resolve([duplicate], [second])
        self.assertEqual(resolved[("slide", 2)][0].id, "LOGIN-001-INC-001")
        self.assertEqual(resolved[("slide", 3)][0].id, "LOGIN-001-INC-002")

    def test_retired_id_is_not_reused_for_different_requirement(self):
        added = _requirement("NOTICE-001", 3, "새 기능")
        resolved = self._resolve([], [added])
        self.assertEqual(resolved[("slide", 3)][0].id, "NOTICE-001-INC-001")


if __name__ == "__main__":
    unittest.main()
