"""0.3.6 테스트 케이스 후처리·품질 점검 (LLM 호출 없음)."""
from __future__ import annotations

from specpilot.schemas import ChecklistItem, TestCase, TestCaseDraft, Verification
from specpilot.testgen.quality import (
    LOW_CONFIDENCE_NOTE,
    NOT_IMPLEMENTED_NOTE,
    SCREEN_LEVEL_PERSPECTIVES,
    attach_verdicts,
    postprocess,
    quality_report,
)


def _item(i: str) -> ChecklistItem:
    return ChecklistItem(id=i, requirement_id="R-1", category="LOGIC", description="d", keywords=[])


def _ver(i: str, status: str, conf: str = "high", reason: str = "[판정 대상 화면: a] 코드에 없음") -> Verification:
    return Verification(checklist_item_id=i, status=status, evidence=[], reason=reason, confidence=conf)


def _draft(i: int, item: str, ttype: str = "정상", inp: str = "x", exp: str = "y", q: str = "") -> TestCaseDraft:
    return TestCaseDraft(id=f"TC-R-1-{i}", requirement_id="R-1", checklist_item_id=item, test_type=ttype, title="t",
                         precondition="-", steps="-", input=inp, expected=exp, spec_question=q, perspective="정상 입력")


def test_note_follows_verdict_and_duplicates_dropped():
    items = [_item("R-1-C1"), _item("R-1-C2"), _item("R-1-C3")]
    vers = [_ver("R-1-C1", "구현"), _ver("R-1-C2", "미구현 후보"), _ver("R-1-C3", "불일치", conf="low")]
    drafts = [
        _draft(1, "R-1-C1"),                                                # 구현 -> 비고 없음
        _draft(2, "R-1-C1"),                                                # 1 과 같은 입력·기대 -> 중복 제거
        _draft(3, "R-1-C2", inp="a"),                                       # 미구현 -> '구현 없음' + 이유 (코드가 붙임)
        _draft(4, "R-1-C3", ttype="에러", inp="b", exp="오류 메시지 표시"),  # 불일치 + 확신도 low
        _draft(5, "R-1-C9", ttype="기획확인", inp="c", q="자릿수는?"),      # 없는 항목 ID
    ]
    tests, stats = postprocess(drafts, "R-1", items, vers)
    assert [t.checklist_item_id for t in tests] == ["R-1-C1", "R-1-C2", "R-1-C3", ""]
    assert tests[0].note == "" and tests[0].review_memo == "" and tests[0].verdict == "구현"
    assert tests[1].note.startswith(NOT_IMPLEMENTED_NOTE) and "코드에 없음" in tests[1].note and "판정 대상 화면" not in tests[1].note
    assert tests[2].test_type == "오류" and tests[2].note.startswith("판정 불일치") and tests[2].note.endswith(LOW_CONFIDENCE_NOTE)
    assert tests[3].test_type == "기획확인" and tests[3].spec_question == "자릿수는?" and tests[3].note == ""   # 0.3.13: LLM 비고는 쓰지 않는다
    assert stats["중복 제거"] == 1 and stats["판정 비고 붙임"] == 2
    assert stats["항목 연결 실패"] == 1


def test_0313_verdict_attached_by_code_and_refreshed_after_reverify():
    """0.3.13: 판정 없이 만든 테스트에 판정·비고를 코드가 붙이고, 다시 판정하면 테스트를 다시 만들지 않아도 따라간다."""
    tests, _ = postprocess([_draft(1, "R-1-C1")], "R-1", [_item("R-1-C1")], [])   # 판정 전 생성
    assert tests[0].verdict == "" and tests[0].note == ""
    attach_verdicts(tests, [_ver("R-1-C1", "미구현 후보")])
    assert tests[0].verdict == "미구현 후보" and tests[0].note.startswith(NOT_IMPLEMENTED_NOTE)
    attach_verdicts(tests, [_ver("R-1-C1", "구현")])                               # 다시 판정 -> 구현
    assert tests[0].verdict == "구현" and tests[0].note == ""


