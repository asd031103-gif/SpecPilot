from __future__ import annotations

import io
import json

import openpyxl
import pytest

from specpilot.documents.parsers import read_document
from specpilot.pipeline.runner import RunResult, run_pipeline
from specpilot.schemas import Status

# 실제 ThinkTree 요구사항 중 판정 경로가 서로 다른 4개 (가짜 LLM 이 화면을 고르는 규칙은 conftest.FAKE_SCREEN_RULES)
#   LOGIN-002-C    회원가입 → POST /signup → MemberService (서버 메시지 불일치)
#   NOTICE-001-2-1 공지 목록 → notice-list.js (구현)
#   MYPAGE-001-11  마이페이지 → 가짜가 보여주지 않은 줄을 인용 (근거 검증이 확인필요로 낮춤)
#   LOGIN-001-A    로그인 화면 → 가짜 기본값 미구현 후보
SUBSET = ["LOGIN-002-C", "NOTICE-001-2-1", "MYPAGE-001-11", "LOGIN-001-A"]


def _existing(result_json):
    loaded = RunResult.load_json(result_json.parent)
    assert loaded is not None and loaded.checklist, "output/result.json 에 요구사항·체크리스트가 있어야 합니다"
    return loaded


def _schemas(fake_llm) -> list[str]:
    return [c["schema"] for c in fake_llm.calls]


def test_verify_with_codemap_on_thinktree_spring(fake_llm, thinktree, tmp_path):
    spring, _, result_json = thinktree
    result = run_pipeline(None, spring, stages=("verify", "tests"), existing=_existing(result_json), only_prefixes=SUBSET)

    assert {r.id for r in result.requirements} == set(SUBSET)
    statuses = {s.requirement_id: s.status for s in result.requirement_statuses()}
    assert statuses["LOGIN-002-C"] == Status.MISMATCH
    assert statuses["NOTICE-001-2-1"] == Status.IMPLEMENTED
    assert statuses["MYPAGE-001-11"] == Status.NEEDS_REVIEW               # 지어낸 줄번호 -> 근거 검증이 낮춤
    assert statuses["LOGIN-001-A"] == Status.NOT_FOUND
    assert any("보여주지 않은 줄" in p for k, ps in result.grounding_problems.items() if k.startswith("MYPAGE") for p in ps)

    # 코드 선택: 회원가입 화면을 고르면 폼 제출 → 컨트롤러 → 서비스까지 따라온다
    sel = result.code_selection["LOGIN-002-C"]
    assert [s["id"].rsplit("/", 1)[-1] for s in sel["screens"]] == ["signup.html#(template)"]
    shown_files = {c["file"].rsplit("/", 1)[-1] for c in result.shown_code["LOGIN-002-C"]}
    assert {"signup.html", "AuthController.java", "MemberService.java", "application.yml"} <= shown_files

    # 판정 요청에 코드를 가져온 화면 후보(candidate_screens)와 기획서 위치(source_location)가 들어간다
    verify_text = next(c["text"] for c in fake_llm.calls if c["schema"] == "VerificationList" and '"LOGIN-002-C"' in c["text"])
    assert '"candidate_screens": [\n    "auth/signup (/signup)"' in verify_text and '"source_location"' in verify_text
    assert '"screen":' not in verify_text                 # 판정 대상 화면으로 못박지 않는다

    # 호출: 요약(컴포넌트 묶음 + 화면 1) + 요구사항마다 화면 선택·컴포넌트 선택·판정·테스트
    names = _schemas(fake_llm)
    assert names.count("ScreenSummaryList") == 1 and names.count("NodeSummaryList") >= 1
    for schema in ("ScreenSelection", "ComponentSelection", "VerificationList", "TestCaseList"):
        assert names.count(schema) == len(SUBSET), schema
    # 화면 목록은 모든 요구사항에 같으므로 캐시 표시를 한다. 판정은 요구사항마다 한 번이라 캐시하지 않는다.
    assert all(c["cached"] for c in fake_llm.calls if c["schema"] == "ScreenSelection")
    assert not any(c["cached"] for c in fake_llm.calls if c["schema"] == "VerificationList")
    # 단계별 모델: 선택은 저렴한 모델, 판정은 상위 모델
    model = {c["schema"]: c["model"] for c in fake_llm.calls}
    assert model["ScreenSelection"] == "claude-haiku-5-5" and model["VerificationList"] == "claude-sonnet-5"

    # 요구사항 단위 사용량
    by_req = result.usage.summary()["by_requirement"]
    assert set(by_req) == set(SUBSET)
    assert set(by_req["LOGIN-002-C"]["stages"]) == {"select_screens", "select_components", "verify", "gen_tests", "gen_diff_tests"}   # 판정은 기본 지시문 verify
    assert "gen_diff_tests" not in by_req["NOTICE-001-2-1"]["stages"]   # 2층은 불일치·부분구현이 있는 요구사항만 (NOTICE-001-2-1 은 구현)

    # 두 번째 실행은 저장된 코드 지도의 요약을 재사용한다 (파일이 안 바뀌었으므로 요약 호출 0)
    fake_llm.calls.clear()
    run_pipeline(None, spring, stages=("verify",), existing=_existing(result_json), only_prefixes=SUBSET[:1])
    assert "NodeSummaryList" not in _schemas(fake_llm) and "ScreenSummaryList" not in _schemas(fake_llm)

    # JSON 저장/복원 후 뒷 단계만 재실행
    result.save_json(tmp_path)
    loaded = RunResult.load_json(tmp_path)
    assert loaded.code_selection.keys() == result.code_selection.keys()
    before = len(fake_llm.calls)
    again = run_pipeline(None, spring, stages=("tests",), existing=loaded)
    # 체크리스트 항목마다 테스트가 하나 이상 (0.3.9). 빠진 항목이 없으니 다시 요청하지 않는다
    new_calls = [c['schema'] for c in fake_llm.calls[before:]]
    assert new_calls.count('TestCaseList') == len(SUBSET) and len(again.test_cases) == len(again.checklist)
    assert set(new_calls) <= {'TestCaseList', 'DiffTestResult'}   # 2층(판정 차이)은 불일치·부분구현이 있는 요구사항만


