from __future__ import annotations

from specpilot.code.chunk import CodeChunk
from specpilot.code.loader import load_repo
from specpilot.schemas import ChecklistItem, Evidence, Requirement, Status, Verification
from specpilot.verification.aggregate import aggregate_status
from specpilot.verification.grounding import ground_evidence


def _chunks() -> list[CodeChunk]:
    return [
        CodeChunk(file="src/main/java/x/MemberService.java", start_line=53, end_line=56, symbol="MemberService.validationSignupForm",
                  text='    private void validationSignupForm(SignupForm form) {\n'
                       '        if(memberRepository.existsByEmail(form.getEmail())) {\n'
                       '            throw new IllegalArgumentException("이미 등록된 이메일입니다.");\n'
                       '        }'),
        CodeChunk(file="src/main/resources/templates/auth/signup.html", start_line=27, end_line=29, symbol="auth/signup",
                  text='<label for="email">이메일</label>\n<input id="email" type="email">\n<p th:errors="*{email}"></p>'),
    ]


def test_grounding_drops_hallucinated_lines_and_downgrades():
    chunks = [CodeChunk(file="a/b.py", start_line=10, end_line=20, symbol="f", text="x\n" * 11)]
    v = Verification(checklist_item_id="REQ-001-C1", status=Status.IMPLEMENTED, confidence="high", reason="r",
                     evidence=[Evidence(file="b.py", start_line=12, end_line=14, note="ok"),
                               Evidence(file="a/b.py", start_line=18, end_line=25, note="spans outside")])
    v, problems = ground_evidence(v, chunks)
    assert [e.file for e in v.evidence] == ["a/b.py"]      # 느슨한 파일명 매칭 후 정규화
    assert len(problems) == 1
    assert v.status == Status.IMPLEMENTED                  # 유효한 근거가 남았으니 유지

    v2 = Verification(checklist_item_id="x", status=Status.MISMATCH, confidence="high", reason="r",
                      evidence=[Evidence(file="a/b.py", start_line=100, end_line=101, note="?")])
    v2, problems2 = ground_evidence(v2, chunks)
    assert v2.status == Status.NEEDS_REVIEW and v2.evidence == [] and problems2


def test_aggregate_rules():
    def v(status):
        return Verification(checklist_item_id="i", status=status, evidence=[], reason="", confidence="high")

    S = Status
    assert aggregate_status([v(S.IMPLEMENTED), v(S.IMPLEMENTED)]) == S.IMPLEMENTED
    assert aggregate_status([v(S.IMPLEMENTED), v(S.MISMATCH)]) == S.MISMATCH
    assert aggregate_status([v(S.NOT_FOUND), v(S.NOT_FOUND)]) == S.NOT_FOUND
    assert aggregate_status([v(S.IMPLEMENTED), v(S.NOT_FOUND)]) == S.PARTIAL
    assert aggregate_status([v(S.NOT_FOUND), v(S.NEEDS_REVIEW)]) == S.NOT_FOUND   # 0.3.6: 구현된 것이 없으면 미구현 후보
    assert aggregate_status([v(S.PARTIAL), v(S.NOT_FOUND), v(S.NEEDS_REVIEW)]) == S.PARTIAL
    assert aggregate_status([v(S.IMPLEMENTED), v(S.NEEDS_REVIEW)]) == S.NEEDS_REVIEW
    assert aggregate_status([v(S.IMPLEMENTED), v(S.PARTIAL)]) == S.PARTIAL
    assert aggregate_status([]) == S.NEEDS_REVIEW


def test_config_files_are_loaded(tmp_path):
    (tmp_path / "application.yml").write_text("spring:\n  servlet:\n    multipart:\n      max-file-size: 50MB\n", encoding="utf-8")
    (tmp_path / "Service.java").write_text("public class Service {}\n", encoding="utf-8")
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "x.js").write_text("junk", encoding="utf-8")
    files = load_repo(tmp_path)
    assert [f.path for f in files] == ["Service.java", "application.yml"]
    assert files[1].language == "config"


def test_lock_files_are_ignored(tmp_path):
    (tmp_path / "package-lock.json").write_text('{"lockfileVersion": 3}\n' * 50, encoding="utf-8")
    (tmp_path / "app.min.js").write_text("x" * 100, encoding="utf-8")
    (tmp_path / "app.js").write_text("function hi() {}\n", encoding="utf-8")
    (tmp_path / "package.json").write_text('{"name": "x"}\n', encoding="utf-8")
    assert [f.path for f in load_repo(tmp_path)] == ["app.js", "package.json"]


def _verify_fixture():
    req = Requirement(id="LOGIN-002-C", feature="이메일 중복 가입 검증", condition="c", action="a", expected_result="e",
                      original_text="이미 등록한 이메일인 경우 '이미 가입된 이메일입니다.' 를 표시한다")
    items = [
        ChecklistItem(id=f"LOGIN-002-C-C{i}", requirement_id="LOGIN-002-C", category="LOGIC", description=f"항목 {i}", keywords=[])
        for i in range(1, 6)
    ]
    return req, items, _chunks()


def test_verify_items_batches_into_one_call(fake_llm):
    from specpilot.verification.verifier import verify_items

    req, items, chunks = _verify_fixture()
    outcomes, usages = verify_items(items, req, chunks)
    assert len(fake_llm.calls) == 1 and len(usages) == 1
    assert usages[0].requirement_id == "LOGIN-002-C"                         # 요구사항별 사용량 기록
    assert not fake_llm.calls[0]["cached"]                                   # 한 번뿐이면 캐시 안 함
    assert [o.verification.checklist_item_id for o in outcomes] == [it.id for it in items]

    fake_llm.calls.clear()
    outcomes, usages = verify_items(items, req, chunks, batch_size=2)       # 5개 -> 2,2,1
    assert len(fake_llm.calls) == 3 and len(outcomes) == 5
    assert all(c["cached"] for c in fake_llm.calls)


def test_verify_items_fills_missing_item_with_needs_review(fake_llm, monkeypatch):
    from specpilot.verification.verifier import verify_items

    req, items, chunks = _verify_fixture()
    original = fake_llm._answer

    def drop_last(schema, text):
        data = original(schema, text)
        data["verifications"] = data["verifications"][:-1] + [dict(data["verifications"][0], checklist_item_id="UNKNOWN")]
        return data

    monkeypatch.setattr(fake_llm, "_answer", drop_last)
    outcomes, _ = verify_items(items, req, chunks)
    assert [o.verification.checklist_item_id for o in outcomes] == [it.id for it in items]   # 모르는 ID 는 버린다
    last = outcomes[-1].verification
    assert last.status == Status.NEEDS_REVIEW and "판정이 없습니다" in last.reason


def test_verify_without_code_is_needs_review_without_llm(fake_llm):
    from specpilot.verification.verifier import verify_items

    req, items, _ = _verify_fixture()
    outcomes, usages = verify_items(items, req, [])
    assert all(o.verification.status == Status.NEEDS_REVIEW for o in outcomes)
    assert not fake_llm.calls and not usages                                 # 코드가 없으면 미구현으로 단정하지 않는다


def test_code_block_puts_path_once_per_chunk():
    from specpilot.code.formatting import format_chunks

    chunks = _chunks()
    text = format_chunks(chunks)
    assert text.count(chunks[0].file) == 1                                   # 경로는 조각 제목에만
    assert "\n53 | " in text and "\n27 | " in text