def test_0313_generator_does_not_send_verdicts(monkeypatch):
    from specpilot.llm.usage import UsageRecord
    from specpilot.schemas import Requirement, TestCaseList
    from specpilot.testgen import generator

    sent: list[str] = []

    def fake_call(stage, blocks, schema):
        sent.extend(blocks)
        return TestCaseList(test_cases=[_draft(1, "R-1-C1")]), UsageRecord(stage=stage, model="m")

    monkeypatch.setattr(generator, "call_llm", fake_call)
    req = Requirement(id="R-1", feature="f", condition="", action="a", expected_result="e", original_text="원문")
    tests, _ = generator.generate_tests(req, [_item("R-1-C1")], [_ver("R-1-C1", "불일치", reason="코드는 30자 제한")])
    checklist_part = sent[0].split("체크리스트:")[1]
    assert "코드는 30자" not in sent[0] and "불일치" not in sent[0] and '"status"' not in checklist_part
    assert tests[0].verdict == "불일치" and "코드는 30자" in tests[0].note


def test_spec_question_cleared_for_non_spec_types():
    tests, _ = postprocess([_draft(1, "R-1-C1", q="물어볼 것")], "R-1", [_item("R-1-C1")], [_ver("R-1-C1", "구현")])
    assert tests[0].spec_question == ""


def test_old_result_loads_and_report_runs():
    old = {"id": "TC-1", "requirement_id": "R-1", "title": "오류 케이스", "precondition": "-", "steps": "-",
           "input": "50자 길이의 문자열", "expected": "정상적으로 처리된다", "note": "다를 수 있음"}
    assert TestCase(**old).test_type == ""   # 0.3.5 result.json 을 그대로 읽는다
    result = {
        "test_cases": [old, dict(old, id="TC-2")],
        "checklist": [{"id": "R-1-C1", "requirement_id": "R-1"}],
        "verifications": [{"checklist_item_id": "R-1-C1", "status": "구현"}],
        "requirement_statuses": [{"requirement_id": "R-1", "spec_review": "기준 없음"}],
    }
    r = quality_report(result)
    assert r["중복(같은 입력+기대)"] == 1 and r["모호한 기대 결과"] == 2 and r["설명형 입력값"] == 2
    assert r["판정과 모순된 비고"] == 2 and r["그중 기획확인 테스트 있음"] == 0
    assert r["오류 케이스 표시 불일치(제목에 '오류', 기대는 정상)"] == 2


def test_excel_row_traces_spec_location_and_evidence():
    """테스트 사양서 한 줄에서 기획서 위치 → 확인 항목 → 현재 판정 → 근거 코드를 따라갈 수 있다 (0.3.6)."""
    from specpilot.export.excel import build_workbook, tc_evidence
    from specpilot.pipeline.runner import RunResult
    from specpilot.schemas import Evidence, Requirement

    req = Requirement.model_construct(id="R-1", feature="f", original_text="원문", source_location="slide 3")
    items = [_item("R-1-C1"), _item("R-1-C2")]
    ev = Evidence(file="src/main/resources/templates/auth/login.html", start_line=22, end_line=25, note="n")
    vers = [Verification(checklist_item_id="R-1-C1", status="불일치", evidence=[ev], reason="r", confidence="high"),
            _ver("R-1-C2", "구현")]
    tests, _ = postprocess([_draft(1, "R-1-C1"), _draft(2, "", inp="z")], "R-1", items, vers)
    old = TestCase(id="TC-OLD", requirement_id="R-1", title="t", precondition="-", steps="-", input="i", expected="e", note="")
    result = RunResult(requirements=[req], checklist=items, verifications=vers, test_cases=tests + [old])

    ev_map = tc_evidence(result)
    assert ev_map[tests[0].id] == "auth/login.html:22-25"
    assert ev_map["TC-OLD"] == "(요구사항 전체) auth/login.html:22-25"   # 확인 항목 없는 예전 결과
    ws = build_workbook(result)["테스트 사양서"]
    header = [c.value for c in ws[1]]
    row = dict(zip(header, [c.value for c in ws[2]]))
    assert row["기획서 위치"] == "slide 3" and row["확인 항목 ID"] == "R-1-C1"
    assert row["현재 판정"] == "불일치" and row["근거 코드"] == "auth/login.html:22-25"