def test_verify_with_codemap_on_thinktree_react(fake_llm, thinktree):
    _, react, result_json = thinktree
    result = run_pipeline(None, react, stages=("verify",), existing=_existing(result_json), only_prefixes=["LOGIN-002-C"])
    shown_files = {c["file"].rsplit("/", 1)[-1] for c in result.shown_code["LOGIN-002-C"]}
    # 회원가입 화면 → authApi.signup → 서버 라우트 → authService (서버 메시지가 있는 곳)
    assert {"SignupPage.jsx", "authApi.js", "authRoutes.js", "authService.js"} <= shown_files


def test_requirement_without_screen_is_needs_review(fake_llm, thinktree, monkeypatch):
    spring, _, result_json = thinktree
    original = fake_llm._answer
    monkeypatch.setattr(fake_llm, "_answer", lambda schema, text: {"screens": []} if schema == "ScreenSelection" else original(schema, text))
    result = run_pipeline(None, spring, stages=("verify",), existing=_existing(result_json), only_prefixes=["LOGIN-002-C"])
    assert all(v.status == Status.NEEDS_REVIEW for v in result.verifications)
    names = _schemas(fake_llm)
    assert "ComponentSelection" not in names and "VerificationList" not in names   # 코드가 없으면 판정 LLM 을 부르지 않는다


def test_unsupported_project_raises(fake_llm, thinktree, tmp_path):
    from specpilot.codemap.build import UnsupportedProjectError

    _, _, result_json = thinktree
    repo_dir = tmp_path / "py"
    repo_dir.mkdir()
    (repo_dir / "auth_service.py").write_text("MAX_LOGIN_FAILURES = 10\n", encoding="utf-8")
    with pytest.raises(UnsupportedProjectError, match="React"):
        run_pipeline(None, repo_dir, stages=("verify",), existing=_existing(result_json), only_prefixes=["LOGIN-002-C"])


