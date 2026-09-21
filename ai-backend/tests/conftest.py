"""테스트 공통 설정.

fake_llm 픽스처가 Anthropic 클라이언트를 가짜로 바꿔 끼운다. 그래서 API 키 없이도
파이프라인·DB·API 전체를 돌려볼 수 있다. 가짜는 스키마 종류를 보고 그럴듯한 답을 만든다.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

BACKEND = Path(__file__).resolve().parents[1]
SAMPLE_SPEC = BACKEND / "sample" / "spec.md"
SAMPLE_CODE = BACKEND / "sample" / "app"


class FakeMessages:
    """client.messages.parse() 흉내. 호출 기록을 남기고 스키마별 가짜 응답을 돌려준다."""

    def __init__(self) -> None:
        self.calls: list[dict] = []

    truncate_next = False  # True 로 두면 다음 응답이 max_tokens 로 잘린 것처럼 동작

    @staticmethod
    def _requirement(
        requirement_id: str,
        feature: str,
        original_text: str,
        source_document: str,
        source_location: str,
        *,
        condition: str = "항상",
        action: str = "요구사항을 처리한다",
        business_rules: list[str] | None = None,
        expected_result: str = "요구사항 결과를 제공한다",
        exception_cases: list[str] | None = None,
        requirement_type: str = "functional",
    ) -> dict:
        """LLM 이 실제로 내는 평면 초안(RequirementDraft) 형식. source_document 는 서버가 붙인다."""
        return {
            "id": requirement_id,
            "feature": feature,
            "condition": condition,
            "action": action,
            "business_rules": business_rules or [],
            "expected_result": expected_result,
            "exception_cases": exception_cases or [],
            "requirement_type": requirement_type,
            "original_language": "ko",
            "original_text": original_text,
            "translated_text": "",
            "source_location": source_location,
            "uncertainty_status": "CLEAR",
            "uncertainty_reason": "",
            "clarification_questions": [],
        }

    def create(self, *, model, max_tokens, system, messages, output_config, **kwargs):
        user_text = "\n".join(b["text"] for b in messages[0]["content"])
        cached = any("cache_control" in b for b in messages[0]["content"])
        schema_name = output_config["format"]["schema"]["title"]
        effort = output_config.get("effort")
        self.calls.append({"model": model, "schema": schema_name, "cached": cached, "effort": effort, "kwargs": kwargs, "text": user_text})
        if self.truncate_next:
            self.truncate_next = False
            return SimpleNamespace(
                stop_reason="max_tokens",
                content=[SimpleNamespace(type="text", text='{"requirements":[{"id":"RE')],
                usage=SimpleNamespace(input_tokens=100, output_tokens=max_tokens, cache_read_input_tokens=0, cache_creation_input_tokens=0),
            )
        data = self._answer(schema_name, user_text)
        return SimpleNamespace(
            stop_reason="end_turn",
            content=[SimpleNamespace(type="thinking", thinking="..."), SimpleNamespace(type="text", text=json.dumps(data, ensure_ascii=False))],
            usage=SimpleNamespace(
                input_tokens=1200,
                output_tokens=150,
                cache_read_input_tokens=1000 if cached and len(self.calls) > 1 else 0,
                cache_creation_input_tokens=1000 if cached and len(self.calls) == 1 else 0,
            ),
        )

    def _answer(self, schema: str, text: str) -> dict:
        if schema == "RequirementDraftList":
            source_match = re.search(r"\[원본 문서: (.+?)\]", text)
            source_document = source_match.group(1) if source_match else "입력 문서"
            page_match = re.search(r"--- page (\d+) ---", text)
            source_location = f"p.{page_match.group(1)}" if page_match else "문서 내 위치 확인 필요"

            # 유빈 1단계: 기업 기획서의 실제 조건·오류 메시지 보존 테스트용 응답
            if "이메일 형식이 올바르지 않습니다" in text:
                return {
                    "requirements": [
                        self._requirement(
                            "LOGIN-001-EMAIL",
                            "로그인 이메일 검증",
                            "이메일 형식이 올바르지 않습니다.",
                            source_document,
                            source_location,
                            condition="로그인 이메일 입력 시",
                            action="이메일 형식을 검사한다",
                            business_rules=["올바른 이메일 형식만 입력한다"],
                            expected_result="유효한 이메일만 로그인 요청에 사용한다",
                            exception_cases=["이메일 형식이 올바르지 않으면 오류 메시지를 표시한다"],
                            requirement_type="exception",
                        )
                    ]
                }

            if "제목은 최대 50자" in text:
                return {
                    "requirements": [
                        self._requirement(
                            "NOTICE-001-TITLE",
                            "공지 제목 입력",
                            "제목은 최대 50자까지 입력할 수 있다.",
                            source_document,
                            source_location,
                            condition="공지 등록 시",
                            action="제목 길이를 검사한다",
                            business_rules=["제목은 최대 50자까지 입력한다"],
                            expected_result="50자 이하 제목만 저장한다",
                            exception_cases=["50자를 초과하면 오류 메시지를 표시한다"],
                            requirement_type="ui",
                        ),
                        self._requirement(
                            "NOTICE-001-DATE",
                            "공지 기간 입력",
                            "종료 날짜는 시작 날짜보다 빠를 수 없다.",
                            source_document,
                            source_location,
                            condition="시작·종료 날짜 입력 시",
                            action="날짜 순서를 검사한다",
                            business_rules=["종료 날짜는 시작 날짜와 같거나 늦어야 한다"],
                            expected_result="유효한 기간만 저장한다",
                            exception_cases=["종료 날짜가 빠르면 오류 메시지를 표시한다"],
                            requirement_type="business_rule",
                        ),
                        self._requirement(
                            "NOTICE-001-FILE",
                            "첨부파일 등록",
                            "첨부파일은 1개, 50MB 이하만 등록할 수 있다.",
                            source_document,
                            source_location,
                            condition="첨부파일 추가 시",
                            action="파일 개수와 크기를 검사한다",
                            business_rules=["첨부파일은 최대 1개이다", "첨부파일 크기는 50MB 이하이다"],
                            expected_result="제한을 만족하는 파일만 첨부한다",
                            exception_cases=["파일 개수 또는 크기 제한을 초과하면 오류 메시지를 표시한다"],
                            requirement_type="business_rule",
                        ),
                        self._requirement(
                            "NOTICE-001-CONTENT",
                            "공지 본문 입력",
                            "본문은 최대 2,000자까지 입력할 수 있다.",
                            source_document,
                            source_location,
                            condition="공지 본문 입력 시",
                            action="본문 길이를 검사한다",
                            business_rules=["본문은 최대 2,000자까지 입력한다"],
                            expected_result="2,000자 이하 본문만 저장한다",
                            exception_cases=["2,000자를 초과하면 오류 메시지를 표시한다"],
                            requirement_type="ui",
                        ),
                    ]
                }

            if "8자" in text and "특수문자" in text:
                return {
                    "requirements": [
                        self._requirement(
                            "SIGNUP-001-PASSWORD",
                            "비밀번호 설정",
                            "비밀번호는 8자 이상이며 영문, 숫자, 특수문자를 포함해야 한다.",
                            source_document,
                            source_location,
                            condition="회원가입 비밀번호 입력 시",
                            action="비밀번호 형식을 검사한다",
                            business_rules=["비밀번호는 8자 이상이다", "영문, 숫자, 특수문자를 모두 포함한다"],
                            expected_result="조건을 충족한 비밀번호만 등록한다",
                            exception_cases=["조건을 충족하지 않으면 오류 메시지를 표시한다"],
                            requirement_type="business_rule",
                        )
                    ]
                }

            reqs = []
            for m in re.finditer(r"- (REQ-\d{3}): (.+)", text):
                reqs.append(
                    self._requirement(
                        m.group(1), m.group(2)[:12], m.group(2), source_document, source_location, condition="c", action="a", expected_result="e"
                    )
                )
            return {"requirements": reqs}
        if schema == "ChecklistItemList":
            req = json.loads(text.split("요구사항:\n", 1)[1])
            rid = req["id"]
            # 유빈 1단계의 A p.9 규칙은 LOGIC과 ERROR 항목을 실제 문구로 보존한다.
            if rid.startswith("NOTICE-001"):
                rules = req.get("business_rules", [])
                exceptions = req.get("exception_cases", [])
                return {
                    "items": [
                        {"id": f"{rid}-C1", "requirement_id": rid, "category": "LOGIC", "description": rules[0], "keywords": []},
                        {"id": f"{rid}-C2", "requirement_id": rid, "category": "ERROR", "description": exceptions[0], "keywords": []},
                    ]
                }
            kw = {
                "REQ-004": ["fail_count", "MAX_LOGIN_FAILURES", "locked"],
                "REQ-006": ["unlock", "admin"],
                "REQ-007": ["change_password", "password"],
            }.get(rid, ["login", "password"])
            return {
                "items": [
                    {"id": f"{rid}-C1", "requirement_id": rid, "category": "logic", "description": f"{rid} 핵심 조건", "keywords": kw},
                    {"id": f"{rid}-C2", "requirement_id": rid, "category": "ERROR", "description": f"{rid} 오류 처리", "keywords": kw},
                ]
            }
        if schema == "Verification":
            item = json.loads(text.split("확인할 항목:\n", 1)[1])
            rid = item["requirement_id"]
            if rid == "REQ-004":
                return {
                    "checklist_item_id": item["id"],
                    "status": "불일치",
                    "evidence": [
                        {"file": "auth_service.py", "start_line": 9, "end_line": 9, "note": "상수"},
                        {"file": "auth_service.py", "start_line": 61, "end_line": 62, "note": "잠금"},
                    ],
                    "reason": "MAX_LOGIN_FAILURES = 10",
                    "confidence": "HIGH",
                }
            if rid == "REQ-006":
                return {"checklist_item_id": item["id"], "status": "미구현 후보", "evidence": [], "reason": "없음", "confidence": "medium"}
            if rid == "REQ-007":
                # 일부러 보여주지 않은 줄을 인용 -> grounding 이 걸러야 함
                return {
                    "checklist_item_id": item["id"],
                    "status": "부분구현",
                    "evidence": [{"file": "auth_service.py", "start_line": 900, "end_line": 910, "note": "?"}],
                    "reason": "길이만 검사",
                    "confidence": "medium",
                }
            return {
                "checklist_item_id": item["id"],
                "status": "구현",
                "evidence": [{"file": "sample/app/auth_service.py", "start_line": 52, "end_line": 55, "note": "ok"}],
                "reason": "ok",
                "confidence": "high",
            }
        if schema == "TestCaseList":
            m = re.search(r"테스트 ID 는 (TC-\d{3})-1", text)
            prefix = m.group(1) if m else "TC-000"
            return {
                "test_cases": [
                    {
                        "id": f"{prefix}-1",
                        "requirement_id": "x",
                        "title": "정상",
                        "precondition": "-",
                        "steps": "-",
                        "input": "정상 입력",
                        "expected": "성공",
                        "note": "",
                    }
                ]
            }
        raise AssertionError(f"알 수 없는 스키마: {schema}")


@pytest.fixture
def fake_llm(monkeypatch):
    fake = SimpleNamespace(messages=FakeMessages())
    import specpilot.llm.client as client_module

    monkeypatch.setattr(client_module, "_get_client", lambda: fake)
    return fake.messages


@pytest.fixture
def sample_paths():
    return SAMPLE_SPEC, SAMPLE_CODE
