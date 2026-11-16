"""코드 버전 · 고른 요구사항만 다시 판정 · AI 수정 코드 추천 (코드 검토 탭)."""
from __future__ import annotations

import shutil
import zipfile
from pathlib import Path

import pytest

from specpilot.code import versions
from specpilot.pipeline.runner import RunResult
from specpilot.schemas import ChecklistItem, Evidence, Requirement, Verification

MEMBER_SERVICE = "src/main/java/kr/co/thinktree/hansunguv/service/MemberService.java"


# ---------------------------------------------------------------- 단위
def test_diff_files_counts_lines_and_status():
    old = {"a.java": ["x", "y", "z"], "gone.java": ["1", "2"], "same.java": ["s"]}
    new = {"a.java": ["x", "Y", "z", "w"], "new.java": ["n"], "same.java": ["s"]}
    assert versions.diff_files(old, new) == [
        {"file": "a.java", "status": "modified", "added": 2, "removed": 1},
        {"file": "gone.java", "status": "deleted", "added": 0, "removed": 2},
        {"file": "new.java", "status": "added", "added": 1, "removed": 0},
    ]


def _req(rid: str) -> Requirement:
    return Requirement(id=rid, feature=rid, condition="", action="", expected_result="", original_text=rid)


def test_affected_requirements_uses_shown_code_and_evidence():
    result = RunResult(
        requirements=[_req("A"), _req("B"), _req("C")],
        checklist=[ChecklistItem(id="B-1", requirement_id="B", category="LOGIC", description="b", keywords=[])],
        verifications=[Verification(checklist_item_id="B-1", status="불일치", reason="", confidence="high",
                                    evidence=[Evidence(file="b.java", start_line=1, end_line=2, note="")])],
        shown_code={"A": [{"file": "a.java", "start_line": 1, "end_line": 5}], "C": [{"file": "c.java", "start_line": 1, "end_line": 5}]},
    )
    assert versions.affected_requirements(result, {"a.java", "b.java"}) == ["A", "B"]
    assert versions.affected_requirements(result, {"zzz.java"}) == []


def test_safe_extract_rejects_paths_outside(tmp_path):
    bad = tmp_path / "bad.zip"
    with zipfile.ZipFile(bad, "w") as zf:
        zf.writestr("../evil.txt", "x")
    with pytest.raises(ValueError):
        versions.safe_extract(bad, tmp_path / "out")
    assert not (tmp_path / "evil.txt").exists()


def test_write_file_keeps_trailing_newline_and_crlf(tmp_path):
    (tmp_path / "a.txt").write_bytes(b"one\r\ntwo\r\n")
    versions.write_file(tmp_path, "a.txt", "one\nTWO")
    assert (tmp_path / "a.txt").read_bytes() == b"one\r\nTWO\r\n"
    with pytest.raises(ValueError):
        versions.write_file(tmp_path, "../x.txt", "x")


def _tree(root: Path, files: dict[str, str]) -> Path:
    for rel, text in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding="utf-8")
    return root


@pytest.mark.parametrize("old_prefix,new_prefix", [("", "my-app/"), ("my-app/", ""), ("", ""), ("my-app/", "my-app/")])
def test_match_layout_ignores_extra_top_folder(tmp_path, old_prefix, new_prefix):
    files = {"src/A.java": "class A {}\n", "src/B.java": "class B {}\n"}
    old = _tree(tmp_path / "old", {old_prefix + k: v for k, v in files.items()})
    new = _tree(tmp_path / "new", {new_prefix + k: v for k, v in {**files, "src/B.java": "class B { int x; }\n"}.items()})
    (new / "__MACOSX").mkdir()
    matched = versions.match_layout(old, new)
    assert versions.diff_files(versions.read_code(old), versions.read_code(matched)) == [
        {"file": old_prefix + "src/B.java", "status": "modified", "added": 1, "removed": 1}]


# ---------------------------------------------------------------- API 흐름
def _zip_dir(src: Path, dest: Path) -> Path:
    with zipfile.ZipFile(dest, "w") as zf:
        for p in src.rglob("*"):
            if p.is_file():
                zf.write(p, p.relative_to(src).as_posix())
    return dest


@pytest.fixture
def api_client(fake_llm, tmp_path, monkeypatch):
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
    monkeypatch.setitem(api.app.dependency_overrides, get_current_user_id, lambda: 1)
    return TestClient(api.app)