def test_stage_order_is_enforced(fake_llm, tmp_path):
    with pytest.raises(ValueError):
        run_pipeline(None, tmp_path, stages=("verify",))


def test_db_roundtrip_and_excel(fake_llm, thinktree, tmp_path):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from specpilot.db import repository as repo
    from specpilot.db.models import Base
    from specpilot.export.excel import export_bytes

    engine = create_engine(f"sqlite:///{tmp_path / 't.db'}")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()

    spring, _, result_json = thinktree
    result = run_pipeline(None, spring, stages=("verify", "tests"), existing=_existing(result_json), only_prefixes=SUBSET)
    project = repo.create_project(session, owner_id=1, name="t", spec_path="spec.pptx", code_root=str(spring))
    repo.save_result(session, project.id, result)

    loaded = repo.load_result(session, project.id)
    assert [r.id for r in loaded.requirements] == [r.id for r in result.requirements]
    assert {s.requirement_id: s.status for s in loaded.requirement_statuses()} == {s.requirement_id: s.status for s in result.requirement_statuses()}
    assert loaded.code_selection == result.code_selection
    assert repo.usage_summary(session, project.id)["calls"] == result.usage.summary()["calls"]

    wb = openpyxl.load_workbook(io.BytesIO(export_bytes(loaded)))
    assert wb.sheetnames == ["테스트 사양서", "구현 현황", "구현 체크리스트"]
    assert wb["테스트 사양서"].max_row == 1 + len(result.test_cases)


