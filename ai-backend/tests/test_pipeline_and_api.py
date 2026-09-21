from __future__ import annotations

import io
import json
import zipfile

import openpyxl
import pytest

from specpilot.documents.parsers import read_document
from specpilot.pipeline.runner import RunResult, run_pipeline
from specpilot.schemas import Status


def test_full_pipeline_with_fake_llm(fake_llm, sample_paths, tmp_path):
    spec, code = sample_paths
    result = run_pipeline(read_document(spec), code)

    assert [r.id for r in result.requirements] == [f"REQ-00{i}" for i in range(1, 8)]
    assert len(result.checklist) == 14 and len(result.verifications) == 14
    assert all(it.category.value in {"API", "LOGIC", "DATA", "ERROR"} for it in result.checklist)  # "logic" 소문자 정규화

    statuses = {s.requirement_id: s.status for s in result.requirement_statuses()}
    assert statuses["REQ-004"] == Status.MISMATCH
    assert statuses["REQ-006"] == Status.NOT_FOUND
    assert statuses["REQ-007"] == Status.NEEDS_REVIEW          # 지어낸 줄번호 -> 근거 검증이 낮춤
    assert statuses["REQ-001"] == Status.IMPLEMENTED
    assert any("보여주지 않은 줄" in p for p in result.grounding_problems["REQ-007-C1"])

    # 호출 횟수: 추출 1 + 체크리스트 7 + 판정 14 + 테스트 7
    assert len(fake_llm.calls) == 1 + 7 + 14 + 7
    # 판정 호출은 코드 블록에 캐시 표시가 있어야 한다
    verify_calls = [c for c in fake_llm.calls if c["schema"] == "Verification"]
    assert all(c["cached"] for c in verify_calls)
    # 단계별 thinking 설정이 전달된다
    assert fake_llm.calls[0]["effort"] == "low" and "thinking" not in fake_llm.calls[0]["kwargs"]
    assert fake_llm.calls[1]["kwargs"].get("thinking") == {"type": "disabled"} and fake_llm.calls[1]["effort"] is None

    u = result.usage.summary()
    assert u["calls"] == 29 and u["total_cost_usd"] > 0

    # JSON 저장/복원 후 뒷 단계만 재실행
    result.save_json(tmp_path)
    loaded = RunResult.load_json(tmp_path)
    assert len(loaded.checklist) == 14
    before = len(fake_llm.calls)
    again = run_pipeline(None, code, stages=("tests",), existing=loaded)
    assert len(fake_llm.calls) - before == 7
    assert len(again.test_cases) == 7 and again.test_cases[0].id == "TC-001-1"


def test_verify_without_matching_code_is_needs_review(fake_llm, sample_paths, tmp_path):
    spec, _ = sample_paths
    empty_repo = tmp_path / "empty"
    empty_repo.mkdir()
    (empty_repo / "readme.py").write_text("# nothing here\n", encoding="utf-8")
    result = run_pipeline(read_document(spec), empty_repo, stages=("extract", "checklist", "verify"))
    assert all(v.status == Status.NEEDS_REVIEW for v in result.verifications)
    assert not [c for c in fake_llm.calls if c["schema"] == "Verification"]   # LLM 을 부르지 않았다


def test_stage_order_is_enforced(fake_llm, sample_paths):
    _, code = sample_paths
    with pytest.raises(ValueError):
        run_pipeline(None, code, stages=("verify",))


def test_db_roundtrip_and_excel(fake_llm, sample_paths, tmp_path, monkeypatch):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from specpilot.db import repository as repo
    from specpilot.db.models import Base
    from specpilot.export.excel import export_bytes

    engine = create_engine(f"sqlite:///{tmp_path / 't.db'}")
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine)()

    spec, code = sample_paths
    result = run_pipeline(read_document(spec), code)
    project = repo.create_project(session, owner_id=1, name="t", spec_path=str(spec), code_root=str(code))
    repo.save_result(session, project.id, result)

    loaded = repo.load_result(session, project.id)
    assert [r.id for r in loaded.requirements] == [r.id for r in result.requirements]
    assert {s.requirement_id: s.status for s in loaded.requirement_statuses()} == {s.requirement_id: s.status for s in result.requirement_statuses()}
    assert loaded.grounding_problems.get("REQ-007-C1")
    assert repo.usage_summary(session, project.id)["calls"] == 29

    wb = openpyxl.load_workbook(io.BytesIO(export_bytes(loaded)))
    assert wb.sheetnames == ["테스트 사양서", "구현 현황", "구현 체크리스트"]
    assert wb["테스트 사양서"].max_row == 1 + 7
    assert wb["구현 현황"]["D5"].value == "불일치"      # REQ-004