def test_edit_rejudge_suggest_and_reupload(api_client, fake_llm, thinktree, tmp_path, monkeypatch):
    from specpilot import config
    monkeypatch.setattr(config, "RESULT_CACHE_ENABLED", False)   # 다시 고를 때 저장된 응답 대신 실제로 부르는지 보려고
    client = api_client
    spring, _, _ = thinktree
    code_zip = _zip_dir(spring, tmp_path / "code.zip")
    spec = "# 회원가입\n\n- REQ-001: 이미 가입된 이메일로 가입하면 '이미 가입된 이메일입니다.' 를 표시한다.\n"
    created = client.post("/projects", data={"name": "샘플"}, files={
        "spec": ("spec.md", spec.encode("utf-8"), "text/markdown"),
        "code_zip": ("code.zip", code_zip.read_bytes(), "application/zip"),
    })
    pid = created.json()["id"]
    client.post(f"/projects/{pid}/run", json={"stages": ["extract", "checklist", "verify"]})
    assert client.get(f"/projects/{pid}").json()["status"] == "done"
    assert client.get(f"/projects/{pid}/code/changes").json() is None

    # AI 추천: 보여준 범위 안의 수정안만 남고, 원래 줄(old_text)이 함께 온다. 코드는 바뀌지 않는다.
    sug = client.post(f"/projects/{pid}/requirements/REQ-001/suggest-fix")
    assert sug.status_code == 200, sug.text
    body = sug.json()
    assert len(body["hunks"]) == 1 and body["dropped"] == 1 and body["hunks"][0]["new_text"] == "// fixed"
    assert body["hunks"][0]["old_text"] and body["usage"]["calls"] == 1
    assert "fix" in client.get(f"/projects/{pid}").json()["usage"]["by_step"]

    # 편집기 저장 -> v2. MemberService 를 판정에 썼으므로 REQ-001 이 영향 목록에 든다
    project_dir = tmp_path / "data" / "projects" / str(pid)
    original = (project_dir / "code" / MEMBER_SERVICE).read_text(encoding="utf-8")
    content = "\n".join(original.splitlines()).replace("이미 등록된 이메일입니다.", "이미 가입된 이메일입니다.")   # 화면이 보내는 모양
    saved = client.put(f"/projects/{pid}/code/files", json={"files": [{"file": MEMBER_SERVICE, "content": content}]})
    assert saved.status_code == 200, saved.text
    v2 = saved.json()
    assert v2["version"] == 2 and v2["source"] == "editor"
    assert v2["files"] == [{"file": MEMBER_SERVICE, "status": "modified", "added": 1, "removed": 1}]
    assert v2["affected"] == [{"id": "REQ-001", "rejudged": False}] and v2["unchanged_count"] == 0
    assert v2["stale"] == [{"id": "REQ-001", "reason": "changed", "versions": [2], "files": [MEMBER_SERVICE],
                            "spec_versions": [], "previous_status": ""}]
    assert v2["new_code"] == [] and v2["estimate"]["cost_usd"] >= 0
    assert "이미 등록된" in (project_dir / "versions" / "v1" / MEMBER_SERVICE).read_text(encoding="utf-8")
    assert "이미 가입된" in (project_dir / "code" / MEMBER_SERVICE).read_text(encoding="utf-8")
    assert client.put(f"/projects/{pid}/code/files", json={"files": [{"file": MEMBER_SERVICE, "content": content}]}).status_code == 400

    # 고친 코드 내려받기: 바뀐 파일만(처음 올린 코드 대비) / 전체
    import io
    dl = client.get(f"/projects/{pid}/code/download", params={"changed_only": True})
    assert dl.status_code == 200 and dl.headers["content-type"] == "application/zip"
    with zipfile.ZipFile(io.BytesIO(dl.content)) as zf:
        assert sorted(zf.namelist()) == sorted([MEMBER_SERVICE, "SPECPILOT_변경_안내.txt"])
        assert "이미 가입된" in zf.read(MEMBER_SERVICE).decode("utf-8")
    with zipfile.ZipFile(io.BytesIO(client.get(f"/projects/{pid}/code/download").content)) as zf:
        assert MEMBER_SERVICE in zf.namelist() and len(zf.namelist()) > 5
    assert client.put(f"/projects/{pid}/code/files", json={"files": [{"file": "../x.java", "content": "x"}]}).status_code == 400

    # 요구사항 하나만 다시 판정: 요약은 저장 때 백그라운드로 끝났고(TestClient 는 응답 뒤 바로 돌린다),
    # 노드 목록이 그대로라 지난번 화면·컴포넌트를 다시 쓴다 -> LLM 은 판정 1번뿐
    fake_llm.calls.clear()
    judged = client.post(f"/projects/{pid}/requirements/REQ-001/verify")
    assert judged.status_code == 200, judged.text
    j = judged.json()
    assert j["previous_status"] == "불일치" and j["requirement"]["id"] == "REQ-001" and j["requirement"]["checklist"]
    assert j["usage"]["calls"] == 1 and j["usage"]["cost_usd"] >= 0
    assert [c["schema"] for c in fake_llm.calls] == ["VerificationList"]
    assert "이미 가입된" in next(c["text"] for c in fake_llm.calls)          # 저장한 지금 코드를 본다
    after = client.get(f"/projects/{pid}/code/changes").json()
    assert after["affected"] == [{"id": "REQ-001", "rejudged": True}] and after["stale"] == []
    assert client.post(f"/projects/{pid}/requirements/NOPE/verify").status_code == 404

    # 메서드를 새로 만들면(노드가 생김) 새 코드를 놓치지 않게 화면·컴포넌트를 다시 고른다
    current = (project_dir / "code" / MEMBER_SERVICE).read_text(encoding="utf-8").rstrip()
    assert current.endswith("}")
    with_method = current[:-1] + "\n    public void extraForTest() {\n    }\n}"
    v3 = client.put(f"/projects/{pid}/code/files", json={"files": [{"file": MEMBER_SERVICE, "content": with_method}]}).json()
    assert v3["new_code"] == [MEMBER_SERVICE]

    # 판정에 안 쓴 파일을 또 고쳐도(v4) 아직 다시 판정 안 한 REQ-001 은 목록에 남는다 (최신 버전만 보면 사라지던 문제)
    code_dir = project_dir / "code"
    other = next(p.relative_to(code_dir).as_posix() for p in sorted(code_dir.rglob("*.java")) if not p.as_posix().endswith(MEMBER_SERVICE))
    other_text = (project_dir / "code" / other).read_text(encoding="utf-8").rstrip() + "\n// touched"
    v4 = client.put(f"/projects/{pid}/code/files", json={"files": [{"file": other, "content": other_text}]}).json()
    stale = {s["id"]: s for s in v4["stale"]}
    assert 3 in stale["REQ-001"]["versions"] and stale["REQ-001"]["reason"] == "changed"
    fake_llm.calls.clear()
    assert client.post(f"/projects/{pid}/requirements/REQ-001/verify").status_code == 200
    assert {"ScreenSelection", "ComponentSelection", "VerificationList"} <= {c["schema"] for c in fake_llm.calls}

    # 코드 다시 올리기 -> v5. 바뀐 파일만 잡힌다
    reup = tmp_path / "reup"
    shutil.copytree(project_dir / "code", reup)
    (reup / MEMBER_SERVICE).write_text((reup / MEMBER_SERVICE).read_text(encoding="utf-8") + "\n// v3\n", encoding="utf-8")
    up = client.post(f"/projects/{pid}/code", files={"code_zip": ("code.zip", _zip_dir(reup, tmp_path / "v3.zip").read_bytes(), "application/zip")})
    assert up.status_code == 200, up.text
    up_view = up.json()
    assert up_view["version"] == 5 and up_view["source"] == "upload" and [f["file"] for f in up_view["files"]] == [MEMBER_SERVICE]
    assert up_view["affected"] == [{"id": "REQ-001", "rejudged": False}]
    assert sorted(next(s for s in up_view["stale"] if s["id"] == "REQ-001")["versions"])[-1] == 5
    assert (project_dir / "versions" / "v5").exists()
    same = client.post(f"/projects/{pid}/code", files={"code_zip": ("code.zip", (tmp_path / "v3.zip").read_bytes(), "application/zip")})
    assert same.status_code == 400
    # 다시 올린 코드(v5)가 이제 기준이라 그 뒤로 바뀐 게 없다
    assert client.get(f"/projects/{pid}/code/download", params={"changed_only": True}).status_code == 400


def test_server_path_project_cannot_change_code(api_client, thinktree):
    spring, _, _ = thinktree
    created = api_client.post("/projects", data={"name": "경로", "code_path": str(spring)},
                              files={"spec": ("spec.md", b"# x\n", "text/markdown")})
    pid = created.json()["id"]
    r = api_client.put(f"/projects/{pid}/code/files", json={"files": [{"file": MEMBER_SERVICE, "content": "x"}]})
    assert r.status_code == 400 and "서버 경로" in r.json()["detail"]