def test_037_near_duplicates_type_fix_item_guess_and_cap():
    """0.3.7: 표현만 다른 중복·같은 질문 제거, 오류→정상 정정, 틀린 항목 ID 추정, 요구사항당 5개 상한 (항목 커버리지는 지킨다)."""
    items = [ChecklistItem(id=f"R-1-C{i}", requirement_id="R-1", category="LOGIC", description=d, keywords=[])
             for i, d in enumerate(["비밀번호 8자리 이상 검증", "눈 아이콘 토글", "전화번호 형식"], start=1)]
    vers = [_ver(it.id, "구현") for it in items]
    drafts = [
        _draft(1, "R-1-C1", "경계", "ab12!cd", "포커스 아웃 즉시 '비밀번호는 8자리 이상으로 구성되어야 합니다' 메시지 표시"),
        _draft(2, "R-1-C1", "오류", "ab12!cd", "'비밀번호는 8자리 이상으로 구성되어야 합니다' 메시지가 표시된다"),   # 같은 메시지 → 중복
        _draft(3, "R-1-C2", "정상", "", "눈 아이콘이 감은 눈에서 뜬 눈으로 바뀐다"),
        _draft(4, "R-1-C2", "정상", "", "눈 아이콘이 뜬 눈에서 감은 눈으로 바뀐다"),                        # 반대 동작 → 남김
        _draft(5, "R-1-C1", "오류", "Google 버튼 클릭", "새창에 Google 로그인 화면이 표시된다"),           # 오류 아님 → 정상
        _draft(6, "R-1-C3", "기획확인", "x1", "기준 없음", q="전화번호 형식 규칙은?"),
        _draft(7, "R-1-C3", "기획확인", "x2", "기준 없음2", q="전화번호 형식 규칙은?"),                   # 같은 항목·같은 질문 → 제거
        _draft(8, "R-1-C9", "정상", "y", "비밀번호 8자리 이상이면 통과"),                                  # 없는 ID → 낱말로 C1
        _draft(9, "R-1-C2", "정상", "z1", "아이콘 표시"),
        _draft(10, "R-1-C2", "정상", "z2", "아이콘 표시 2"),
    ]
    tests, stats = postprocess(drafts, "R-1", items, vers)
    assert stats["중복 제거"] == 1 and stats["같은 기획 질문 제거"] == 1
    assert stats["오류 -> 정상 유형 정정"] == 1 and stats["항목 자동 연결"] == 1
    assert len(tests) == 5 and stats["개수 상한으로 제외"] == 3
    assert {t.checklist_item_id for t in tests} == {"R-1-C1", "R-1-C2", "R-1-C3"}      # 항목 커버리지 유지
    assert any("감은 눈에서 뜬 눈" in t.expected for t in tests) or any("뜬 눈에서 감은 눈" in t.expected for t in tests)
    assert [t.test_type for t in tests if t.input == "Google 버튼 클릭"] in ([], ["정상"])


