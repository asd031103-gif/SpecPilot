"""테스트 공통 설정.

fake_llm 픽스처가 Anthropic 클라이언트를 가짜로 바꿔 끼운다. 그래서 API 키 없이도
파이프라인·DB·API 전체를 돌려볼 수 있다. 가짜는 스키마 종류를 보고 그럴듯한 답을 만든다.

파이프라인 테스트는 실제 ThinkTree 데이터를 쓴다 (git 에 없으므로 직접 넣는다):
  backend/data/thinktree/projects/specpilot        Spring 코드
  backend/data/thinktree/projects/specpilot-react  React 코드
  backend/output/result.json                       기획서 ver0.2 에서 뽑은 요구사항·체크리스트
없으면 thinktree 픽스처를 쓰는 테스트는 건너뛴다.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

BACKEND = Path(__file__).resolve().parents[1]
THINKTREE_SPRING = BACKEND / "data" / "thinktree" / "projects" / "specpilot"
THINKTREE_REACT = BACKEND / "data" / "thinktree" / "projects" / "specpilot-react"
THINKTREE_RESULT = BACKEND / "output" / "result.json"

# 가짜 화면 선택: 요구사항 글에 이 단어가 있으면 이 경로의 화면을 고른다 (앞에서부터 확인)
FAKE_SCREEN_RULES = [
    (("중복", "가입"), "/signup"),
    (("표시건수", "공지"), "/notices"),
    (("새 비밀번호", "마이페이지"), "/mypage"),
    (("로그인", "이메일"), "/login"),
]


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
            "screen": "",
            "uncertainty_status": "CLEAR",
            "uncertainty_reason": "",
            "clarification_questions": [],
        }

    def create(self, *, model, max_tokens, system, messages, output_config, **kwargs):
        user_text = "\n".join(b["text"] for b in messages[0]["content"])
        cached = any("cache_control" in b for b in messages[0]["content"])
        schema_name = output_config["format"]["schema"]["title"]
        effort = output_config.get("effort")
        system_cached = any("cache_control" in b for b in system)
        self.calls.append({"model": model, "schema": schema_name, "cached": cached, "system_cached": system_cached,
                           "effort": effort, "kwargs": kwargs, "text": user_text})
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

    @staticmethod
    def _verification(item: dict) -> dict:
        rid = item["requirement_id"]
        if rid in ("LOGIN-002-C", "REQ-001"):
            return {
                "checklist_item_id": item["id"],
                "status": "불일치",
                "evidence": [{"file": "src/main/java/kr/co/thinktree/hansunguv/service/MemberService.java",
                              "start_line": 54, "end_line": 56, "note": "이미 등록된 이메일입니다."}],
                "reason": "메시지 문구가 기획서와 다르다",
                "confidence": "HIGH",
            }
        if rid == "NOTICE-001-2-1":
            return {
                "checklist_item_id": item["id"],
                "status": "구현",
                "evidence": [{"file": "notice-list.js", "start_line": 19, "end_line": 21, "note": "25, [25, 50, 100]"}],
                "reason": "표시건수 선택",
                "confidence": "high",
            }
        if rid == "MYPAGE-001-11":
            # 일부러 보여주지 않은 줄을 인용 -> grounding 이 걸러야 함
            return {
                "checklist_item_id": item["id"],
                "status": "부분구현",
                "evidence": [{"file": "MemberService.java", "start_line": 900, "end_line": 910, "note": "?"}],
                "reason": "메시지 다름",
                "confidence": "medium",
            }
        return {"checklist_item_id": item["id"], "status": "미구현 후보", "evidence": [], "reason": "없음", "confidence": "medium"}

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
            pages = [(p.start(), p.group(1)) for p in re.finditer(r"--- page (\d+) ---", text)]
            for m in re.finditer(r"- (REQ-\d{3}): (.+)", text):
                # 요구사항마다 바로 앞의 페이지 표식을 출처로 (실제 추출처럼 여러 페이지가 한 번에 와도 페이지가 맞게)
                before = [n for pos, n in pages if pos < m.start()]
                location = f"p.{before[-1]}" if before else source_location
                reqs.append(
                    self._requirement(
                        m.group(1), m.group(2)[:12], m.group(2), source_document, location, condition="c", action="a", expected_result="e"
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
        if schema in ("NodeSummaryList", "ScreenSummaryList"):
            keys = re.findall(r"^\[([NS]\d+)\]", text, flags=re.M)
            return {"summaries": [{"key": k, "summary": f"{k} 요약"} for k in keys]}
        if schema == "ScreenSelection":
            req_text = text.split("요구사항:\n", 1)[1]
            routes = {k: [r.strip() for r in rs.split(",")] for k, rs in re.findall(r"^\[(S\d+)\] 경로: ([^|]+)\|", text, flags=re.M)}
            for words, route in FAKE_SCREEN_RULES:
                if any(w in req_text for w in words):
                    return {"screens": [{"key": k, "reason": f"{route} 화면"} for k, rs in routes.items() if route in rs][:1]}
            return {"screens": []}
        if schema == "ComponentSelection":
            keys = re.findall(r"^\[(C\d+)\]", text, flags=re.M)
            return {"components": [{"key": k, "reason": "관련"} for k in keys]}
        if schema == "VerificationList":
            items = json.loads(text.split("항목마다 판정 하나씩):\n", 1)[1])
            return {"verifications": [self._verification(item) for item in items]}
        if schema == "FixSuggestion":
            # 보여준 첫 조각의 첫 줄을 바꾸고, 보여주지 않은 줄(9999)을 가리키는 수정안 하나를 섞는다 (버려져야 함)
            m = re.search(r"^### 파일: (\S+)  \[.*?\]  lines (\d+)-(\d+)", text, flags=re.M)
            file, start = m.group(1), int(m.group(2))
            return {"summary": "문구를 기획서대로 바꾼다", "hunks": [
                {"file": file, "start_line": start, "end_line": start, "new_text": "// fixed"},
                {"file": file, "start_line": 9999, "end_line": 9999, "new_text": "// outside"},
            ]}
        if schema == "TestCaseList":
            m = re.search(r"테스트 ID 는 (TC-\d{3})-1", text)
            prefix = m.group(1) if m else "TC-000"
            # 체크리스트 항목마다 테스트 하나 (빠진 항목이 있으면 생성기가 다시 요청하므로 모두 덮는다)
            m = re.search(r"체크리스트:\n(.*?)\n\n", text, flags=re.S)
            item_ids = [it["id"] for it in json.loads(m.group(1))] if m else [""]
            return {
                "test_cases": [
                    {
                        "id": f"{prefix}-{n}",
                        "requirement_id": "x",
                        "checklist_item_id": item_id,
                        "test_type": "정상",
                        "perspective": "정상 입력",
                        "title": "정상",
                        "precondition": "-",
                        "steps": "-",
                        "input": "정상 입력",
                        "expected": "성공",
                        "note": "",
                        "spec_question": "",
                        "review_memo": "",
                    }
                    for n, item_id in enumerate(item_ids, start=1)
                ]
            }
        if schema == "DiffTestResult":   # 0.3.16 2층: 가짜는 테스트 없이 건너뜀만
            return {"test_cases": [], "skipped": []}
        raise AssertionError(f"알 수 없는 스키마: {schema}")


class FakeBatches:
    """client.messages.batches 흉내. 제출하면 바로 끝난 것으로 보고, 요청마다 FakeMessages.create 로 답한다."""

    def __init__(self, messages: FakeMessages) -> None:
        self.messages = messages
        self.submitted: list[list[dict]] = []
        self.fail_ids: set[str] = set()   # 여기 넣은 custom_id 는 errored 로 돌려준다
        self.fail_first_of: str | None = None   # 이 스키마(응답 모델 이름)의 첫 요청을 errored 로 돌려준다

    def create(self, *, requests):
        self.submitted.append(requests)
        if self.fail_first_of:
            for req in requests:
                if self.fail_first_of in str(req["params"]["output_config"]):
                    self.fail_ids.add(req["custom_id"])
                    self.fail_first_of = None
                    break
        return SimpleNamespace(id=f"batch-{len(self.submitted)}", processing_status="ended",
                               request_counts=SimpleNamespace(processing=0))

    def retrieve(self, batch_id):
        return SimpleNamespace(id=batch_id, processing_status="ended", request_counts=SimpleNamespace(processing=0))

    def results(self, batch_id):
        requests = self.submitted[int(batch_id.split("-")[1]) - 1]
        for req in reversed(requests):   # 실제 API 처럼 순서를 보장하지 않는다
            if req["custom_id"] in self.fail_ids:
                yield SimpleNamespace(custom_id=req["custom_id"], result=SimpleNamespace(type="errored"))
                continue
            message = self.messages.create(**req["params"])
            yield SimpleNamespace(custom_id=req["custom_id"], result=SimpleNamespace(type="succeeded", message=message))


@pytest.fixture(autouse=True)
def isolated_result_cache(monkeypatch, tmp_path):
    """응답 재사용 캐시를 테스트마다 빈 임시 폴더로. (안 그러면 앞 테스트의 응답이 다음 테스트에 섞인다)"""
    from specpilot import config

    monkeypatch.setattr(config, "RESULT_CACHE_DIR", tmp_path / "llm_cache")
    from specpilot.llm import batching
    monkeypatch.setattr(batching, "IDLE_SECONDS", 0.2)    # 반값 분석: 테스트에서는 모으는 시간을 짧게
    monkeypatch.setattr(batching, "POLL_SECONDS", 0.01)
    return tmp_path / "llm_cache"


@pytest.fixture
def fake_llm(monkeypatch):
    messages = FakeMessages()
    fake = SimpleNamespace(messages=messages)
    messages.batches = FakeBatches(messages)
    import specpilot.llm.client as client_module

    monkeypatch.setattr(client_module, "_get_client", lambda: fake)
    return fake.messages


@pytest.fixture
def thinktree():
    """(Spring 코드, React 코드, result.json). 없으면 무엇을 넣어야 하는지 알려 주고 건너뛴다."""
    missing = [p for p in (THINKTREE_SPRING, THINKTREE_REACT, THINKTREE_RESULT) if not p.exists()]
    if missing:
        pytest.skip("ThinkTree 데이터가 없습니다. 다음을 넣고 다시 실행하세요: " + ", ".join(str(m.relative_to(BACKEND)) for m in missing))
    return THINKTREE_SPRING, THINKTREE_REACT, THINKTREE_RESULT


# 1단계(추출·체크리스트) 테스트용 기획서 문장. 가짜 LLM 은 "- REQ-001: ..." 줄을 요구사항 하나로 뽑는다.
STAGE1_SPEC = """# 회원 로그인 기능 기획서 (테스트용)

