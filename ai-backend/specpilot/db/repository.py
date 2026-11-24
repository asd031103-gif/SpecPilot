"""DB 읽기/쓰기 함수 모음. API 와 파이프라인은 이 함수들만 쓴다."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import case, delete, func, select, true
from sqlalchemy.orm import Session

from specpilot.db.models import (
    ChecklistItemRow,
    CodeVersionRow,
    LLMBatchRow,
    LLMCallRow,
    Project,
    RequirementRow,
    SpecVersionRow,
    TestCaseRow,
    VerificationRow,
)
from specpilot.llm.usage import UsageRecord
from specpilot.pipeline.runner import RunResult
from specpilot.schemas import ChecklistItem, Requirement, TestCase, Verification
from specpilot.testgen.quality import attach_verdicts


# ---------------------------------------------------------------- project
def create_project(
    session: Session, owner_id: int, name: str, spec_path: str, code_root: str, scope_paths: list[str] | None = None,
) -> Project:
    project = Project(owner_id=owner_id, name=name, spec_path=spec_path, code_root=code_root, scope_paths=scope_paths or [])
    session.add(project)
    session.commit()
    session.refresh(project)
    return project


def get_project(session: Session, project_id: int) -> Project | None:
    return session.get(Project, project_id)


def list_projects(session: Session, owner_id: int) -> list[Project]:
    return list(
        session.scalars(
            select(Project).where(Project.owner_id == owner_id).order_by(Project.id.desc())
        )
    )


def update_project(session: Session, project_id: int, name: str) -> Project | None:
    project = session.get(Project, project_id)
    if project is None:
        return None
    project.name = name
    session.commit()
    session.refresh(project)
    return project


def delete_project(session: Session, project_id: int) -> None:
    for table in (RequirementRow, ChecklistItemRow, VerificationRow, TestCaseRow, LLMCallRow, CodeVersionRow, SpecVersionRow, LLMBatchRow):
        session.execute(delete(table).where(table.project_id == project_id))
    session.execute(delete(Project).where(Project.id == project_id))
    session.commit()


def set_status(session: Session, project_id: int, status: str, *, progress: dict | None = None, error: str = "") -> None:
    project = session.get(Project, project_id)
    if project is None:
        return
    project.status = status
    if progress is not None:
        project.progress = progress
    project.error = error
    session.commit()


def mark_interrupted(session: Session) -> int:
    """서버가 다시 켜질 때: 실행 중이던 분석은 멈춘 것이다. 오류로 바꾸고, 반값 분석이었으면 이어서 돌릴 수 있게 남긴다."""
    n = 0
    for p in session.scalars(select(Project).where(Project.status == "running")):
        run = (p.progress or {}).get("run") or {}
        p.status = "error"
        p.error = ("서버가 다시 시작돼 반값 분석이 멈췄어요. [이어서 실행]을 누르면 이미 보낸 배치의 결과를 다시 써요 (비용을 두 번 내지 않아요)."
                   if run.get("batch") else "서버가 다시 시작돼 분석이 멈췄어요. 다시 실행해 주세요.")
        p.progress = {**(p.progress or {}), "interrupted": True}
        n += 1
    session.commit()
    return n


class DbBatchStore:
    """반값 분석이 보낸 배치를 DB 에 남긴다 (llm/batching.BatchStore). 여러 스레드에서 부르므로 호출마다 세션을 새로 연다."""

    def __init__(self, session_factory, project_id: int):
        self.session_factory = session_factory
        self.project_id = project_id

    def find(self, key: str) -> str | None:
        session = self.session_factory()
        try:
            rows = session.scalars(select(LLMBatchRow).where(LLMBatchRow.project_id == self.project_id)
                                   .order_by(LLMBatchRow.id.desc())).all()
            return next((r.batch_id for r in rows if key in (r.keys or [])), None)
        finally:
            session.close()

    def add(self, batch_id: str, stage: str, keys: list[str]) -> None:
        session = self.session_factory()
        try:
            session.add(LLMBatchRow(project_id=self.project_id, batch_id=batch_id, stage=stage[:200], keys=keys))
            session.commit()
        finally:
            session.close()

    def ended(self, batch_id: str) -> None:
        session = self.session_factory()
        try:
            for r in session.scalars(select(LLMBatchRow).where(LLMBatchRow.batch_id == batch_id)):
                r.ended = True
            session.commit()
        finally:
            session.close()


PER_REQUIREMENT_STAGES = {
    "requirements": ["make_checklist"],   # 체크리스트를 프로그램으로 만들면(CHECKLIST_MODE=rule) 빠진다 (run_estimates)
    "verify": ["select_screens", "select_components", "verify"],
    "tests": ["gen_tests"],
}


def avg_call_cost(session: Session, project_id: int, stage: str) -> float | None:
    """그 단계 호출 1번의 예상 비용 (정가). 평균 토큰 수 x 지금 그 단계에 설정된 모델의 단가.
    예전 기록이 다른 모델·반값이었어도 지금 정가로 어림한다. 이 프로젝트 기록이 없으면 모든 프로젝트, 그래도 없으면 None."""
    from specpilot.config import STAGE_CONFIG
    cols = (func.avg(LLMCallRow.input_tokens), func.avg(LLMCallRow.output_tokens),
            func.avg(LLMCallRow.cache_read_tokens), func.avg(LLMCallRow.cache_write_tokens))
    for scope in (LLMCallRow.project_id == project_id, true()):
        row = session.execute(select(func.count(), *cols).where(LLMCallRow.stage == stage, scope)).one()
        if row[0]:
            return UsageRecord(stage=stage, model=STAGE_CONFIG[stage].model, input_tokens=int(row[1]), output_tokens=int(row[2]),
                               cache_read_tokens=int(row[3]), cache_write_tokens=int(row[4])).cost_usd
    return None


def run_estimates(session: Session, project_id: int) -> dict:
    """실행 버튼마다 예상 비용 (정가, USD). 반값이면 이것의 절반쯤. 지금까지의 호출 기록으로 어림한다.

    호출 1번의 평균 비용(이 프로젝트, 없으면 모든 프로젝트) x 요구사항 수. 추출은 지난번 추출 호출 수를 쓴다.
    기록이 없어 어림할 수 없으면 None.
    """
    def avg_cost(stage: str) -> float | None:
        return avg_call_cost(session, project_id, stage)

    n_req = session.scalar(select(func.count()).select_from(RequirementRow).where(RequirementRow.project_id == project_id)) or 0
    out: dict[str, float | None] = {}
    from specpilot.config import CHECKLIST_MODE
    for key, stages in PER_REQUIREMENT_STAGES.items():
        if key == "requirements" and CHECKLIST_MODE == "rule":
            stages = []   # 체크리스트는 0원. 요구사항 분석 비용 = 추출만
        costs = [avg_cost(s) for s in stages]
        out[key] = round(sum(costs) * n_req, 4) if n_req and None not in costs else None

    # 추출: 지난번 추출 때의 호출 수 x 평균. 체크리스트는 위에서 요구사항 수로 어림
    last = session.scalar(select(func.max(LLMCallRow.created_at)).where(
        LLMCallRow.project_id == project_id, LLMCallRow.stage == "extract_requirements"))
    extract = None
    if last is not None:
        n = session.scalar(select(func.count()).select_from(LLMCallRow).where(
            LLMCallRow.project_id == project_id, LLMCallRow.stage == "extract_requirements",
            LLMCallRow.created_at >= last - timedelta(minutes=30)))
        c = avg_cost("extract_requirements")
        extract = round(n * c, 4) if c is not None else None
    else:
        # 이 프로젝트의 추출 기록이 없으면 모든 프로젝트의 추출 1번(호출 수 평균 x 호출 1번 평균)
        calls, projects = session.execute(select(func.count(), func.count(func.distinct(LLMCallRow.project_id)))
                                          .where(LLMCallRow.stage == "extract_requirements")).one()
        c = avg_cost("extract_requirements")
        extract = round(calls / projects * c, 4) if projects and c is not None else None
    if out["requirements"] is not None and extract is not None:
        out["requirements"] = round(out["requirements"] + extract, 4)
    elif extract is None:
        out["requirements"] = None
    parts = [out["requirements"], out["verify"], out["tests"]]
    out["all"] = round(sum(parts), 4) if None not in parts else None
    v = avg_cost("verify")
    out["rejudge"] = round(v, 4) if v is not None else None   # 다시 판정 1개 (보통 판정 1번)
    return out


# ---------------------------------------------------------------- result
def save_result(session: Session, project_id: int, result: RunResult) -> None:
    """프로젝트의 결과를 통째로 바꿔 넣는다 (단계 재실행에도 일관성 유지)."""
    # 다시 판정 필요 표시는 결과를 다시 넣어도 남긴다 (판정 단계를 다시 돌리면 _run_project 가 clear_stale 로 지운다)
    stale_by_req = dict(session.execute(
        select(RequirementRow.req_id, RequirementRow.stale).where(RequirementRow.project_id == project_id)).all())
    for table in (RequirementRow, ChecklistItemRow, VerificationRow, TestCaseRow):
        session.execute(delete(table).where(table.project_id == project_id))

    status_by_req = {s.requirement_id: s.status.value for s in result.requirement_statuses()}
    core = {"id", "feature", "condition", "action", "expected_result", "original_text"}
    for r in result.requirements:
        data = r.model_dump(mode="json")
        session.add(RequirementRow(
            project_id=project_id, req_id=r.id, feature=r.feature, condition=r.condition, action=r.action,
            expected_result=r.expected_result, original_text=r.original_text,
            status=status_by_req.get(r.id, ""), shown_code=result.shown_code.get(r.id, []),
            code_selection=result.code_selection.get(r.id, {}),
            extra={k: v for k, v in data.items() if k not in core}, stale=stale_by_req.get(r.id) or [],
        ))
    for c in result.checklist:
        session.add(ChecklistItemRow(
            project_id=project_id, item_id=c.id, req_id=c.requirement_id, category=c.category.value,
            description=c.description, keywords=list(c.keywords),
        ))
    for v in result.verifications:
        session.add(VerificationRow(
            project_id=project_id, item_id=v.checklist_item_id, status=v.status.value, reason=v.reason,
            confidence=v.confidence, evidence=[e.model_dump() for e in v.evidence],
            grounding_problems=result.grounding_problems.get(v.checklist_item_id, []),
        ))
    for t in result.test_cases:
        session.add(TestCaseRow(
            project_id=project_id, tc_id=t.id, req_id=t.requirement_id, title=t.title, precondition=t.precondition,
            steps=t.steps, input=t.input, expected=t.expected, note=t.note,
            checklist_item_id=t.checklist_item_id, test_type=t.test_type, perspective=t.perspective, spec_question=t.spec_question,
            review_memo=t.review_memo, verdict=t.verdict, basis=t.basis,
        ))
    _add_llm_calls(session, project_id, result.usage.records)
    session.commit()


def _add_llm_calls(session: Session, project_id: int, records: list[UsageRecord]) -> None:
    for u in records:
        if u.from_cache:
            continue   # 응답 재사용: 실제 API 호출이 아니므로 호출 기록에 남기지 않는다
        session.add(LLMCallRow(
            project_id=project_id, stage=u.stage, model=u.model, requirement_id=u.requirement_id, input_tokens=u.input_tokens,
            output_tokens=u.output_tokens, cache_read_tokens=u.cache_read_tokens,
            cache_write_tokens=u.cache_write_tokens, cost_usd=u.cost_usd, seconds=u.seconds, batch=u.batch,
        ))


def add_llm_calls(session: Session, project_id: int, records: list[UsageRecord]) -> None:
    """파이프라인 밖에서 부른 LLM 호출(예: AI 수정 코드 추천)을 기록한다."""
    _add_llm_calls(session, project_id, records)
    session.commit()


def save_requirement_verification(session: Session, project_id: int, result: RunResult, req_id: str, usages: list[UsageRecord]) -> None:
    """요구사항 하나만 다시 판정한 결과를 저장한다. 다른 요구사항·테스트 케이스는 건드리지 않는다.

    result 는 pipeline.runner.verify_one 으로 그 요구사항의 판정만 바꾼 것이다.
    """
    item_ids = [it.id for it in result.items_of(req_id)]
    session.execute(delete(VerificationRow).where(VerificationRow.project_id == project_id, VerificationRow.item_id.in_(item_ids)))
    for v in result.verifications_of(req_id):
        session.add(VerificationRow(
            project_id=project_id, item_id=v.checklist_item_id, status=v.status.value, reason=v.reason,
            confidence=v.confidence, evidence=[e.model_dump() for e in v.evidence],
            grounding_problems=result.grounding_problems.get(v.checklist_item_id, []),
        ))
    row = session.scalar(select(RequirementRow).where(RequirementRow.project_id == project_id, RequirementRow.req_id == req_id))
    if row is not None:
        status = next((s.status.value for s in result.requirement_statuses() if s.requirement_id == req_id), "")
        row.status = status
        row.shown_code = result.shown_code.get(req_id, [])
        row.code_selection = result.code_selection.get(req_id, {})
        row.stale = []
    _add_llm_calls(session, project_id, usages)
    session.commit()


# ---------------------------------------------------------------- code versions
def latest_code_version(session: Session, project_id: int) -> CodeVersionRow | None:
    return session.scalar(
        select(CodeVersionRow).where(CodeVersionRow.project_id == project_id).order_by(CodeVersionRow.version.desc()).limit(1)
    )


def current_code_version(session: Session, project_id: int) -> int:
    """지금 코드의 버전 번호. 처음 올린 코드는 1."""
    latest = latest_code_version(session, project_id)
    return latest.version if latest else 1


def last_upload_version(session: Session, project_id: int) -> int:
    """마지막으로 zip·폴더로 올린 코드의 버전 (다시 올린 적이 없으면 처음 올린 v1). 편집기 저장은 빼고 센다."""
    row = session.scalar(select(CodeVersionRow).where(CodeVersionRow.project_id == project_id, CodeVersionRow.source == "upload")
                         .order_by(CodeVersionRow.version.desc()).limit(1))
    return row.version if row else 1


def add_code_version(
    session: Session, project_id: int, *, source: str, files: list[dict], affected: list[str], unchanged_count: int,
    new_code: list[str] | None = None, maybe: list[str] | None = None,
) -> CodeVersionRow:
    """새 버전을 적고, 영향받은 요구사항(affected)과 다시 볼 만한 미구현 후보(maybe)에 다시 판정 필요 표시를 쌓는다."""
    row = CodeVersionRow(
        project_id=project_id, version=current_code_version(session, project_id) + 1, source=source,
        files=files, affected=affected, rejudged=[], unchanged_count=unchanged_count, new_code=new_code or [],
    )
    session.add(row)
    changed = [f["file"] for f in files]
    marks = {rid: {"version": row.version, "files": changed, "reason": "changed"} for rid in affected}
    for rid in maybe or []:
        marks.setdefault(rid, {"version": row.version, "files": list(new_code or []), "reason": "new_code"})
    if marks:
        for req in session.scalars(select(RequirementRow).where(
                RequirementRow.project_id == project_id, RequirementRow.req_id.in_(marks))):
            req.stale = [*(req.stale or []), marks[req.req_id]]   # JSON 열은 새 목록을 넣어야 저장된다
    session.commit()
    session.refresh(row)
    return row


def mark_rejudged(session: Session, project_id: int, req_id: str) -> None:
    """최신 코드 버전에서 이 요구사항을 다시 판정했다고 적는다 (바뀐 코드에 걸린 요구사항일 때만)."""
    latest = latest_code_version(session, project_id)
    if latest is None or req_id not in (latest.affected or []) or req_id in (latest.rejudged or []):
        return
    latest.rejudged = [*(latest.rejudged or []), req_id]   # JSON 열은 새 목록을 넣어야 변경이 저장된다
    session.commit()


def clear_stale(session: Session, project_id: int) -> None:
    """판정 단계를 통째로 다시 돌렸으면 모든 요구사항이 지금 코드로 판정된 것이다."""
    for req in session.scalars(select(RequirementRow).where(RequirementRow.project_id == project_id)):
        if req.stale:
            req.stale = []
    session.commit()


def stale_requirements(session: Session, project_id: int) -> list[dict]:
    """아직 다시 판정하지 않은 요구사항 (버전이 여러 번 바뀌어도 쌓인다). 판정에 쓴 파일이 바뀐 것을 먼저."""
    rows = session.scalars(select(RequirementRow).where(RequirementRow.project_id == project_id).order_by(RequirementRow.id))
    out = []
    for r in rows:
        if not r.stale:
            continue
        spec = [m for m in r.stale if m.get("reason") == "spec"]          # 기획서가 바뀌어 다시 추출된 요구사항
        code = [m for m in r.stale if m.get("reason") != "spec"]
        changed = [m for m in code if m.get("reason") != "new_code"]
        marks = changed or code
        out.append({
            "id": r.req_id,
            # spec: 기획서가 바뀜 | changed: 판정에 쓴 코드가 바뀜 | new_code: 미구현 후보인데 새 코드가 생김
            "reason": "spec" if spec else "changed" if changed else "new_code",
            "versions": sorted({m["version"] for m in marks}),           # 코드 버전
            "files": list(dict.fromkeys(f for m in marks for f in m.get("files", []))),
            "spec_versions": sorted({m["version"] for m in spec}),       # 기획서 버전
            "previous_status": next((m.get("previous_status", "") for m in reversed(spec)), ""),   # 기획서가 바뀌기 전 판정
        })
    order = {"spec": 0, "changed": 1, "new_code": 2}
    out.sort(key=lambda x: order[x["reason"]])
    return out


def rejudge_estimate(session: Session, project_id: int) -> dict | None:
    """판정 호출 1번의 평균 시간·비용 (요구사항 하나를 다시 판정할 때 보통 1번). 기록이 없으면 None."""
    where = (LLMCallRow.project_id == project_id, LLMCallRow.stage == "verify", LLMCallRow.requirement_id != "")
    cost = session.scalar(select(func.avg(LLMCallRow.cost_usd)).where(*where))
    if cost is None:
        return None
    # 예전 기록은 걸린 시간이 0 으로 남아 있어 시간은 잰 호출만 평균한다
    seconds = session.scalar(select(func.avg(LLMCallRow.seconds)).where(*where, LLMCallRow.seconds > 0))
    return {"seconds": round(seconds, 1) if seconds else None, "cost_usd": round(cost, 4)}


def code_version_view(row: CodeVersionRow) -> dict:
    created = row.created_at if row.created_at.tzinfo else row.created_at.replace(tzinfo=timezone.utc)   # SQLite 는 시간대를 버린다
    rejudged = set(row.rejudged or [])
    return {
        "version": row.version,
        "source": row.source,
        "created_at": created.isoformat(),
        "files": row.files or [],
        "affected": [{"id": rid, "rejudged": rid in rejudged} for rid in row.affected or []],
        "unchanged_count": row.unchanged_count,
        "new_code": row.new_code or [],
    }


# ---------------------------------------------------------------- spec versions
def current_spec_version(session: Session, project_id: int) -> int:
    """지금 기획서의 버전 번호. 처음 올린 기획서는 1."""
    v = session.scalar(select(func.max(SpecVersionRow.version)).where(
        SpecVersionRow.project_id == project_id, SpecVersionRow.status == "applied"))
    return v or 1


def pending_spec_version(session: Session, project_id: int) -> SpecVersionRow | None:
    """올렸지만 아직 [추출]을 누르지 않은 수정본."""
    return session.scalar(select(SpecVersionRow).where(
        SpecVersionRow.project_id == project_id, SpecVersionRow.status == "pending").limit(1))


def discard_pending_spec(session: Session, project_id: int) -> bool:
    """올려 둔 수정본을 버린다 (파일도). 버린 게 있으면 True."""
    row = pending_spec_version(session, project_id)
    if row is None:
        return False
    Path(row.path).unlink(missing_ok=True)
    session.delete(row)
    session.commit()
    return True


def add_pending_spec(session: Session, project_id: int, **fields) -> SpecVersionRow:
    """수정본 미리보기를 적는다. 이전에 올려 둔 수정본이 있으면 버리고 새로 적는다 (번호는 지금 버전 + 1)."""
    old = pending_spec_version(session, project_id)
    if old is not None:
        session.delete(old)   # 파일은 같은 이름(v<n>)으로 이미 덮어썼거나 확장자가 달라 남아도 무해하다
        session.flush()
    row = SpecVersionRow(project_id=project_id, version=current_spec_version(session, project_id) + 1, status="pending", **fields)
    session.add(row)
    session.commit()
    session.refresh(row)
    return row


def apply_spec_version(session: Session, row: SpecVersionRow, *, added: list[str], changed: list[str], kept: list[str],
                       removed: list[str], unchanged_count: int, previous_status: dict[str, str]) -> None:
    """수정본으로 추출을 마쳤다고 적고, 새로 생기거나 바뀐 요구사항에 다시 판정 필요(기획서 변경) 표시를 남긴다.
    결과(요구사항·체크리스트 등)는 save_result 로 먼저 저장해 둔다."""
    row.status, row.applied_at = "applied", datetime.now(timezone.utc)
    row.added, row.changed, row.kept, row.removed, row.unchanged_count = added, changed, kept, removed, unchanged_count
    project = session.get(Project, row.project_id)
    project.spec_path = row.path
    marks = set(added) | set(changed)
    if marks:
        for req in session.scalars(select(RequirementRow).where(
                RequirementRow.project_id == row.project_id, RequirementRow.req_id.in_(marks))):
            mark = {"version": row.version, "files": [], "reason": "spec", "previous_status": previous_status.get(req.req_id, "")}
            req.stale = [*(req.stale or []), mark]   # JSON 열은 새 목록을 넣어야 저장된다
    session.commit()


def spec_versions(session: Session, project_id: int) -> list[SpecVersionRow]:
    """추출까지 마친 수정본들 (최신부터). 처음 올린 v1 은 행이 없다."""
    return list(session.scalars(select(SpecVersionRow).where(
        SpecVersionRow.project_id == project_id, SpecVersionRow.status == "applied").order_by(SpecVersionRow.version.desc())))


def spec_version_view(row: SpecVersionRow) -> dict:
    def iso(t):
        return (t if t.tzinfo else t.replace(tzinfo=timezone.utc)).isoformat() if t else None   # SQLite 는 시간대를 버린다
    return {
        "version": row.version, "filename": row.filename, "status": row.status, "mode": row.mode, "mode_reason": row.mode_reason,
        "units": row.units or [], "counts": row.counts or {}, "estimate_usd": row.estimate_usd, "extract_units": row.extract_units or 0,
        "added": row.added or [], "changed": row.changed or [], "kept": row.kept or [], "removed": row.removed or [],
        "unchanged_count": row.unchanged_count, "created_at": iso(row.created_at), "applied_at": iso(row.applied_at),
    }


def load_result(session: Session, project_id: int) -> RunResult:
    """DB -> RunResult (단계 재실행이나 API 응답에 사용)."""
    result = RunResult()
    for row in session.scalars(select(RequirementRow).where(RequirementRow.project_id == project_id).order_by(RequirementRow.id)):
        result.requirements.append(Requirement(
            id=row.req_id, feature=row.feature, condition=row.condition, action=row.action,
            expected_result=row.expected_result, original_text=row.original_text, **(row.extra or {}),
        ))
        result.shown_code[row.req_id] = row.shown_code or []
        if row.code_selection:
            result.code_selection[row.req_id] = row.code_selection
    for row in session.scalars(select(ChecklistItemRow).where(ChecklistItemRow.project_id == project_id).order_by(ChecklistItemRow.id)):
        result.checklist.append(ChecklistItem(
            id=row.item_id, requirement_id=row.req_id, category=row.category, description=row.description, keywords=row.keywords or [],
        ))
    for row in session.scalars(select(VerificationRow).where(VerificationRow.project_id == project_id).order_by(VerificationRow.id)):
        result.verifications.append(Verification(
            checklist_item_id=row.item_id, status=row.status, evidence=row.evidence or [], reason=row.reason, confidence=row.confidence,
        ))
        if row.grounding_problems:
            result.grounding_problems[row.item_id] = row.grounding_problems
    for row in session.scalars(select(TestCaseRow).where(TestCaseRow.project_id == project_id).order_by(TestCaseRow.id)):
        result.test_cases.append(TestCase(
            id=row.tc_id, requirement_id=row.req_id, title=row.title, precondition=row.precondition,
            steps=row.steps, input=row.input, expected=row.expected, note=row.note,
            checklist_item_id=row.checklist_item_id or "", test_type=row.test_type or "", perspective=row.perspective or "",
            spec_question=row.spec_question or "", review_memo=row.review_memo or "", verdict=row.verdict or "",
            basis=row.basis or "",
        ))
    attach_verdicts(result.test_cases, result.verifications)   # 테스트의 판정·비고는 저장된 값이 아니라 지금 판정에서
    return result


def result_counts(session: Session, project_id: int) -> dict:
    """단계별 결과가 몇 개 있는지. 화면이 어느 탭을 채우고 어느 버튼을 열지 정하는 데 쓴다."""
    def _count(table) -> int:
        return session.scalar(select(func.count()).select_from(table).where(table.project_id == project_id)) or 0

    return {
        "requirements": _count(RequirementRow),
        "checklist": _count(ChecklistItemRow),
        "verifications": _count(VerificationRow),
        "test_cases": _count(TestCaseRow),
    }


# LLM 호출 단계(config.STAGE_CONFIG) -> 화면의 4단계. 코드 요약·화면 고르기는 판정 단계를 돌릴 때 함께 부른다.
PIPELINE_STEP_OF = {
    "extract_requirements": "extract",
    "make_checklist": "checklist",
    "summarize_components": "verify",
    "summarize_screens": "verify",
    "select_screens": "verify",
    "select_components": "verify",
    "verify": "verify",
    "gen_tests": "tests",
    "gen_diff_tests": "tests",
    "suggest_fix": "fix",   # 코드 검토 탭의 AI 수정 코드 추천 (파이프라인 단계가 아니다)
}


def usage_summary(session: Session, project_id: int) -> dict:
    rows = list(session.scalars(select(LLMCallRow).where(LLMCallRow.project_id == project_id)))
    by_step: dict[str, dict] = {}
    for r in rows:
        step = by_step.setdefault(PIPELINE_STEP_OF.get(r.stage, r.stage), {"calls": 0, "cost_usd": 0.0, "seconds": 0.0})
        step["calls"] += 1
        step["cost_usd"] += r.cost_usd
        step["seconds"] += r.seconds or 0.0
    for step in by_step.values():
        step["cost_usd"] = round(step["cost_usd"], 4)
        step["seconds"] = round(step["seconds"], 1)
    return {
        "by_step": by_step,
        "calls": len(rows),
        "input_tokens": sum(r.input_tokens for r in rows),
        "output_tokens": sum(r.output_tokens for r in rows),
        "cache_read_tokens": sum(r.cache_read_tokens for r in rows),
        "total_cost_usd": round(sum(r.cost_usd for r in rows), 4),
        "seconds": round(sum(r.seconds or 0.0 for r in rows), 1),   # 호출 시간의 합 (병렬이면 실제 경과 시간보다 큼)
    }