def test_038_spec_review_always_gets_planning_question():
    """0.3.8: 기획서 확인 필요 요구사항에 LLM 이 기획확인을 안 만들면 코드가 하나 붙인다. 이미 있으면 그대로."""
    items, vers = [_item("R-1-C1")], [_ver("R-1-C1", "구현")]
    reason = "원문 문장이 '확'에서 잘려 저장 처리의 세부 동작이 불명확함"
    tests, stats = postprocess([_draft(1, "R-1-C1", "오류", "제목 빈 값", "저장되지 않는다")], "R-1", items, vers, spec_review=reason)
    q = [t for t in tests if t.test_type == "기획확인"]
    assert len(q) == 1 and stats["기획확인 자동 추가"] == 1
    assert reason.rstrip(".") in q[0].spec_question and q[0].checklist_item_id == "R-1-C1" and q[0].verdict == "구현"
    tests, stats = postprocess([_draft(1, "R-1-C1", "기획확인", "x", "기준 없음", q="잘린 문장의 뜻은?")], "R-1", items, vers,
                               spec_review=reason)
    assert len(tests) == 1 and stats["기획확인 자동 추가"] == 0
    tests, _ = postprocess([_draft(1, "R-1-C1")], "R-1", items, vers)          # 확인 필요 아님 → 붙이지 않음
    assert all(t.test_type != "기획확인" for t in tests)


def test_039_perspective_cap_by_items_and_situations():
    """0.3.9: 검증 관점 정규화, 항목이 5개보다 많으면 항목 수까지 허용, 요구사항 글에서 오류·제한 상황 고르기."""
    from specpilot.schemas import Requirement
    from specpilot.testgen.generator import situations_for
    from specpilot.testgen.quality import normalize_perspective

    assert normalize_perspective("경계값") == "최솟값·최댓값" and normalize_perspective("최솟값·최댓값(50자)") == "최솟값·최댓값"
    assert normalize_perspective("서버 오류") == "API·서버 실패" and normalize_perspective("모름") == ""
    items = [ChecklistItem(id=f"R-1-C{i}", requirement_id="R-1", category="LOGIC", description=f"d{i}", keywords=[]) for i in range(1, 7)]
    vers = [_ver(it.id, "구현") for it in items]
    tests, stats = postprocess([_draft(i, f"R-1-C{i}", inp=f"in{i}") for i in range(1, 7)], "R-1", items, vers)
    assert len(tests) == 6 and stats["개수 상한으로 제외"] == 0           # 항목 6개 → 6개까지
    req = Requirement.model_construct(id="R-1", feature="공지 등록", condition="관리자", action="첨부파일(50MB 이하)과 함께 저장",
                                      expected_result="목록으로 이동", original_text="", business_rules=["제목 필수"],
                                      exception_cases=[], screen="")
    got = situations_for(req)
    for name in ("필수값 누락", "최솟값·최댓값", "권한 없는 접근", "첨부파일 용량 초과", "API·서버 실패"):
        assert name in got
    assert "외부 서비스·네트워크 실패" not in got


def test_039_missing_items_are_requested_again(monkeypatch):
    """0.3.9: 첫 응답에 테스트가 없는 체크리스트 항목이 있으면 그 항목만 한 번 더 요청해 채운다."""
    from specpilot.llm.usage import UsageRecord
    from specpilot.schemas import Requirement, TestCaseList
    from specpilot.testgen import generator

    calls = []

    def fake(stage, blocks, schema):
        calls.append(blocks[0])
        item = "R-1-C1" if len(calls) == 1 else "R-1-C2"
        return TestCaseList(test_cases=[_draft(len(calls), item, inp=f"in{len(calls)}")]), UsageRecord(stage, "m", 10, 5)

    monkeypatch.setattr(generator, "call_llm", fake)
    req = Requirement.model_construct(id="R-1", feature="f", condition="", action="", expected_result="", original_text="",
                                      business_rules=[], exception_cases=[], screen="", uncertainty=None,
                                      validation_warnings=[], validation_errors=[])
    monkeypatch.setattr(generator, "spec_review_reason", lambda r: "")
    items = [_item("R-1-C1"), _item("R-1-C2")]
    tests, usage = generator.generate_tests(req, items, [_ver("R-1-C1", "구현"), _ver("R-1-C2", "구현")])
    assert len(calls) == 2 and "R-1-C2" in calls[1]
    assert {t.checklist_item_id for t in tests} == {"R-1-C1", "R-1-C2"}
    assert usage.input_tokens == 20 and usage.output_tokens == 10


