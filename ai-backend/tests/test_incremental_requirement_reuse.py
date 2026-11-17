# 김승철: 수정된 슬라이드 내 요구사항별 재사용 및 ID 유지 회귀 테스트
"""실제 API 호출 없이, 변경된 슬라이드 안에서 같은 요구사항을 재사용하는지 검증."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from specpilot.requirements.incremental_extractor import incremental_extract_requirements
from specpilot.schemas import Requirement


def make_req(rid: str, slide: int, text: str, *, rule: str = "") -> Requirement:
    return Requirement(
        id=rid,
        feature="로그인",
        condition="항상",
        action="입력값을 검사한다",
        expected_result="결과 표시",
        original_text=text,
        business_rules=[rule] if rule else [],
        source_location=f"slide {slide}",
    )


class PerRequirementReuseTests(unittest.TestCase):
    def test_modified_slide_keeps_unchanged_requirement_even_if_llm_id_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            old = Path(tmp) / "old.txt"
            new = Path(tmp) / "new.txt"
            old.write_text("--- slide 1 ---\n아이디를 입력한다\n비밀번호는 8자 이상", encoding="utf-8")
            new.write_text("--- slide 1 ---\n아이디를 입력한다\n비밀번호는 12자 이상", encoding="utf-8")
            previous = [
                make_req("LOGIN-001", 1, "아이디를 입력한다"),
                make_req("LOGIN-002", 1, "비밀번호는 8자 이상", rule="8자 이상"),
            ]

            def fake_extract(*args, **kwargs):
                return [
                    make_req("RENAMED-900", 1, "아이디를 입력한다"),
                    make_req("LOGIN-002", 1, "비밀번호는 12자 이상", rule="12자 이상"),
                ], []

            with patch("specpilot.requirements.incremental_extractor.extract_requirements", side_effect=fake_extract) as extract:
                result = incremental_extract_requirements(old, new, previous)
            self.assertEqual(extract.call_count, 1)
            self.assertEqual(result.reused_ids, ["LOGIN-001"])
            self.assertEqual(result.replaced_ids, ["LOGIN-002"])
            self.assertEqual(result.removed_ids, ["LOGIN-002"])
            self.assertEqual(result.extracted_ids, ["LOGIN-002"])                # 같은 슬라이드의 원래 ID 는 그대로 (바뀐 요구사항)
            self.assertEqual([r.id for r in result.requirements], ["LOGIN-001", "LOGIN-002"])
            self.assertEqual(previous[0].id, "LOGIN-001")

    def test_same_text_but_changed_business_rule_is_not_reused(self):
        with tempfile.TemporaryDirectory() as tmp:
            old = Path(tmp) / "old.txt"
            new = Path(tmp) / "new.txt"
            old.write_text("--- slide 1 ---\n8자리 비밀번호 정책", encoding="utf-8")
            new.write_text("--- slide 1 ---\n8자리 비밀번호 정책 수정", encoding="utf-8")
            previous = [make_req("REQ-001", 1, "비밀번호 조건", rule="8자리")]
            with patch("specpilot.requirements.incremental_extractor.extract_requirements", return_value=(
                [make_req("REQ-001", 1, "비밀번호 조건", rule="12자리")], []
            )):
                result = incremental_extract_requirements(old, new, previous)
            self.assertEqual(result.reused_ids, [])
            self.assertEqual(result.removed_ids, ["REQ-001"])
            self.assertEqual(result.extracted_ids, ["REQ-001"])                 # 다시 추출(바뀜), ID 는 그대로

    def test_ambiguous_duplicate_content_is_not_auto_matched(self):
        with tempfile.TemporaryDirectory() as tmp:
            old = Path(tmp) / "old.txt"
            new = Path(tmp) / "new.txt"
            old.write_text("--- slide 1 ---\nA 내용", encoding="utf-8")
            new.write_text("--- slide 1 ---\nA 내용 추가", encoding="utf-8")
            previous = [make_req("REQ-001", 1, "A"), make_req("REQ-002", 1, "A")]
            with patch("specpilot.requirements.incremental_extractor.extract_requirements", return_value=(
                [make_req("REQ-003", 1, "A")], []
            )):
                result = incremental_extract_requirements(old, new, previous)
            self.assertEqual(result.reused_ids, [])
            self.assertCountEqual(result.removed_ids, ["REQ-001", "REQ-002"])
            self.assertEqual(result.extracted_ids, ["REQ-003"])


if __name__ == "__main__":
    unittest.main()
