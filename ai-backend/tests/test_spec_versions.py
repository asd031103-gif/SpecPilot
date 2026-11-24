"""기획서 수정본: 바뀐 페이지만 다시 추출하고, 바뀌지 않은 요구사항의 결과는 그대로 쓴다 (pipeline/spec_update.py, /spec API)."""
from __future__ import annotations

from specpilot.db.models import LLMCallRow
from specpilot.pipeline import spec_update
from specpilot.pipeline.runner import run_pipeline
from specpilot.schemas import TestCase as CaseModel, Verification

V1 = """--- page 1 ---
# 로그인
- REQ-001: 아이디와 비밀번호로 로그인한다.
- REQ-002: 비밀번호가 틀리면 오류 메시지를 표시한다.
--- page 2 ---
# 계정 잠금
- REQ-003: 비밀번호를 5회 연속 틀리면 계정을 잠근다.
--- page 3 ---
# 비밀번호 정책
- REQ-004: 비밀번호는 8자 이상이어야 한다.
--- page 4 ---
# 관리자 기능
- REQ-007: 관리자는 잠긴 계정의 잠금을 해제할 수 있다.
--- page 5 ---
# 회원 탈퇴
- REQ-008: 회원은 마이페이지에서 탈퇴할 수 있다.
"""

# 1쪽 그대로 · 2쪽에 요구사항 추가(REQ-003 은 그대로) · 3쪽 REQ-004 내용 바뀜 · 4쪽 다른 기능으로 바뀜 · 5쪽 삭제
V2 = """--- page 1 ---
# 로그인
- REQ-001: 아이디와 비밀번호로 로그인한다.
- REQ-002: 비밀번호가 틀리면 오류 메시지를 표시한다.
--- page 2 ---
# 계정 잠금
- REQ-003: 비밀번호를 5회 연속 틀리면 계정을 잠근다.
- REQ-005: 잠긴 계정은 30분이 지나면 자동으로 풀린다.
--- page 3 ---
# 비밀번호 정책
- REQ-004: 비밀번호는 10자 이상이어야 한다.
--- page 4 ---
# 알림 설정 화면
- REQ-006: 사용자는 이메일 알림 수신을 끄고 켤 수 있다.
"""


def _extract_calls(fake_llm) -> int:
    return sum(c["schema"] == "RequirementDraftList" for c in fake_llm.calls)


def _existing(tmp_path):
    """V1 을 추출·체크리스트까지 돌리고, REQ-001·REQ-003·REQ-004 에 판정, REQ-003 에 테스트를 붙여 둔다."""
    old = tmp_path / "v1.md"
    old.write_text(V1, encoding="utf-8")
    result = run_pipeline(V1, None, stages=("extract", "checklist"), parallel=1)
    for rid in ("REQ-001", "REQ-003", "REQ-004"):
        for it in result.items_of(rid):
            result.verifications.append(Verification(checklist_item_id=it.id, status="구현", evidence=[], reason="확인", confidence="high"))
    result.test_cases.append(CaseModel(id="TC-REQ-003-1", requirement_id="REQ-003", title="t", precondition="", steps="",
                                      input="", expected="잠김", note=""))
    return old, result


def test_preview_lists_changed_pages_without_llm(fake_llm, tmp_path):
    old, existing = _existing(tmp_path)
    new = tmp_path / "v2.md"
    new.write_text(V2, encoding="utf-8")
    before = len(fake_llm.calls)
    pv = spec_update.preview(old, new, existing.requirements)
    assert len(fake_llm.calls) == before                                   # AI 호출 없음
    assert pv.mode == "incremental" and spec_update.has_changes(pv)
    assert pv.counts == {"unchanged": 1, "modified": 3, "added": 0, "deleted": 1}
    assert pv.extract_units == 3 and pv.unchanged_count == 2              # 1쪽 REQ-001·002 는 그대로
    assert sorted(pv.affected) == ["REQ-003", "REQ-004", "REQ-007", "REQ-008"]
    deleted = next(u for u in pv.units if u["status"] == "deleted")
    assert deleted["old"] == {"kind": "page", "number": 5} and deleted["requirements"] == ["REQ-008"]
    assert deleted["title"] == "# 회원 탈퇴 · - REQ-008: 회원은 마이페이지에서 탈퇴할 수 있다."