def test_0310_screen_level_questions_are_merged():
    """0.3.10: 같은 화면(팝업은 부모 화면)·같은 관점의 기획 질문은 하나만. 항목의 유일한 테스트면 남긴다."""
    from specpilot.testgen.quality import merge_screen_questions, screen_key

    assert screen_key("NOTICE-004-5", "공지사항 수정 > 삭제 확인 팝업") == "공지사항 수정"
    assert screen_key("NOTICE-002-3-1") == "NOTICE-002"

    def q(tid, req, item, persp="API·서버 실패"):
        return TestCase(id=tid, requirement_id=req, title="t", precondition="-", steps="-", input="-", expected="e", note="",
                        checklist_item_id=item, test_type="기획확인", perspective=persp, spec_question=f"{req} 서버 오류 시?")

    def ok(tid, req, item):
        return TestCase(id=tid, requirement_id=req, title="t", precondition="-", steps="-", input="i", expected="e", note="",
                        checklist_item_id=item, test_type="정상", perspective="정상 입력")

    tests = [ok("TC-A-1", "A", "A-C1"), q("TC-A-2", "A", "A-C1"),
             ok("TC-B-1", "B", "B-C1"), q("TC-B-2", "B", "B-C1"),           # 같은 화면 → 지움
             q("TC-C-1", "C", "C-C1"),                                      # 같은 화면이지만 C-C1 의 유일한 테스트 → 남김
             ok("TC-D-1", "D", "D-C1"), q("TC-D-2", "D", "D-C1", "조회 결과 없음")]  # 관점이 다름 → 남김
    screens = {"A": "공지사항 신규등록", "B": "공지사항 신규등록", "C": "공지사항 신규등록 > 등록 취소 확인 팝업", "D": "공지사항 신규등록"}
    kept, removed = merge_screen_questions(tests, screens)
    assert removed == 1 and [t.id for t in kept] == ["TC-A-1", "TC-A-2", "TC-B-1", "TC-C-1", "TC-D-1", "TC-D-2"]
    assert "같은 화면 요구사항: B" in kept[1].spec_question


def test_0311_spec_review_needs_non_screen_question_and_type_filled():
    """0.3.11: 확인 필요 요구사항에 서버 오류 질문만 있으면 그건 화면 공통으로 합쳐질 수 있으므로 기획 질문을 따로 붙인다. 빈 유형은 채운다."""
    items, vers = [_item("R-1-C1")], [_ver("R-1-C1", "구현")]
    server_q = _draft(1, "R-1-C1", "기획확인", "x", "기준 없음", q="저장 중 서버 오류가 나면?")
    server_q.perspective = "API·서버 실패"
    blank = _draft(2, "R-1-C1", "", "y", "'필수 입력입니다' 메시지가 표시된다")
    tests, stats = postprocess([server_q, blank], "R-1", items, vers, spec_review="원문 문장이 잘림")
    assert stats["기획확인 자동 추가"] == 1 and stats["유형 없음 → 채움"] == 1
    assert [t.test_type for t in tests if t.input == "y"] == ["오류"]
    assert any(t.test_type == "기획확인" and "원문 문장이 잘림" in t.spec_question for t in tests)


def test_0312_blank_perspective_guessed_and_blank_input_is_none():
    """0.3.12: 자동 추가 기획확인도 검증 관점이 있고(화면 공통 관점은 피함), 입력이 빈 테스트는 '없음'."""
    items, vers = [_item("R-1-C1")], [_ver("R-1-C1", "구현")]
    show = _draft(1, "R-1-C1", "정상", "", "목록에 번호·제목·작성자 컬럼이 표시된다")
    show.perspective = ""
    tests, stats = postprocess([show], "R-1", items, vers, spec_review="서버 오류 시 동작이 원문에 없음")
    assert stats["검증 관점 없음 → 추정"] == 1
    by_type = {t.test_type: t for t in tests}
    assert by_type["정상"].input == "없음" and by_type["정상"].perspective == "화면 표시"
    auto = by_type["기획확인"]
    assert auto.input == "없음" and auto.perspective and auto.perspective not in SCREEN_LEVEL_PERSPECTIVES
    assert all(t.perspective for t in tests)