def test_http_api_end_to_end(fake_llm, thinktree, tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    import specpilot.api.main as api
    import specpilot.db.session as db_session
    from specpilot.api.auth import get_current_user_id
    from specpilot.db.models import Base

    engine = create_engine(f"sqlite:///{tmp_path / 'api.db'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(db_session, "engine", engine)
    monkeypatch.setattr(db_session, "SessionLocal", factory)
    monkeypatch.setattr(api, "get_session", lambda: factory())
    monkeypatch.setattr(api, "DATA_DIR", tmp_path / "data")
    # 테스트는 Java 인증 서버 없이 도니까, 토큰 검증을 우회하고 고정 사용자로 취급한다.
    monkeypatch.setitem(api.app.dependency_overrides, get_current_user_id, lambda: 1)

    spring, _, _ = thinktree
    spec = "# 회원가입\n\n- REQ-001: 이미 가입된 이메일로 가입하면 '이미 가입된 이메일입니다.' 를 표시한다.\n"
    client = TestClient(api.app)
    assert client.get("/health").json() == {"ok": True}

    created = client.post("/projects", data={"name": "샘플", "code_path": str(spring)},
                          files={"spec": ("spec.md", spec.encode("utf-8"), "text/markdown")})
    assert created.status_code == 201, created.text
    pid = created.json()["id"]

    run = client.post(f"/projects/{pid}/run", json={"stages": ["extract", "checklist", "verify", "tests"]})
    assert run.status_code == 202
    project = client.get(f"/projects/{pid}").json()       # TestClient 는 백그라운드 작업을 응답 후 동기로 끝낸다
    assert project["status"] == "done", project

    reqs = client.get(f"/projects/{pid}/requirements").json()
    assert reqs["summary"]["total"] == 1 and reqs["summary"]["불일치"] == 1

    ev = client.get(f"/projects/{pid}/requirements/REQ-001/evidence").json()
    assert ev and ev[0]["file"].endswith("MemberService.java")
    assert any(line["highlight"] and "이미 등록된 이메일" in line["text"] for line in ev[0]["snippet"])

    assert len(client.get(f"/projects/{pid}/test-cases").json()) == len(reqs["requirements"][0]["checklist"])   # 항목마다 하나
    xlsx = client.get(f"/projects/{pid}/export/test-spec.xlsx")
    assert xlsx.status_code == 200 and xlsx.content[:2] == b"PK"

    # 일부 단계만 재실행 (앞 단계 결과는 DB 에서 재사용)
    client.post(f"/projects/{pid}/run", json={"stages": ["tests"]})
    assert client.get(f"/projects/{pid}").json()["status"] == "done"
    assert json.loads(client.get(f"/projects/{pid}/test-cases").text)[0]["id"] == "TC-001-1"


def test_parallel_run_matches_sequential(fake_llm, thinktree, monkeypatch):
    from specpilot import config

    monkeypatch.setattr(config, "RESULT_CACHE_ENABLED", False)   # 두 번째 실행도 실제로 호출하게 (응답 재사용 끔)
    spring, _, result_json = thinktree
    seq = run_pipeline(None, spring, stages=("verify", "tests"), existing=_existing(result_json), only_prefixes=SUBSET, parallel=1)
    n_seq = len(fake_llm.calls)
    par = run_pipeline(None, spring, stages=("verify", "tests"), existing=_existing(result_json), only_prefixes=SUBSET, parallel=4)
    # 두 번째 실행은 저장된 요약을 재사용하므로 요약 호출만큼 적다
    summary_calls = sum(1 for c in fake_llm.calls[:n_seq] if c["schema"] in ("NodeSummaryList", "ScreenSummaryList"))
    assert len(fake_llm.calls) - n_seq == n_seq - summary_calls
    assert [(v.checklist_item_id, v.status) for v in par.verifications] == [(v.checklist_item_id, v.status) for v in seq.verifications]
    assert [t.id for t in par.test_cases] == [t.id for t in seq.test_cases]
    assert par.code_selection == seq.code_selection
    assert par.grounding_problems.keys() == seq.grounding_problems.keys()


def test_parallel_failure_propagates(fake_llm, thinktree, monkeypatch, ai_checklist):
    import specpilot.pipeline.runner as runner_module

    spring, _, result_json = thinktree

    def boom(req):
        raise RuntimeError(f"fail {req.id}")

    monkeypatch.setattr(runner_module, "make_checklist", boom)
    with pytest.raises(RuntimeError):
        run_pipeline(None, spring, stages=("checklist",), existing=_existing(result_json), only_prefixes=SUBSET, parallel=3)


def test_pptx_parser_reads_tables(tmp_path):
    from pptx import Presentation
    from pptx.util import Inches

    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    slide.shapes.add_textbox(Inches(1), Inches(0.5), Inches(4), Inches(0.5)).text_frame.text = "LOGIN-001"
    table = slide.shapes.add_table(2, 2, Inches(1), Inches(1.5), Inches(6), Inches(1)).table
    table.cell(0, 0).text = "1"
    table.cell(0, 1).text = "이메일 형식이 아니면 에러 메시지를 표기한다. * error-msg: 이메일 형식이 올바르지 않습니다."
    table.cell(1, 0).text = "2"
    table.cell(1, 1).text = "비밀번호는 8자리 이상"
    path = tmp_path / "spec.pptx"
    prs.save(path)

    text = read_document(path)
    assert "--- slide 1 ---" in text and "LOGIN-001" in text
    assert "1\t이메일 형식이 아니면" in text and "2\t비밀번호는 8자리 이상" in text
    assert text.index("LOGIN-001") < text.index("[표]")     # 위에서 아래 순서


def test_truncated_output_raises_clear_error(fake_llm):
    from specpilot.llm.client import LLMTruncatedError

    fake_llm.truncate_next = True
    with pytest.raises(LLMTruncatedError, match="max_tokens"):
        run_pipeline("- REQ-001: 로그인한다.", None, stages=("extract",))


def test_split_document_by_slides_and_unique_ids():
    from specpilot.requirements.extractor import _unique_ids, split_document
    from specpilot.schemas import Requirement

    slides = "\n\n".join(f"--- slide {i} ---\nLOGIN-00{i}\n" + ("규칙 " * 400) for i in range(1, 7))
    parts = split_document(slides, max_chars=3000)
    assert len(parts) >= 3 and all(p.startswith("--- slide") for p in parts)
    assert "".join(parts).count("--- slide") == 6                      # 슬라이드가 빠지지 않는다
    assert split_document("문단1\n\n문단2") == ["문단1\n\n문단2"]      # 표시가 없으면 통째로

    reqs = [Requirement(id="LOGIN-001-2", feature="a", condition="", action="", expected_result="", original_text="") for _ in range(3)]
    reqs.append(Requirement(id="", feature="b", condition="", action="", expected_result="", original_text=""))
    _unique_ids(reqs)
    assert [r.id for r in reqs] == ["LOGIN-001-2", "LOGIN-001-2-2", "LOGIN-001-2-3", "REQ-004"]


def test_only_prefixes_limits_later_stages(fake_llm, thinktree):
    spring, _, result_json = thinktree
    sub = run_pipeline(None, spring, stages=("tests",), existing=_existing(result_json), only_prefixes=["LOGIN-002-C", "NOTICE-001-2-1"])
    assert [r.id for r in sub.requirements] == ["LOGIN-002-C", "NOTICE-001-2-1"]
    assert {c.requirement_id for c in sub.checklist} == {"LOGIN-002-C", "NOTICE-001-2-1"}
    assert _schemas(fake_llm) == ["TestCaseList", "TestCaseList"]
    with pytest.raises(ValueError, match="only"):
        run_pipeline(None, spring, stages=("verify",), existing=_existing(result_json), only_prefixes=["NOPE"])


def test_prohibited_actions_only_when_action_name_is_attached():
    from specpilot.verification.related import prohibited_actions

    assert prohibited_actions("(4) 공지 게시물은 프론트 화면에서 삭제할 수 없다.") == ["삭제"]
    assert prohibited_actions("Input을 클릭해도 입력할 수 없으며 수정할 수 없다.") == ["입력", "수정"]
    assert prohibited_actions("이메일은 변경 불가") == ["변경"]
    assert prohibited_actions("50자가 넘어가면 입력을 할 수 없으며") == []          # 조사가 끼면 동작 이름을 확정하지 않는다
    assert prohibited_actions("클릭 할 때마다 카운트가 올라가지 않는다.") == []      # '~하지 않는다' 는 대상 아님


def test_verify_sends_related_requirements_for_prohibition(fake_llm, thinktree):
    """금지문(삭제할 수 없다)이면 같은 기획서에서 그 동작을 다루는 요구사항을 참고로 보낸다. --only 로 줄여도 전체에서 찾는다."""
    spring, _, result_json = thinktree
    result = run_pipeline(None, spring, stages=("verify",), existing=_existing(result_json),
                          only_prefixes=["NOTICE-001-1-3", "LOGIN-002-C"])

    assert result.code_selection["NOTICE-001-1-3"]["related_requirements"] == [
        "NOTICE-004-E", "NOTICE-005-0", "NOTICE-005-A", "NOTICE-005-B"]           # 첨부파일 x 삭제(NOTICE-002-7-1)는 기능 이름에 없어 제외
    text = next(c["text"] for c in fake_llm.calls if c["schema"] == "VerificationList" and '"NOTICE-001-1-3"' in c["text"])
    assert '"related_requirements"' in text and "공지사항 삭제 처리" in text

    assert "related_requirements" not in result.code_selection["LOGIN-002-C"]      # 금지문이 없으면 붙이지 않는다
    text = next(c["text"] for c in fake_llm.calls if c["schema"] == "VerificationList" and '"LOGIN-002-C"' in c["text"])
    assert '"related_requirements"' not in text


def test_codemap_and_source_endpoints(fake_llm, thinktree, tmp_path, monkeypatch):
    """코드 분석 탭: LLM 없이 코드 지도와 원문을 돌려주고, 업로드 코드 밖의 파일은 열지 않는다."""
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    import specpilot.api.main as api
    import specpilot.db.session as db_session
    from specpilot.api.auth import get_current_user_id
    from specpilot.db.models import Base

    engine = create_engine(f"sqlite:///{tmp_path / 'api.db'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    monkeypatch.setattr(db_session, "engine", engine)
    monkeypatch.setattr(db_session, "SessionLocal", factory)
    monkeypatch.setattr(api, "get_session", lambda: factory())
    monkeypatch.setattr(api, "DATA_DIR", tmp_path / "data")
    monkeypatch.setattr("specpilot.codemap.build.CODEMAP_DIR", tmp_path / "codemap")
    monkeypatch.setitem(api.app.dependency_overrides, get_current_user_id, lambda: 1)
    client = TestClient(api.app)

    def create(code_path):
        res = client.post("/projects", data={"name": "지도", "code_path": str(code_path)},
                          files={"spec": ("spec.md", b"# spec\n", "text/markdown")})
        assert res.status_code == 201, res.text
        return res.json()["id"]

    spring, react, _ = thinktree
    for code, router in ((spring, "spring-mvc"), (react, "react-router")):
        pid = create(code)
        cm = client.get(f"/projects/{pid}/codemap").json()
        assert cm["supported"] and cm["router"] == router
        assert cm["summarized"] is False                     # 판정 전이라 요약은 없다
        assert cm["counts"]["screens"] == len(cm["screens"]) > 0
        screen = cm["screens"][0]
        assert screen["routes"] and screen["id"] in cm["nodes"]

        node = cm["nodes"][screen["id"]]
        src = client.get(f"/projects/{pid}/source", params={"file": node["file"], "start": node["start_line"], "end": node["end_line"]}).json()
        assert src["start_line"] == node["start_line"] and len(src["lines"]) == node["end_line"] - node["start_line"] + 1

    assert client.get(f"/projects/{pid}/source", params={"file": "../../../.env"}).status_code == 404

    unsupported = tmp_path / "py"
    unsupported.mkdir()
    (unsupported / "app.py").write_text("print('hi')\n", encoding="utf-8")
    cm = client.get(f"/projects/{create(unsupported)}/codemap").json()
    assert cm["supported"] is False and "React" in cm["message"]


def test_code_selection_is_described_for_the_results_tab(thinktree):
    """검증 결과 탭: 판정 때 고른 화면·코드 ID 에 이름·경로·줄을 붙이고, 화면을 못 찾은 경우를 구분한다."""
    from specpilot.api.codemap_view import describe_selection, try_load_codemap

    spring, _, _ = thinktree
    cm = try_load_codemap(str(spring), None)
    screen_id = next(s for s in cm.screens if cm.screens[s].routes)
    component_id = cm.screens[screen_id].components[0]
    dep_id = next(d for d in cm.nodes[component_id].deps if d in cm.nodes)
    selection = {
        "screens": [{"id": screen_id, "reason": "화면 이유"}],
        "components": [{"id": component_id, "reason": "코드 이유"}],
        "context": [{"id": component_id, "depth": 0, "mode": "full", "reason": "selected"},
                    {"id": dep_id, "depth": 1, "mode": "full", "reason": "dep"}],
        "context_tokens": 1234,
    }

    view = describe_selection(cm, selection)
    assert view["found_screen"] and view["screens"][0]["routes"] == cm.screens[screen_id].routes
    assert view["screens"][0]["reason"] == "화면 이유"
    assert view["components"][0]["start_line"] == cm.nodes[component_id].start_line
    assert [c["id"] for c in view["context"]] == [dep_id]           # 고른 코드는 함께 본 코드에서 뺀다
    assert view["context_tokens"] == 1234

    no_map = describe_selection(None, selection)                       # 코드 지도가 없으면 ID 에서 이름을 뽑는다
    assert no_map["components"][0]["file"] == component_id.split("#")[0] and no_map["components"][0]["start_line"] is None

    empty = describe_selection(cm, {"screens": [], "components": [], "context": [], "context_tokens": 0})
    assert empty["found_screen"] is False
    assert describe_selection(cm, None) is None and describe_selection(cm, {}) is None