def test_apply_reextracts_changed_pages_and_keeps_the_rest(fake_llm, tmp_path):
    old, existing = _existing(tmp_path)
    new = tmp_path / "v2.md"
    new.write_text(V2, encoding="utf-8")
    calls = _extract_calls(fake_llm)
    out = spec_update.apply(old, new, existing, mode="incremental", parallel=1)
    res = out.result

    assert _extract_calls(fake_llm) - calls == 3                           # 바뀐 2·3·4쪽만 (5쪽은 삭제라 추출 안 함)
    assert [r.id for r in res.requirements] == ["REQ-001", "REQ-002", "REQ-003", "REQ-005", "REQ-004", "REQ-006"]
    assert out.unchanged_count == 3 and out.kept == []                     # 2쪽의 REQ-003 은 다시 추출했지만 내용이 같아 그대로
    assert out.changed == ["REQ-004"] and sorted(out.added) == ["REQ-005", "REQ-006"] and out.removed == ["REQ-007", "REQ-008"]
    assert out.previous_status == {"REQ-004": "구현"}                     # 바뀌기 전 판정 (전후 비교용)

    judged = {it.requirement_id for it in res.checklist if any(v.checklist_item_id == it.id for v in res.verifications)}
    assert judged == {"REQ-001", "REQ-003"}                                 # 그대로 쓰는 요구사항만 판정이 남는다
    assert [t.requirement_id for t in res.test_cases] == ["REQ-003"]
    assert all(res.items_of(r.id) for r in res.requirements)               # 새·바뀐 요구사항도 체크리스트가 있다
    assert "10자" in next(r for r in res.requirements if r.id == "REQ-004").original_text
    assert res.requirements[0].source_document == "v2.md"


def test_document_without_pages_falls_back_to_full(fake_llm, tmp_path):
    old = tmp_path / "v1.md"
    old.write_text("- REQ-001: 로그인한다.\n- REQ-002: 로그아웃한다.\n", encoding="utf-8")
    existing = run_pipeline(old.read_text(encoding="utf-8"), None, stages=("extract", "checklist"), parallel=1)
    new = tmp_path / "v2.md"
    new.write_text("- REQ-001: 로그인한다.\n- REQ-002: 로그아웃하면 첫 화면으로 간다.\n", encoding="utf-8")
    pv = spec_update.preview(old, new, existing.requirements)
    assert pv.mode == "full" and "슬라이드·페이지 구분" in pv.mode_reason
    out = spec_update.apply(old, new, existing, mode="full", parallel=1)
    assert out.kept == ["REQ-001"] and out.changed == ["REQ-002"] and out.unchanged_count == 0


def test_screen_name_change_counts_as_changed():
    """화면 이름이 바뀌면 판정 때 보는 코드가 달라지므로 내용이 같아도 바뀐 요구사항으로 본다."""
    from specpilot.schemas import Requirement

    old = Requirement(id="REQ-001", feature="로그인", condition="c", action="a", expected_result="e",
                      original_text="로그인한다", screen="로그인")
    assert spec_update._same_content(old, old.model_copy(update={"source_location": "slide 9"}))   # 위치만 다르면 같음
    assert not spec_update._same_content(old, old.model_copy(update={"screen": "로그인 팝업"}))


# ---------------------------------------------------------------- API
from tests.test_code_versions import api_client  # noqa: E402,F401 - 같은 API 준비를 쓴다


def _project(client, tmp_path) -> int:
    code = tmp_path / "code"
    code.mkdir()
    (code / "App.java").write_text("class App {}", encoding="utf-8")
    pid = client.post("/projects", data={"name": "기획서 수정", "code_path": str(code)},
                      files={"spec": ("spec.md", V1.encode("utf-8"), "text/markdown")}).json()["id"]
    assert client.post(f"/projects/{pid}/run", json={"stages": ["extract", "checklist"]}).status_code == 202
    assert client.get(f"/projects/{pid}").json()["status"] == "done"
    return pid