def test_0314_diff_tests_target_mismatch_items_only(monkeypatch):
    """0.3.14 2층: 불일치·부분구현 항목만, 판정 이유를 보고 차이를 겨냥한 테스트를 항목당 1개. 1층과 같으면 버린다."""
    from specpilot.llm.usage import UsageRecord
    from specpilot.schemas import DiffSkip, DiffTestResult, Requirement
    from specpilot.testgen import generator
    from specpilot.testgen.quality import BASIS_DIFF

    sent: list[str] = []

    def fake_call(stage, blocks, schema):
        sent.append(stage + "\n" + blocks[0])
        return DiffTestResult(skipped=[DiffSkip(checklist_item_id="R-1-C3", covered_by="TC-R-1-1", reason="같은 확인")], test_cases=[
            _draft(1, "R-1-C2", inp="고정글 A(오늘-10일), 일반글 B(오늘-1일)", exp="B, A 순서로 표시된다"),
            _draft(2, "R-1-C2", inp="또 다른 입력", exp="다른 기대"),      # 같은 항목 두 번째 -> 버림
            _draft(3, "R-1-C3", inp="x", exp="y"),                          # 1층과 같음 -> 버림
            _draft(4, "R-1-C1", inp="z", exp="w"),                          # 구현 항목 -> 대상 아님
        ]), UsageRecord(stage=stage, model="m")

    monkeypatch.setattr(generator, "call_llm", fake_call)
    req = Requirement(id="R-1", feature="f", condition="", action="a", expected_result="e", original_text="최신순 정렬")
    items = [_item("R-1-C1"), _item("R-1-C2"), _item("R-1-C3")]
    vers = [_ver("R-1-C1", "구현"), _ver("R-1-C2", "불일치", reason="[판정 대상 화면: a] 코드는 고정글을 먼저 정렬"),
            _ver("R-1-C3", "부분구현")]
    base, _ = postprocess([_draft(1, "R-1-C3", inp="x", exp="y")], "R-1", items, vers)
    diffs, usage = generator.generate_diff_tests(req, items, vers, base)
    assert len(sent) == 1   # 두 항목 모두 결정됨 -> 다시 묻지 않음
    assert sent[0].startswith("gen_diff_tests") and "코드는 고정글을 먼저 정렬" in sent[0] and "판정 대상 화면" not in sent[0]
    assert "R-1-C1" not in sent[0].split("판정에서 기획서와 다르다고 본 항목")[1].split("이미 있는 테스트")[0]
    assert [(t.id, t.checklist_item_id, t.basis) for t in diffs] == [("TC-R-1-D1", "R-1-C2", BASIS_DIFF)]
    assert diffs[0].verdict == "불일치" and "고정글" in diffs[0].note and usage is not None
    # 다시 판정해 구현이 되면 2층 테스트는 근거가 없어졌다고 표시 (1층은 그대로)
    attach_verdicts(diffs, [_ver("R-1-C2", "구현")])
    assert diffs[0].note.startswith("판정이 바뀌어")


def test_0314_no_diff_call_without_mismatch(monkeypatch):
    from specpilot.schemas import Requirement
    from specpilot.testgen import generator

    monkeypatch.setattr(generator, "call_llm", lambda *a: (_ for _ in ()).throw(AssertionError("부르면 안 됨")))
    req = Requirement(id="R-1", feature="f", condition="", action="a", expected_result="e", original_text="o")
    assert generator.generate_diff_tests(req, [_item("R-1-C1")], [_ver("R-1-C1", "미구현 후보")], []) == ([], None)


