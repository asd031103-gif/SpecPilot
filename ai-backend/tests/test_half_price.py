"""반값 분석 (llm/batching.py): 모든 단계의 LLM 호출을 모아 Message Batches API 로 보낸다."""
from __future__ import annotations

import pytest

from specpilot import config
from specpilot.documents.parsers import read_document
from specpilot.pipeline.runner import run_pipeline


class MemoryStore:
    """보낸 배치를 기억하는 곳 (API 는 DB 를 쓴다)."""

    def __init__(self):
        self.batches: dict[str, list[str]] = {}
        self.ended_ids: set[str] = set()

    def find(self, key):
        return next((bid for bid, keys in self.batches.items() if key in keys), None)

    def add(self, batch_id, stage, keys):
        self.batches[batch_id] = list(keys)

    def ended(self, batch_id):
        self.ended_ids.add(batch_id)


def _snapshot(r):
    return (
        [x.model_dump(mode="json") for x in r.requirements],
        [x.model_dump(mode="json") for x in r.checklist],
        sorted((v.checklist_item_id, v.status.value) for v in r.verifications),
        [x.model_dump(mode="json") for x in r.test_cases],
    )


@pytest.fixture
def no_reuse(monkeypatch):
    monkeypatch.setattr(config, "RESULT_CACHE_ENABLED", False)   # 같은 요청도 매번 실제로 보낸다


def test_full_pipeline_half_price_matches_normal(fake_llm, stage1_spec, thinktree, no_reuse, tmp_path, monkeypatch):
    spring, _, _ = thinktree
    spec = read_document(stage1_spec)
    normal = run_pipeline(spec, spring, parallel=4)
    n_calls = len(fake_llm.calls)

    statuses = []
    store = MemoryStore()
    half = run_pipeline(spec, spring, parallel=4, batch=True, batch_store=store, on_batch_status=statuses.append)

    assert _snapshot(half) == _snapshot(normal)
    # 일반 호출은 하나도 없고 전부 배치로 나갔다 (요약은 저장된 코드 지도에서 이어받아 호출이 없다)
    assert len(fake_llm.calls) - n_calls == sum(len(b) for b in fake_llm.batches.submitted)
    assert all(r.batch for r in half.usage.records if not r.from_cache)
    # 추출 → 화면 고르기 → 컴포넌트 고르기 → 판정 → 테스트: 단계마다 배치 하나씩 (체크리스트는 프로그램이 만들어 AI 호출 없음)
    assert len(fake_llm.batches.submitted) == 5
    assert half.usage.summary()["total_cost_usd"] == pytest.approx(normal.usage.summary()["total_cost_usd"] / 2, rel=0.05)
    assert set(store.batches) == store.ended_ids
    assert statuses and max(s.round for s in statuses) == 5 and statuses[-1].waiting == 0


def test_rerun_reuses_batches_already_sent(fake_llm, stage1_spec, thinktree, no_reuse):
    """서버가 꺼졌다 켜져 같은 분석을 다시 돌리면, 이미 보낸 배치의 결과를 받아 쓰고 새로 보내지 않는다."""
    spring, _, _ = thinktree
    spec = read_document(stage1_spec)
    store = MemoryStore()
    first = run_pipeline(spec, spring, batch=True, batch_store=store)
    sent = len(fake_llm.batches.submitted)

    again = run_pipeline(spec, spring, batch=True, batch_store=store)
    assert len(fake_llm.batches.submitted) == sent          # 새 배치 없음
    assert _snapshot(again) == _snapshot(first)


# ---------------------------------------------------------------- API
from tests.test_code_versions import _zip_dir, api_client  # noqa: E402,F401 - 같은 API 준비를 쓴다