def test_api_upload_preview_apply_and_history(api_client, fake_llm, tmp_path):
    import specpilot.api.main as api

    client = api_client
    pid = _project(client, tmp_path)
    md = lambda text: {"spec": ("spec_v2.md", text.encode("utf-8"), "text/markdown")}  # noqa: E731

    # 달라진 게 없으면 거절
    r = client.post(f"/projects/{pid}/spec", files=md(V1))
    assert r.status_code == 400 and "달라진" in r.json()["detail"]

    # 올리면 미리보기만 (AI 호출 없음)
    calls = len(fake_llm.calls)
    pv = client.post(f"/projects/{pid}/spec", files=md(V2)).json()
    assert len(fake_llm.calls) == calls
    assert pv["version"] == 2 and pv["status"] == "pending" and pv["mode"] == "incremental"
    assert pv["counts"] == {"unchanged": 1, "modified": 3, "added": 0, "deleted": 1}
    assert pv["extract_units"] == 3 and sorted(pv["affected"]) == ["REQ-003", "REQ-004", "REQ-007", "REQ-008"]
    assert pv["estimate_usd"] is not None                                  # 처음 추출 기록으로 어림
    # 같은 파일을 다시 올리는 실수를 해도 미리보기는 남는다
    assert client.post(f"/projects/{pid}/spec", files=md(V2)).status_code == 200
    assert client.post(f"/projects/{pid}/spec", files=md(V1)).status_code == 400
    assert client.get(f"/projects/{pid}/spec/pending").json()["version"] == 2

    # [추출]
    r = client.post(f"/projects/{pid}/spec/apply", json={})
    assert r.status_code == 202 and r.json()["version"] == 2
    p = client.get(f"/projects/{pid}").json()
    assert p["status"] == "done", p["error"]
    assert len(fake_llm.calls) - calls == 3

    hist = client.get(f"/projects/{pid}/spec/versions").json()
    assert hist["current"] == 2 and hist["pending"] is None
    v2 = hist["versions"][0]
    assert v2["status"] == "applied" and v2["kept"] == [] and v2["changed"] == ["REQ-004"]
    assert sorted(v2["added"]) == ["REQ-005", "REQ-006"] and v2["removed"] == ["REQ-007", "REQ-008"] and v2["unchanged_count"] == 3

    reqs = client.get(f"/projects/{pid}/requirements").json()
    assert {r["id"] for r in reqs["requirements"]} == {"REQ-001", "REQ-002", "REQ-003", "REQ-004", "REQ-005", "REQ-006"}
    stale = {s["id"]: s for s in reqs["stale"]}
    assert set(stale) == {"REQ-004", "REQ-005", "REQ-006"}                 # 다시 판정 필요 표시만, 판정은 안 함
    assert all(s["reason"] == "spec" and s["spec_versions"] == [2] for s in stale.values())

    # 다음 전체 분석은 새 기획서로
    session = api.get_session()
    try:
        assert api.repo.get_project(session, pid).spec_path.endswith("v2.md")
        assert session.query(LLMCallRow).filter_by(project_id=pid, stage="extract_requirements").count() >= 2
    finally:
        session.close()


def test_api_discard_pending(api_client, fake_llm, tmp_path):
    client = api_client
    pid = _project(client, tmp_path)
    client.post(f"/projects/{pid}/spec", files={"spec": ("v2.md", V2.encode("utf-8"), "text/markdown")})
    assert client.delete(f"/projects/{pid}/spec/pending").status_code == 204
    assert client.get(f"/projects/{pid}/spec/pending").json() is None
    assert client.post(f"/projects/{pid}/spec/apply", json={}).status_code == 400
    assert client.get(f"/projects/{pid}/spec/versions").json()["current"] == 1


def test_api_apply_half_price_sends_changed_pages_in_one_batch(api_client, fake_llm, tmp_path, monkeypatch):
    from specpilot import config
    from specpilot.db.models import LLMCallRow
    import specpilot.api.main as api

    monkeypatch.setattr(config, "RESULT_CACHE_ENABLED", False)
    client = api_client
    pid = _project(client, tmp_path)
    client.post(f"/projects/{pid}/spec", files={"spec": ("v2.md", V2.encode("utf-8"), "text/markdown")})
    sent = len(fake_llm.batches.submitted)
    assert client.post(f"/projects/{pid}/spec/apply", json={"batch": True}).status_code == 202
    assert client.get(f"/projects/{pid}").json()["status"] == "done"
    new_batches = fake_llm.batches.submitted[sent:]
    assert len(new_batches) == 1 and len(new_batches[0]) == 3            # 바뀐 3쪽이 배치 하나로
    session = api.get_session()
    try:
        calls = session.query(LLMCallRow).filter_by(project_id=pid, stage="extract_requirements", batch=True).count()
        assert calls == 3
    finally:
        session.close()



def test_api_delete_project_removes_spec_versions(api_client, fake_llm, tmp_path):
    """기획서 버전 기록이 남으면 Postgres 외래키 때문에 프로젝트 삭제가 500 으로 실패했다."""
    import specpilot.api.main as api
    from specpilot.db.models import SpecVersionRow

    client = api_client
    pid = _project(client, tmp_path)
    client.post(f"/projects/{pid}/spec", files={"spec": ("v2.md", V2.encode("utf-8"), "text/markdown")})
    assert client.delete(f"/projects/{pid}").status_code == 204
    session = api.get_session()
    try:
        assert session.query(SpecVersionRow).filter_by(project_id=pid).count() == 0
    finally:
        session.close()


def test_extract_request_does_not_depend_on_version_filename():
    """기획서 버전 파일명이 달라도 같은 조각이면 같은 요청이라 응답 재사용 캐시를 쓴다."""
    from specpilot.requirements.extractor import _part_block

    first = _part_block(1, 2, "내용", "spec.pptx")
    assert "[원본 문서: spec.pptx]" in first   # 처음 분석 때 쌓인 캐시도 그대로 쓴다
    assert _part_block(1, 2, "내용", "v2.pptx") == first