def test_0315_redundant_diff_dropped_but_new_condition_kept():
    """0.3.15: 1층이 확인한 문구를 '정확히' 로만 다시 확인하면 버리고, 조건이 붙으면 남긴다 (11/17 실측 6건)."""
    from specpilot.schemas import TestCase
    from specpilot.testgen.quality import redundant_diff

    def tc(tid, exp, ttype="오류"):
        return TestCase(id=tid, requirement_id="R-1", title="t", precondition="-", steps="-", input="i", expected=exp,
                        note="", checklist_item_id="R-1-C1", test_type=ttype)

    base = [tc("TC-R-1-1", "'첨부파일의 크기는 50MB이하만 가능합니다' 에러 메시지가 표시된다")]
    assert redundant_diff(tc("D1", "에러 메시지가 정확히 '첨부파일의 크기는 50MB이하만 가능합니다' 로 표시된다"), base)
    assert not redundant_diff(tc("D2", "'첨부파일의 크기는 50MB이하만 가능합니다' 가 사용자 눈에 보이는 영역에 표시된다"), base)
    assert not redundant_diff(tc("D3", "'첨부파일의 크기는 50MB이하만 가능합니다' 가 표시된다", ttype="정상"), base)   # 유형이 다르면 별개
    assert not redundant_diff(tc("D4", "'다른 문구입니다' 가 표시된다"), base)


def test_0315_diff_spec_question_gets_verdict_note():
    from specpilot.schemas import TestCase
    from specpilot.testgen.quality import BASIS_DIFF

    t = TestCase(id="D1", requirement_id="R-1", title="t", precondition="-", steps="-", input="i", expected="e", note="",
                 checklist_item_id="R-1-C1", test_type="기획확인", basis=BASIS_DIFF)
    attach_verdicts([t], [_ver("R-1-C1", "불일치", reason="코드는 고정글을 먼저 정렬")])
    assert t.note.startswith("판정 불일치") and "고정글" in t.note


def test_0316_every_diff_item_needs_test_or_valid_skip(monkeypatch):
    """0.3.16: 결정이 없거나, 다른 항목의 테스트를 근거로 건너뛰면 그 항목만 다시 묻는다."""
    from specpilot.llm.usage import UsageRecord
    from specpilot.schemas import DiffSkip, DiffTestResult, Requirement
    from specpilot.testgen import generator

    calls: list[str] = []
    answers = [
        DiffTestResult(test_cases=[], skipped=[DiffSkip(checklist_item_id="R-1-C2", covered_by="TC-R-1-9", reason="r")]),
        DiffTestResult(test_cases=[_draft(1, "R-1-C2", inp="고정글 A, 일반글 B", exp="B, A 순서")], skipped=[]),
    ]

    def fake_call(stage, blocks, schema):
        calls.append(blocks[0])
        return answers[len(calls) - 1], UsageRecord(stage=stage, model="m", input_tokens=1)

    monkeypatch.setattr(generator, "call_llm", fake_call)
    req = Requirement(id="R-1", feature="f", condition="", action="a", expected_result="e", original_text="o")
    items, vers = [_item("R-1-C1"), _item("R-1-C2")], [_ver("R-1-C1", "구현"), _ver("R-1-C2", "불일치", reason="고정글 먼저")]
    base, _ = postprocess([_draft(1, "R-1-C1", inp="x", exp="y")], "R-1", items, vers)   # TC-R-1-1 은 C1 의 테스트
    diffs, usage = generator.generate_diff_tests(req, items, vers, base)
    assert len(calls) == 2 and "다시 묻습니다" in calls[1]          # TC-R-1-9 는 없는 테스트 -> 다시
    assert [(t.id, t.checklist_item_id) for t in diffs] == [("TC-R-1-D1", "R-1-C2")] and usage.input_tokens == 2