def test_api_half_price_run_rejudge_and_restart(api_client, fake_llm, thinktree, tmp_path, no_reuse):
    import specpilot.api.main as api
    from specpilot.db import repository as repo
    from specpilot.db.models import LLMBatchRow, LLMCallRow

    client = api_client
    spring, _, _ = thinktree
    spec = "# 회원가입\n\n- REQ-001: 이미 가입된 이메일로 가입하면 '이미 가입된 이메일입니다.' 를 표시한다.\n"
    pid = client.post("/projects", data={"name": "반값"}, files={
        "spec": ("spec.md", spec.encode("utf-8"), "text/markdown"),
        "code_zip": ("code.zip", _zip_dir(spring, tmp_path / "code.zip").read_bytes(), "application/zip"),
    }).json()["id"]
    assert client.get(f"/projects/{pid}/estimates").json()["all"] is None     # 기록이 없으면 어림하지 않는다

    r = client.post(f"/projects/{pid}/run", json={"stages": ["extract", "checklist", "verify", "tests"], "batch": True})
    assert r.status_code == 202 and r.json()["batch"] is True
    p = client.get(f"/projects/{pid}").json()
    assert p["status"] == "done", p["error"]
    assert p["progress"]["stage"] == "done"
    session = api.get_session()
    calls = session.query(LLMCallRow).filter_by(project_id=pid).all()
    assert calls and all(c.batch for c in calls)                               # 전부 반값으로 불렀다
    assert session.query(LLMBatchRow).filter_by(project_id=pid, ended=True).count() == len(fake_llm.batches.submitted)
    est = client.get(f"/projects/{pid}/estimates").json()
    assert est["all"] and est["verify"] and est["rejudge"]
    # 반값 호출의 비용은 정가로 되돌려 어림한다
    verify_cost = [c.cost_usd for c in calls if c.stage == "verify"]
    assert est["rejudge"] == pytest.approx(2 * sum(verify_cost) / len(verify_cost), abs=1e-4)
    # 체크리스트는 프로그램이 만들어 0원 -> 요구사항 분석 예상 비용은 추출만
    assert not [c for c in calls if c.stage == "make_checklist"]
    assert est["requirements"] == pytest.approx(2 * sum(c.cost_usd for c in calls if c.stage == "extract_requirements"), abs=1e-4)

    # 고른 요구사항만 반값으로 다시 판정 (코드 검토 탭의 모두 다시 판정)
    sent = len(fake_llm.batches.submitted)
    r = client.post(f"/projects/{pid}/requirements/verify-many", json={"ids": ["REQ-001", "NOPE"]})
    assert r.status_code == 202 and r.json()["ids"] == ["REQ-001"]
    assert client.get(f"/projects/{pid}").json()["status"] == "done"
    # 코드가 그대로라 판정 요청이 앞의 배치와 똑같다 -> 새로 보내지 않고 그 결과를 다시 쓰며, 비용도 다시 적지 않는다
    assert len(fake_llm.batches.submitted) == sent
    assert session.query(LLMCallRow).filter_by(project_id=pid).count() == len(calls)
    assert client.post(f"/projects/{pid}/requirements/verify-many", json={"ids": ["NOPE"]}).status_code == 400

    # 서버가 다시 켜지면 돌던 반값 분석은 오류로 바뀌고 이어서 돌릴 수 있게 남는다
    repo.set_status(session, pid, "running", progress={"stage": "verify", "run": {"stages": ["verify"], "batch": True}})
    assert repo.mark_interrupted(session) == 1
    p = client.get(f"/projects/{pid}").json()
    assert p["status"] == "error" and "이어서 실행" in p["error"] and p["progress"]["run"]["batch"] is True
    session.close()


def test_api_verify_many_now_judges_only_the_given_requirements(api_client, fake_llm, thinktree, tmp_path, no_reuse):
    """검증 결과 탭의 [남은 N개 판정]: 고른 요구사항만 바로(정가) 판정한다."""
    import specpilot.api.main as api
    from specpilot.db.models import LLMCallRow

    client = api_client
    spring, _, _ = thinktree
    spec = ("# 회원가입\n\n- REQ-001: 이미 가입된 이메일로 가입하면 '이미 가입된 이메일입니다.' 를 표시한다.\n"
            "- REQ-002: 비밀번호가 8자 미만이면 오류를 표시한다.\n")
    pid = client.post("/projects", data={"name": "남은 판정"}, files={
        "spec": ("spec.md", spec.encode("utf-8"), "text/markdown"),
        "code_zip": ("code.zip", _zip_dir(spring, tmp_path / "code.zip").read_bytes(), "application/zip"),
    }).json()["id"]
    assert client.post(f"/projects/{pid}/run", json={"stages": ["extract", "checklist"]}).status_code == 202

    r = client.post(f"/projects/{pid}/requirements/verify-many", json={"ids": ["REQ-001"], "batch": False})
    assert r.status_code == 202
    p = client.get(f"/projects/{pid}").json()
    assert p["status"] == "done", p["error"]
    status = {q["id"]: q["status"] for q in client.get(f"/projects/{pid}/requirements").json()["requirements"]}
    assert status["REQ-001"] != "미판정" and status["REQ-002"] == "미판정"   # 고르지 않은 것은 그대로
    session = api.get_session()
    try:
        calls = session.query(LLMCallRow).filter_by(project_id=pid, stage="verify").all()
        assert calls and not any(c.batch for c in calls)                    # 반값(배치)이 아니다
    finally:
        session.close()