## 1. 로그인

- REQ-001: 사용자는 아이디와 비밀번호를 입력하여 로그인한다. 아이디가 존재하고 비밀번호가 일치하면 로그인에 성공한다.
- REQ-002: 아이디가 존재하지 않거나 비밀번호가 일치하지 않으면 "아이디 또는 비밀번호가 올바르지 않습니다" 메시지를 반환한다.
- REQ-003: 로그인에 성공하면 해당 계정의 로그인 실패 횟수를 0으로 초기화한다.

## 2. 계정 잠금

- REQ-004: 비밀번호를 5회 연속 잘못 입력하면 계정을 잠금 상태로 변경한다.
- REQ-005: 잠금 상태인 계정으로 로그인을 시도하면 "계정이 잠겨 있습니다" 메시지를 반환한다.
- REQ-006: 관리자는 잠긴 계정의 잠금을 해제할 수 있으며, 해제 시 로그인 실패 횟수도 0으로 초기화한다.

## 3. 비밀번호 정책

- REQ-007: 비밀번호는 8자 이상이어야 하며 영문과 숫자를 모두 포함해야 한다.
"""


@pytest.fixture
def ai_checklist(monkeypatch):
    """체크리스트를 예전처럼 AI(make_checklist)로 만든다. 기본은 프로그램(rule)이라, AI 체크리스트 동작을 보는 테스트만 켠다."""
    from specpilot import config
    monkeypatch.setattr(config, "CHECKLIST_MODE", "ai")


@pytest.fixture
def stage1_spec(tmp_path):
    """1단계 테스트용 기획서 파일 (요구사항 7개)."""
    path = tmp_path / "spec.md"
    path.write_text(STAGE1_SPEC, encoding="utf-8")
    return path


@pytest.fixture(autouse=True)
def _codemap_dir(tmp_path, monkeypatch):
    """테스트가 만드는 코드 지도는 임시 폴더에 저장한다 (output/codemap 을 건드리지 않게)."""
    import specpilot.codemap.build as build_module

    monkeypatch.setattr(build_module, "CODEMAP_DIR", tmp_path / "codemap")