def test_http_api_end_to_end(fake_llm, sample_paths, tmp_path, monkeypatch):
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
    api.app.dependency_overrides[get_current_user_id] = lambda: 1

    spec, code = sample_paths
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.write(code / "auth_service.py", "app/auth_service.py")

    client = TestClient(api.app)
    assert client.get("/health").json() == {"ok": True}

    created = client.post("/projects", data={"name": "샘플"},
                          files={"spec": ("spec.md", spec.read_bytes(), "text/markdown"),
                                 "code_zip": ("code.zip", buf.getvalue(), "application/zip")})
    assert created.status_code == 201, created.text
    pid = created.json()["id"]

    run = client.post(f"/projects/{pid}/run", json={"stages": ["extract", "checklist", "verify", "tests"]})
    assert run.status_code == 202
    # TestClient 는 백그라운드 작업을 응답 후 동기로 끝낸다
    project = client.get(f"/projects/{pid}").json()
    assert project["status"] == "done", project
    assert project["usage"]["calls"] == 29

    reqs = client.get(f"/projects/{pid}/requirements").json()
    assert reqs["summary"]["total"] == 7 and reqs["summary"]["불일치"] == 1
    req4 = next(r for r in reqs["requirements"] if r["id"] == "REQ-004")
    assert req4["status"] == "불일치" and req4["checklist"][0]["verification"]["status"] == "불일치"

    ev = client.get(f"/projects/{pid}/requirements/REQ-004/evidence").json()
    assert ev and ev[0]["file"] == "app/auth_service.py"
    assert any(line["highlight"] and "MAX_LOGIN_FAILURES" in line["text"] for line in ev[0]["snippet"])

    assert len(client.get(f"/projects/{pid}/test-cases").json()) == 7
    xlsx = client.get(f"/projects/{pid}/export/test-spec.xlsx")
    assert xlsx.status_code == 200 and xlsx.content[:2] == b"PK"

    # 일부 단계만 재실행 (앞 단계 결과는 DB 에서 재사용)
    client.post(f"/projects/{pid}/run", json={"stages": ["tests"]})
    assert client.get(f"/projects/{pid}").json()["status"] == "done"
    assert json.loads(client.get(f"/projects/{pid}/test-cases").text)[0]["id"] == "TC-001-1"


def test_parallel_run_matches_sequential(fake_llm, sample_paths):
    spec, code = sample_paths
    text = read_document(spec)
    seq = run_pipeline(text, code, parallel=1)
    n_seq = len(fake_llm.calls)
    par = run_pipeline(text, code, parallel=4)
    assert len(fake_llm.calls) - n_seq == n_seq                      # 호출 수 동일
    assert [r.id for r in par.requirements] == [r.id for r in seq.requirements]
    assert [c.id for c in par.checklist] == [c.id for c in seq.checklist]       # 순서 보존
    assert [(v.checklist_item_id, v.status) for v in par.verifications] == [(v.checklist_item_id, v.status) for v in seq.verifications]
    assert [t.id for t in par.test_cases] == [t.id for t in seq.test_cases]
    assert par.grounding_problems.keys() == seq.grounding_problems.keys()
    assert par.usage.summary()["calls"] == seq.usage.summary()["calls"]


def test_parallel_failure_propagates(fake_llm, sample_paths, monkeypatch):
    import specpilot.pipeline.runner as runner_module

    spec, code = sample_paths
    text = read_document(spec)

    def boom(req):
        raise RuntimeError(f"fail {req.id}")

    monkeypatch.setattr(runner_module, "make_checklist", boom)
    with pytest.raises(RuntimeError):
        run_pipeline(text, code, stages=("extract", "checklist"), parallel=3)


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


def test_truncated_output_raises_clear_error(fake_llm, sample_paths):
    from specpilot.llm.client import LLMTruncatedError

    spec, code = sample_paths
    fake_llm.truncate_next = True
    with pytest.raises(LLMTruncatedError, match="max_tokens"):
        run_pipeline(read_document(spec), code, stages=("extract",))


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


def test_only_prefixes_limits_later_stages(fake_llm, sample_paths):
    spec, code = sample_paths
    full = run_pipeline(read_document(spec), code, stages=("extract", "checklist"))
    n_calls = len(fake_llm.calls)
    sub = run_pipeline(None, code, stages=("verify", "tests"), existing=full, only_prefixes=["REQ-004", "REQ-006"])
    assert [r.id for r in sub.requirements] == ["REQ-004", "REQ-006"]
    assert {c.requirement_id for c in sub.checklist} == {"REQ-004", "REQ-006"}
    assert len(fake_llm.calls) - n_calls == 4 + 2               # 판정 4 (항목 2개씩) + 테스트 2
    with pytest.raises(ValueError, match="only"):
        run_pipeline(None, code, stages=("verify",), existing=full, only_prefixes=["NOPE"])
